"""Cash Receipt → Cash Payment («Видаток з каси», kind «Повернення покупцю»), GRO-114;
Cash Receipt on the basis of Customer Order, Sales Invoice for Payment, Sales Shipment, Service Act, Supplier Return,
Expense Report, GRO-115.

Source: docs/гроші/надходження-в-касу.md («Введення на підставі»: «На підставі цього створюється» and «Цей створюється
на підставі»; А3 — the remainder to pay, А4 — the cash flow item).
"""

import frappe

from beeone_app.money.basis import CASH_MODULE, CASH_TARGET, _basis_text, _new_cash_payment, load_basis

SOURCE = "Cash Receipt"
METHOD = f"{CASH_MODULE}.make_cash_payment_from_cash_receipt"
NEW_METHOD = "beeone_app.money.doctype.cash_receipt.basis.make_cash_payment_from_receipt"
MESSAGE_ONLY_CUSTOMER_PAYMENT = "Створити на підставі можна лише з виду «Оплата від покупця»"


@frappe.whitelist()
def make_cash_payment_from_receipt(source):
    """A posted receipt of the kind «Оплата від покупця» → a draft refund to the same counterparty with the rows
    (contract, order, amount) of the receipt; the receipt is kept as the basis document."""
    from beeone_app.money.doctype.cash_payment import cash_payment_form as cash

    receipt = load_basis(SOURCE, source.name if hasattr(source, "name") else source)
    if receipt.operation_kind != "customer_payment":
        frappe.throw(MESSAGE_ONLY_CUSTOMER_PAYMENT)

    doc = _new_cash_payment("customer_refund", receipt.organization, receipt.currency)
    if receipt.cash_box:
        doc.cash_box = receipt.cash_box
        values = frappe.db.get_value("Cash Box", receipt.cash_box, ["currency", "cashier"], as_dict=True)
        if values:
            doc.currency = values.currency or receipt.currency
            doc.cashier = values.cashier
        cash._apply_rate(doc)
    doc.counterparty = receipt.counterparty
    doc.issued_to = (
        frappe.db.get_value("Counterparty", receipt.counterparty, "counterparty_name") or receipt.counterparty or ""
    )
    doc.basis = _basis_text(SOURCE, receipt)[:250]
    if doc.meta.has_field("basis_document"):
        if doc.meta.has_field("basis_document_type"):
            doc.basis_document_type = SOURCE
        doc.basis_document = receipt.name
    for row in receipt.get("payment_details") or []:
        doc.append(
            "payment_details",
            {"contract": row.contract, "order_type": row.order_type, "order": row.order, "payment_amount": row.payment_amount},
        )
    if not doc.payment_details:
        frappe.throw("У документа-підстави немає рядків розшифровки платежу")
    cash._recalculate_rows(doc)
    for row in doc.payment_details:
        cash.settlement_type_by_contract(row)
    cash.calculate_totals(doc)
    return doc


# ---------------------------------------------------------------- GRO-115: Cash Receipt on the basis of other documents

TARGET = "Cash Receipt"
LABEL = "Надходження в касу"
RECEIPT_MODULE = "beeone_app.money.doctype.cash_receipt.basis"
MESSAGE_NOT_POSTED = "Документ-підстава не проведений"
MESSAGE_NOTHING_TO_PAY = "Немає залишку до оплати"
LABELS = {
    "Customer Order": "Замовлення покупця",
    "Sales Invoice for Payment": "Рахунок на оплату",
    "Sales Shipment": "Видаткова накладна",
    "Service Act": "Акт виконаних робіт",
    "Supplier Return": "Повернення постачальнику",
    "Expense Report": "Авансовий звіт",
}
RECEIPT_SOURCES = (
    ("Customer Order", "make_cash_receipt_from_customer_order"),
    ("Sales Invoice for Payment", "make_cash_receipt_from_invoice"),
    ("Sales Shipment", "make_cash_receipt_from_sales_invoice"),
    ("Service Act", "make_cash_receipt_from_work_act"),
    ("Supplier Return", "make_cash_receipt_from_supplier_return"),
    ("Expense Report", "make_cash_receipt_from_expense_report"),
)


def receipt_basis_entries() -> list[dict]:
    """Rows of the platform `BASIS`: six posted documents → a draft Cash Receipt."""
    return [
        {
            "source": source,
            "target": TARGET,
            "label": LABEL,
            "method": f"{RECEIPT_MODULE}.{method}",
            "args": {"source": "{name}"},
            "submitted": 1,
        }
        for source, method in RECEIPT_SOURCES
    ]


def _posted(doctype, source):
    doc = load_basis(doctype, source.name if hasattr(source, "name") else source)
    return doc


def _basis_line(doctype, basis) -> str:
    """«Оплата за {документ} {n} від {дата}» as in the spec example; the date is the one of the basis document."""
    date = basis.get("posting_date")
    text = f"Оплата за {LABELS[doctype]} {basis.name}"
    return f"{text} від {frappe.utils.getdate(date)}" if date else text


