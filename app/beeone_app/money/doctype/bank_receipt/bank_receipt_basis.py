"""Bank Receipt on the basis of Customer Order, Sales Invoice for Payment, Sales Shipment, Service Act, Cash Payment
(kind «Здача в банк»); Bank Receipt → Bank Payment (refund to the customer), GRO-151.

Source: docs/гроші/надходження-на-рахунок.md («Введення на підставі»; А3 — the remainder to pay, А5 — the VAT).
The entries «Операція з платіжною карткою → Від еквайрера» (GRO-225) and «Списання з рахунку → Продаж валюти /
Інкасація» (GRO-171) are served by their own modules and are not repeated here.
"""

import frappe

from beeone_app.money.basis import CASH_TARGET, COLLECTION_COMMENT, load_basis

TARGET = "Bank Receipt"
LABEL = "Надходження на рахунок"
MODULE = "beeone_app.money.doctype.bank_receipt.bank_receipt_basis"
REFUND_METHOD = f"{MODULE}.create_bank_payment_refund"
MESSAGE_NOTHING_TO_PAY = "Немає залишку до оплати"
MESSAGE_ONLY_CUSTOMER_PAYMENT = "Створити на підставі можна лише з виду «Оплата від покупця»"
MESSAGE_ONLY_BANK_DEPOSIT = "Створити на підставі можна лише з виду «Здача в банк»"
LABELS = {
    "Customer Order": "Замовлення покупця",
    "Sales Invoice for Payment": "Рахунок на оплату",
    "Sales Shipment": "Видаткова накладна",
    "Service Act": "Акт виконаних робіт",
}
SOURCES = (
    ("Customer Order", "make_from_customer_order"),
    ("Sales Invoice for Payment", "make_from_invoice"),
    ("Sales Shipment", "make_from_sales_shipment"),
    ("Service Act", "make_from_service_act"),
    ("Cash Payment", "make_from_cash_payment"),
)


def basis_entries() -> list[dict]:
    """Rows of the platform `BASIS`: the documents above → a draft Bank Receipt; Bank Receipt → Bank Payment."""
    args = {"source": "{name}"}
    entries = [
        {"source": source, "target": TARGET, "label": LABEL, "method": f"{MODULE}.{method}", "args": args, "submitted": 1}
        for source, method in SOURCES
    ]
    entries[-1]["when"] = {"operation_kind": ["to_bank"]}
    entries.append(
        {
            "source": TARGET,
            "target": "Bank Payment",
            "label": "Списання з рахунку",
            "method": REFUND_METHOD,
            "args": args,
            "submitted": 1,
            "when": {"operation_kind": ["customer_payment"]},
        }
    )
    return entries


def _name(source):
    return source.name if hasattr(source, "name") else source


def _new_receipt(kind, organization, currency=None):
    """A draft Bank Receipt: the main account of the organization (its currency), the rate, the cash flow item."""
    from beeone_app.money.doctype.bank_receipt import bank_receipt_form as form

    doc = frappe.new_doc(TARGET)
    doc.operation_kind = kind
    doc.organization = organization
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.bank_account = form.main_bank_account(organization)
    account_currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency") if doc.bank_account else None
    doc.currency = account_currency or currency
    doc.document_amount = 0
    doc.bank_commission = 0
    form._apply_rate(doc)
    doc.cash_flow_item = form.default_cash_flow_item(kind)
    doc.business_line = form.main_business_line()
    return doc


def _vat_rate(basis):
    """А5: the rate of the basis, else the main rate of the accounting settings for a VAT payer."""
    from beeone_app.company.settings import get_setting

    if basis.get("vat_rate"):
        return basis.vat_rate
    return get_setting("default_vat_rate") if get_setting("use_vat_accounting") else None


def _fill_row(doctype, basis, amount, **links):
    """A «Оплата від покупця» with the only row of the remainder; a zero remainder is refused."""
    from beeone_app.money.doctype.bank_receipt import bank_receipt_form as form

    amount = round(frappe.utils.flt(amount), 2)
    if amount <= 0:
        frappe.throw(MESSAGE_NOTHING_TO_PAY)
    doc = _new_receipt("customer_payment", basis.organization, basis.get("currency"))
    doc.counterparty = basis.counterparty
    date = basis.get("posting_date")
    text = f"Оплата за {LABELS[doctype]} {basis.name}"
    doc.payment_purpose = (f"{text} від {frappe.utils.getdate(date)}" if date else text)[:250]
    row = doc.append(
        "payment_details",
        {"contract": basis.get("contract"), "payment_amount": amount, "vat_rate": _vat_rate(basis), **links},
    )
    form._recalculate_rows(doc)
    form._cr._settlement_type_by_contract(row)
    form.recalculate_row_vat(doc)
    form.calculate_totals_bank_receipt(doc)
    return doc


