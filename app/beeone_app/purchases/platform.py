"""Платформні змінні підсистеми «закупівлі» (purchases)."""

import frappe

DESK = {
    "purchases": [
        "Supplier Order State",
        {"doctype": "Supplier Order", "subsection": "Замовлення постачальникам"},
        {"doctype": "Supplier Invoice for Payment", "subsection": "Рахунки постачальників"},
        {"doctype": "Purchase Receipt", "subsection": "Надходження і додаткові витрати"},
        {"doctype": "Consignor Report", "subsection": "Надходження і додаткові витрати"},
        {"doctype": "Landed Cost", "subsection": "Надходження і додаткові витрати"},
        {"doctype": "Supplier Return", "subsection": "Повернення постачальникам"},
        {"doctype": "Customs Import Declaration", "subsection": "Надходження і додаткові витрати"},
        {"doctype": "Purchases Register", "column": "reps"},
    ],
}

# A posted Supplier Order is edited in place (П17).
POSTED_EDITABLE = ["Supplier Order", "Purchase Receipt", "Supplier Invoice for Payment", "Consignor Report", "Supplier Return", "Landed Cost", "Customs Import Declaration"]

_BUYERS = ["Закупівельник", "Керівник"]

# State machine of the Supplier Order (docs/закупівлі/замовлення-постачальнику.md «Статуси»), by the groups of the state.
STATUS_MACHINES = {
    "Supplier Order": {
        "field": "order_state",
        "transitions": {
            ("open", "in_progress"): {"command": "Взяти в роботу", "roles": _BUYERS},
            ("in_progress", "completed"): {"command": "Завершити", "roles": _BUYERS},
            ("open", "canceled"): {"command": "Скасувати", "roles": _BUYERS},
            ("in_progress", "canceled"): {"command": "Скасувати", "roles": _BUYERS},
            ("canceled", "open"): {"command": "Відкрити знову", "roles": _BUYERS},
            ("completed", "in_progress"): {"command": "Повернути в роботу", "roles": ["Керівник"]},
        },
    },
}

# Create a Purchase Receipt on the basis of a posted Supplier Order (А6з of docs/закупівлі/прибуткова-накладна.md).
BASIS = [
    {
        "source": "Supplier Order",
        "target": "Purchase Receipt",
        "label": "Прибуткова накладна",
        "method": "beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_basis.make_from_supplier_order",
        "args": {"source_name": "{name}"},
        "submitted": True,
    },
]

# Create on the basis (ZAK-047, docs/закупівлі/митна-декларація-імпорт.md «Введення на підставі»): a Customs Import Declaration
# from a posted Purchase Receipt of a foreign supplier; a Bank Payment «Оплата постачальнику» to the customs from a declaration.
_CUSTOMS_BASIS_MODULE = "beeone_app.purchases.platform"
BASIS += [
    {
        "source": "Purchase Receipt",
        "target": "Customs Import Declaration",
        "label": "Митна декларація (імпорт)",
        "method": f"{_CUSTOMS_BASIS_MODULE}.make_customs_declaration_from_receipt",
        "args": {"source_name": "{name}"},
        "submitted": True,
    },
    {
        "source": "Customs Import Declaration",
        "target": "Bank Payment",
        "label": "Списання з рахунку",
        "method": f"{_CUSTOMS_BASIS_MODULE}.make_bank_payment_from_customs_declaration",
        "args": {"source_name": "{name}"},
        "submitted": True,
    },
]


@frappe.whitelist()
def make_customs_declaration_from_receipt(source_name):
    """A posted Purchase Receipt of a foreign supplier → a draft Customs Import Declaration: the supplier and the rows of the
    receipt (the code, the VAT rate, the customs value and the duty with the VAT are counted as by the command «Заповнити
    за накладними»)."""
    from beeone_app.purchases.doctype.customs_import_declaration import customs_import_declaration_form as form

    receipt = frappe.get_doc("Purchase Receipt", source_name)
    if receipt.docstatus != 1:
        frappe.throw(f"Накладна „{receipt.name}“ не проведена")
    if frappe.db.get_value("Counterparty", receipt.counterparty, "edrpou"):
        frappe.throw(f"Накладна „{receipt.name}“ видана не іноземним постачальником")
    doc = frappe.new_doc("Customs Import Declaration")
    doc.organization = receipt.organization
    doc.supplier = receipt.counterparty
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.customs = form.last_customs(doc.organization)
    doc.customs_contract = form.customs_contract(doc.organization, doc.customs) if doc.customs else None
    rows = form.fill_from_receipts(doc.organization, doc.supplier, doc.posting_date, [receipt.name])
    if not rows:
        frappe.throw(f"Усі рядки накладної „{receipt.name}“ уже оформлено митними деклараціями")
    for row in rows:
        doc.append("goods", row)
    form.recalc_totals(doc)
    return doc.as_dict()