def _new_cash_receipt(kind, basis, currency=None):
    """A draft Cash Receipt: the organization of the basis, the main box of the organization with its currency and cashier,
    the rate on the current date (А1), the cash flow item of the kind (А4)."""
    from beeone_app.money.doctype.cash_receipt import cash_receipt_form as form

    doc = frappe.new_doc(TARGET)
    doc.operation_kind = kind
    doc.organization = basis.organization
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.cash_box = form.main_cash_box(doc.organization)
    values = frappe.db.get_value("Cash Box", doc.cash_box, ["currency", "cashier"], as_dict=True) if doc.cash_box else None
    doc.currency = (values.currency if values else None) or currency or basis.get("currency")
    doc.cashier = values.cashier if values else None
    form._apply_rate(doc)
    doc.cash_flow_item = form.default_cash_flow_item(kind)
    doc.document_amount = 0
    return doc


def _fill_row(doc, doctype, basis, amount, **links):
    """The only row of the payment with the remainder; a zero remainder is refused."""
    from beeone_app.money.doctype.cash_receipt import cash_receipt_form as form

    amount = round(frappe.utils.flt(amount), 2)
    if amount <= 0:
        frappe.throw(MESSAGE_NOTHING_TO_PAY)
    doc.counterparty = basis.counterparty
    doc.accepted_from = _counterparty_name(basis.counterparty)
    doc.basis = _basis_line(doctype, basis)[:250]
    row = doc.append(form.TABLE, {"contract": basis.get("contract"), "payment_amount": amount, **links})
    form._recalculate_rows(doc)
    form._settlement_type_by_contract(row)
    form.calculate_totals(doc)
    return doc


def _counterparty_name(counterparty) -> str:
    return (frappe.db.get_value("Counterparty", counterparty, "counterparty_name") or counterparty) if counterparty else ""


def _settlement_row_links(doctype, basis, doc) -> dict:
    """The row of a settlement document (А3): the document, the type «Борг» and the order of the document."""
    links = {"settlement_document_type": doctype, "settlement_document": basis.name, "settlement_type": "debt"}
    if basis.get("customer_order"):
        links.update({"order_type": "Customer Order", "order": basis.customer_order})
    return links


@frappe.whitelist()
def make_cash_receipt_from_customer_order(source):
    """Customer Order → «Оплата від покупця»: the row has the contract, the order and the remainder of the plan (А3)."""
    from beeone_app.money.doctype.cash_receipt import cash_receipt_form as form

    order = _posted("Customer Order", source)
    doc = _new_cash_receipt("customer_payment", order)
    return _fill_row(
        doc, "Customer Order", order, form.order_balance(order.name), order_type="Customer Order", order=order.name
    )


@frappe.whitelist()
def make_cash_receipt_from_invoice(source):
    """Sales Invoice for Payment → «Оплата від покупця»: the contract, the order and the invoice, the remainder (А3)."""
    from beeone_app.money.doctype.cash_receipt import cash_receipt_form as form

    invoice = _posted("Sales Invoice for Payment", source)
    doc = _new_cash_receipt("customer_payment", invoice)
    links = {"invoice_type": "Sales Invoice for Payment", "invoice": invoice.name}
    if invoice.get("customer_order"):
        links.update({"order_type": "Customer Order", "order": invoice.customer_order})
    return _fill_row(doc, "Sales Invoice for Payment", invoice, form.invoice_balance(invoice.name), **links)


def _from_settlement_document(doctype, source):
    from beeone_app.money.doctype.cash_receipt import cash_receipt_form as form

    basis = _posted(doctype, source)
    doc = _new_cash_receipt("customer_payment", basis)
    debt = form.settlement_document_debt(doc, basis.name)
    return _fill_row(doc, doctype, basis, debt, **_settlement_row_links(doctype, basis, doc))


@frappe.whitelist()
def make_cash_receipt_from_sales_invoice(source):
    """Sales Shipment → «Оплата від покупця»: the contract, the document of the settlements, the debt left (А3)."""
    return _from_settlement_document("Sales Shipment", source)


@frappe.whitelist()
def make_cash_receipt_from_work_act(source):
    """Service Act → «Оплата від покупця»: as for the shipment."""
    return _from_settlement_document("Service Act", source)


@frappe.whitelist()
def make_cash_receipt_from_supplier_return(source):
    """Supplier Return → «Повернення від постачальника»: the contract, the return as the document of the settlements,
    the amount of the return."""
    ret = _posted("Supplier Return", source)
    doc = _new_cash_receipt("supplier_refund", ret)
    return _fill_row(
        doc,
        "Supplier Return",
        ret,
        ret.document_amount,
        settlement_document_type="Supplier Return",
        settlement_document=ret.name,
        settlement_type="debt",
    )


@frappe.whitelist()
def make_cash_receipt_from_expense_report(source):
    """Expense Report (the remainder) → «Від підзвітної особи»: the advance holder and the remainder of the advance."""
    from beeone_app.money.doctype.cash_receipt import cash_receipt_form as form

    report = _posted("Expense Report", source)
    amount = round(frappe.utils.flt(report.get("balance_total")), 2)
    if amount <= 0:
        frappe.throw(MESSAGE_NOTHING_TO_PAY)
    doc = _new_cash_receipt("advance_holder_return", report)
    doc.advance_holder = report.advance_holder
    doc.accepted_from = frappe.get_doc("Employee", report.advance_holder)._short_name()
    doc.basis = _basis_line("Expense Report", report)[:250]
    doc.document_amount = amount
    form.calculate_totals(doc)
    return doc