@frappe.whitelist()
def make_from_customer_order(source):
    """Customer Order → «Оплата від покупця»: the contract, the order, the remainder of the plan (А3)."""
    from beeone_app.money.doctype.cash_receipt import cash_receipt_form as cash

    order = load_basis("Customer Order", _name(source))
    return _fill_row(
        "Customer Order", order, cash.order_balance(order.name), order_type="Customer Order", order=order.name
    )


@frappe.whitelist()
def make_from_invoice(source):
    """Sales Invoice for Payment → «Оплата від покупця»: the contract, the order, the invoice, its remainder (А3)."""
    from beeone_app.money.doctype.cash_receipt import cash_receipt_form as cash

    invoice = load_basis("Sales Invoice for Payment", _name(source))
    links = {"invoice_type": "Sales Invoice for Payment", "invoice": invoice.name}
    if invoice.get("customer_order"):
        links.update({"order_type": "Customer Order", "order": invoice.customer_order})
    return _fill_row("Sales Invoice for Payment", invoice, cash.invoice_balance(invoice.name), **links)


def _from_settlement_document(doctype, source):
    from beeone_app.money.doctype.cash_receipt import cash_receipt_form as cash

    basis = load_basis(doctype, _name(source))
    links = {"settlement_document_type": doctype, "settlement_document": basis.name, "settlement_type": "debt"}
    if basis.get("customer_order"):
        links.update({"order_type": "Customer Order", "order": basis.customer_order})
    probe = frappe._dict(operation_kind="customer_payment")
    return _fill_row(doctype, basis, cash.settlement_document_debt(probe, basis.name), **links)


@frappe.whitelist()
def make_from_sales_shipment(source):
    """Sales Shipment → «Оплата від покупця»: the document of the settlements, the debt left (А3)."""
    return _from_settlement_document("Sales Shipment", source)


@frappe.whitelist()
def make_from_service_act(source):
    """Service Act → «Оплата від покупця»: as for the shipment."""
    return _from_settlement_document("Service Act", source)


@frappe.whitelist()
def make_from_cash_payment(source):
    """Cash Payment «Здача в банк» → Bank Receipt «Інкасація»: the cash box of the payment and its amount."""
    payment = load_basis(CASH_TARGET, _name(source))
    if payment.operation_kind != "to_bank":
        frappe.throw(MESSAGE_ONLY_BANK_DEPOSIT)
    doc = _new_receipt("collection", payment.organization, payment.currency)
    if payment.get("bank_account"):
        doc.bank_account = payment.bank_account
        doc.currency = frappe.db.get_value("Bank Account", payment.bank_account, "currency") or payment.currency
    doc.cash_box = payment.cash_box
    doc.document_amount = round(frappe.utils.flt(payment.document_amount), 2)
    return doc


@frappe.whitelist()
def create_bank_payment_refund(source):
    """Bank Receipt «Оплата від покупця» → Bank Payment «Повернення покупцю»: the counterparty, the contract, the amount.
    The registered action of the link; the document of the Bank Payment is the one of GRO-160…179."""
    from beeone_app.money.doctype.bank_payment.bank_payment import _finish, _new_payment

    receipt = load_basis(TARGET, _name(source))
    if receipt.operation_kind != "customer_payment":
        frappe.throw(MESSAGE_ONLY_CUSTOMER_PAYMENT)
    doc = _new_payment("customer_refund", receipt.organization, receipt.currency)
    doc.counterparty = receipt.counterparty
    amount = 0.0
    for row in receipt.get("payment_details") or []:
        doc.append("payment_details", {"contract": row.contract, "payment_amount": row.payment_amount})
        amount += frappe.utils.flt(row.payment_amount)
    return _finish(doc, round(amount, 2))


# ---------------------------------------------------------------- the collection of the service withdrawal (А2)


def create_receipt_after_collection(doc, method=None):
    """The Cash Payment «Здача в банк» created by a service withdrawal (`COLLECTION_COMMENT`) is followed by the Bank
    Receipt «Інкасація» of the same bank account, cash box and amount; repeated posting does not create a second one."""
    if doc.operation_kind != "to_bank" or not (doc.get("comment") or "").startswith(COLLECTION_COMMENT.split("{")[0]):
        return
    marker = f"Інкасація за видатком з каси {doc.name}"
    if frappe.db.exists(TARGET, {"comment": marker, "docstatus": ["!=", 2], "deletion_mark": 0}):
        return
    receipt = make_from_cash_payment(doc.name)
    receipt.posting_date = doc.posting_date
    receipt.posting_time = doc.get("posting_time") or receipt.posting_time
    receipt.comment = marker
    receipt.insert()
    receipt.submit()
