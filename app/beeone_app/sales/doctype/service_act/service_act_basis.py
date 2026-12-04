# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Service Act as a basis: Tax Invoice, Cash Receipt, Bank Receipt (PRD-097).

Source of truth: docs/продажі/акт-виконаних-робіт.md («Введення на підставі»). The Tax Invoice takes the counterparty,
the contract and the rows of the act (the rules of the subsystem `пдв`); the receipts take the counterparty, the
contract, the currency and the unpaid remainder of the debt under the act. Only a posted act is a basis. The pairs are
registered in `beeone_app/sales/platform.py` (`BASIS`); the filling of the other fields is done by the subsystems
`пдв` and `гроші`.
"""

from decimal import Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing

ACT = "Service Act"
TAX_INVOICE = "Tax Invoice"
SETTLEMENTS = "Customer Settlements"
BY_DOCUMENTS = "by_documents"
EPSILON = Decimal("0.005")


def _act(source_name):
    act = frappe.get_doc(ACT, source_name)
    if act.docstatus != 1:
        frappe.throw("Акт виконаних робіт не проведено")
    return act


def tax_invoice_rows(act) -> list[dict]:
    """One element per row of the act: item, qty, price, amount, vat_rate, vat_amount."""
    if isinstance(act, str):
        act = frappe.get_doc(ACT, act)
    return [
        {
            "item": row.get("item"),
            "qty": row.get("qty"),
            "price": row.get("price"),
            "amount": row.get("amount"),
            "vat_rate": row.get("vat_rate"),
            "vat_amount": row.get("vat_amount"),
        }
        for row in act.get("services") or []
        if row.get("item")
    ]


def unpaid_balance(act) -> Decimal:
    """Unpaid remainder of the debt under the act in the settlement currency of the contract.

    The balance of the register «Розрахунки з покупцями» of the kind «Борг»: by the act under `by_documents`, by the
    contract under `by_contract`.
    """
    if not act.get("contract"):
        return Decimal(0)
    mode = frappe.db.get_value("Counterparty Contract", act.contract, "settlement_mode")
    conditions = [
        "`organization` = %(organization)s",
        "`counterparty` = %(counterparty)s",
        "`contract` = %(contract)s",
        "`settlement_type` = 'debt'",
    ]
    values = {
        "organization": act.get("organization"),
        "counterparty": act.get("counterparty"),
        "contract": act.contract,
    }
    if mode == BY_DOCUMENTS:
        conditions += ["`settlement_document_type` = %(kind)s", "`settlement_document` = %(document)s"]
        values.update(kind=ACT, document=act.name)
    total = frappe.db.sql(
        f"select coalesce(sum(`amount_currency`), 0) from `tab{SETTLEMENTS}` where {' and '.join(conditions)}",
        values,
    )[0][0]
    return pricing._dec(total)


def _receipt(target, source_name):
    act = _act(source_name)
    balance = unpaid_balance(act)
    if balance <= EPSILON:
        frappe.throw(f"За актом „{act.name}“ немає неоплаченого залишку")
    currency = None
    if act.get("contract"):
        currency = frappe.db.get_value("Counterparty Contract", act.contract, "settlement_currency")
    doc = frappe.new_doc(target)
    doc.operation_kind = "customer_payment"
    doc.organization = act.get("organization")
    doc.counterparty = act.get("counterparty")
    doc.currency = currency or act.get("currency")
    doc.document_amount = float(balance.quantize(Decimal("0.01")))
    if frappe.get_meta(target).has_field("contract"):
        doc.contract = act.get("contract")
    if act.get("business_line") and frappe.get_meta(target).has_field("business_line"):
        doc.business_line = act.business_line
    return doc


@frappe.whitelist()
def make_cash_receipt(source_name):
    return _receipt("Cash Receipt", source_name)


@frappe.whitelist()
def make_bank_receipt(source_name):
    return _receipt("Bank Receipt", source_name)


@frappe.whitelist()
def make_tax_invoice(source_name):
    act = _act(source_name)
    doc = frappe.new_doc(TAX_INVOICE)
    doc.operation_kind = "shipment"
    doc.organization = act.get("organization")
    doc.counterparty = act.get("counterparty")
    doc.contract = act.get("contract")
    doc.currency = act.get("currency")
    doc.base_document_type = ACT
    doc.base_document = act.name
    for row in tax_invoice_rows(act):
        doc.append(
            "items",
            {
                "item": row["item"],
                "qty": row["qty"],
                "price": row["price"],
                "base": row["amount"],
                "vat_rate": row["vat_rate"],
                "vat_amount": row["vat_amount"],
            },
        )
    return doc