@frappe.whitelist()
def make_bank_payment_from_customs_declaration(source_name):
    """A posted Customs Import Declaration → a draft Bank Payment «Оплата постачальнику»: the customs, the contract and the
    sum `duty_total + vat_total`."""
    from beeone_app.money.doctype.bank_payment import bank_payment_form as bank

    declaration = frappe.get_doc("Customs Import Declaration", source_name)
    if declaration.docstatus != 1:
        frappe.throw(f"Митна декларація „{declaration.name}“ не проведена")
    amount = round(frappe.utils.flt(declaration.duty_total) + frappe.utils.flt(declaration.vat_total), 2)
    if amount <= 0:
        frappe.throw("Немає залишку до оплати")
    doc = frappe.new_doc("Bank Payment")
    doc.operation_kind = "supplier_payment"
    doc.organization = declaration.organization
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.bank_account = bank.main_bank_account(doc.organization)
    doc.counterparty = declaration.customs
    doc.append("payment_details", {"contract": declaration.customs_contract, "payment_amount": amount})
    bank._apply_account(doc)
    doc.payment_purpose = f"Оплата за митну декларацію {declaration.declaration_number}"[:250]
    bank.calculate_totals(doc)
    return doc.as_dict()


# Create on the basis (ZAK-039, ZAK-009): a Supplier Return from a posted Purchase Receipt (А9з of docs/закупівлі/повернення-постачальнику.md),
# a Supplier Invoice for Payment from a posted Supplier Order (docs/закупівлі/рахунок-постачальника.md «Введення на підставі»).
BASIS += [
    {
        "source": "Purchase Receipt",
        "target": "Supplier Return",
        "label": "Повернення постачальнику",
        "method": "beeone_app.purchases.doctype.supplier_return.supplier_return_basis.make_from_receipt",
        "args": {"source_name": "{name}"},
        "submitted": True,
    },
    {
        "source": "Supplier Order",
        "target": "Supplier Invoice for Payment",
        "label": "Рахунок постачальника",
        "method": "beeone_app.purchases.doctype.supplier_invoice_for_payment.supplier_invoice_for_payment_basis.make_from_supplier_order",
        "args": {"source_name": "{name}"},
        "submitted": True,
    },
]
# ADM-02: change log for purchase documents (docs/адміністрування/журнал-змін.md)
CHANGE_LOG = ["Purchase Receipt", "Supplier Order", "Supplier Invoice for Payment", "Supplier Return", "Landed Cost", "Customs Import Declaration", "Consignor Report"]

# T-2565: an Incoming Tax Invoice on the basis of a posted taxable Purchase Receipt
# (docs/пдв/вхідна-податкова-накладна.md «Введення на підставі»).
BASIS += [
    {
        "source": "Purchase Receipt",
        "target": "Incoming Tax Invoice",
        "label": "Вхідна податкова накладна",
        "method": "beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_tax_invoice.make_incoming_tax_invoice",
        "args": {"source_name": "{name}"},
        "submitted": True,
        "when": {"vat_taxation": ["taxable"]},
    },
]

# T-2549: «Додаткові витрати» on the basis of a posted Purchase Receipt (прибуткова-накладна.md «Введення на підставі»)
BASIS += [
    {
        "source": "Purchase Receipt",
        "target": "Landed Cost",
        "label": "Додаткові витрати",
        "method": "beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_basis.make_landed_cost",
        "args": {"source_name": "{name}"},
        "submitted": True,
    },
]
