"""Cash Receipt → Cash Payment («Видаток з каси», kind «Повернення покупцю»), GRO-114.

Source: docs/гроші/надходження-в-касу.md («Введення на підставі › На підставі цього створюється»).
"""

import frappe

from hivefirm.money.basis import CASH_MODULE, CASH_TARGET, _basis_text, _new_cash_payment, load_basis

SOURCE = "Cash Receipt"
METHOD = f"{CASH_MODULE}.make_cash_payment_from_cash_receipt"
NEW_METHOD = "hivefirm.money.doctype.cash_receipt.basis.make_cash_payment_from_receipt"
MESSAGE_ONLY_CUSTOMER_PAYMENT = "Створити на підставі можна лише з виду «Оплата від покупця»"


@frappe.whitelist()
def make_cash_payment_from_receipt(source):
    """A posted receipt of the kind «Оплата від покупця» → a draft refund to the same counterparty with the rows
    (contract, order, amount) of the receipt; the receipt is kept as the basis document."""
    from hivefirm.money.doctype.cash_payment import cash_payment_form as cash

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
