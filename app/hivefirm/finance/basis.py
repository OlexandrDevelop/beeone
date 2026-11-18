# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Other Expenses: create a payment on the basis — Cash Payment, Bank Payment, Payment Order (FIN-413).

Source of truth: docs/фінанси/інші-витрати.md (section «Введення на підставі»). The payment is created in the currency
of settlements of the contract; the amount is the remainder to pay (А8) of the document. Filling the other fields of the
target is up to the «money» subsystem.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

SOURCE = "Other Expenses"
TARGETS = ("Cash Payment", "Bank Payment", "Payment Order")
SUPPLIER_SETTLEMENTS = "Supplier Settlements"
SUPPLIER_PAYMENT = "supplier_payment"
BY_DOCUMENTS = "by_documents"
CENT = Decimal("0.01")

MESSAGE_NOT_POSTED = "Документ-підставу не проведено"
MESSAGE_PAID = "Документ вже повністю оплачено"


def _d(value):
    return Decimal(str(value or 0))


def _round(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _paid(source) -> Decimal:
    """Σ payments already credited to the document: «Видаток» of «Борг» whose settlement document is the source."""
    rows = frappe.get_all(
        SUPPLIER_SETTLEMENTS,
        filters={
            "settlement_document_type": SOURCE,
            "settlement_document": source.name,
            "settlement_type": "debt",
            "direction": "expense",
        },
        fields=["amount_currency"],
    )
    return sum((_d(row.amount_currency) for row in rows), Decimal(0))


def _contract_debt(source) -> Decimal:
    """Debt of the counterparty under the contract: receipts minus expenses of «Борг»."""
    rows = frappe.get_all(
        SUPPLIER_SETTLEMENTS,
        filters={
            "organization": source.organization,
            "counterparty": source.counterparty,
            "contract": source.contract,
            "settlement_type": "debt",
        },
        fields=["amount_currency", "direction"],
    )
    return sum((_d(r.amount_currency) * (1 if r.direction == "receipt" else -1) for r in rows), Decimal(0))


def _due(source, contract) -> Decimal:
    total = _d(source.supplier_settlements_rows()[0]["amount_currency"])
    if contract.settlement_mode == BY_DOCUMENTS:
        return total - _paid(source)
    return min(total, _contract_debt(source))


def _vat_rate(source):
    rates = {row.get("vat_rate") for row in source.get("expenses") or [] if row.get("vat_rate")}
    return rates.pop() if len(rates) == 1 else None


@frappe.whitelist()
def make_payment_from_other_expenses(source_name, target_doctype):
    if target_doctype not in TARGETS:
        frappe.throw(f"Введення на підставі „Інші витрати“ недоступне для {target_doctype}")
    source = frappe.get_doc(SOURCE, source_name)
    if source.docstatus != 1:
        frappe.throw(MESSAGE_NOT_POSTED)
    contract = frappe.db.get_value(
        "Counterparty Contract", source.contract, ["settlement_currency", "settlement_mode"], as_dict=True
    )
    if not contract:
        frappe.throw("У документа не заповнено договір")
    due = _round(_due(source, contract))
    if due <= 0:
        frappe.throw(MESSAGE_PAID)

    currency = contract.settlement_currency or source.currency
    today = frappe.utils.nowdate()
    doc = frappe.new_doc(target_doctype)
    doc.organization = source.organization
    doc.counterparty = source.counterparty
    doc.operation_kind = SUPPLIER_PAYMENT
    doc.currency = currency
    doc.posting_date = today
    doc.document_amount = float(due)
    meta = frappe.get_meta(target_doctype)
    rate = None
    if meta.has_field("exchange_rate"):
        from hivefirm.money.doctype.cash_receipt.cash_receipt_form import get_rate

        rate = get_rate(currency, today)
        if rate:
            doc.exchange_rate, doc.exchange_multiplicity = rate
    if meta.has_field("posting_time"):
        doc.posting_time = frappe.utils.nowtime()

    total = _d(source.document_amount)
    vat = _round(_d(source.vat_total) * due / total) if total else Decimal(0)
    detail = {"contract": source.contract, "payment_amount": float(due), "vat_amount": float(vat)}
    vat_rate = _vat_rate(source)
    if vat_rate:
        detail["vat_rate"] = vat_rate
    if target_doctype == "Payment Order":
        detail.update(basis_document_type=SOURCE, basis_document=source.name)
    else:
        detail.update(settlement_document_type=SOURCE, settlement_document=source.name, settlement_type="debt")
        detail.update(settlement_amount=float(due))
        if rate:
            detail.update(settlement_rate=rate[0], settlement_multiplicity=rate[1])
    doc.append("payment_details", detail)
    if meta.has_field("total_vat"):
        doc.total_vat = float(vat)
    return doc
