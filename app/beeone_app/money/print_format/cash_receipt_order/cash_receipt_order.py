"""Context of the print form «Прибутковий касовий ордер (КО-1)» of Cash Receipt (GRO-116)."""

import frappe

from beeone_app.money.print import format_amount

# corresponding account by operation kind (rules ПКО-1…ПКО-6 of проводки-документів.md)
CORRESPONDING_ACCOUNT = {
    "customer_payment": "361",
    "supplier_refund": "631",
    "advance_holder_return": "372",
    "from_bank": "333",
}


def cash_receipt_order_context(doc):
    """Values of the КО-1 form; the language of the form is always uk."""
    if isinstance(doc, str):
        doc = frappe.get_doc("Cash Receipt", doc)
    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou", "rnokpp"], as_dict=True) or {}
    cashier = None
    if doc.get("cashier"):
        cashier = frappe.db.get_value("Employee", doc.cashier, "employee_name")
    vat = sum(float(r.get("vat_amount") or 0) for r in (doc.get("payment_details") or []))
    return {
        "organization_name": org.get("full_name") or org.get("title") or doc.organization,
        "edrpou": org.get("edrpou") or org.get("rnokpp") or "",
        "account": CORRESPONDING_ACCOUNT.get(doc.operation_kind) or doc.get("corresponding_account") or "",
        "amount": format_amount(doc.document_amount),
        "vat": format_amount(vat) if vat else "",
        "cashier_name": cashier or doc.get("cashier") or "",
        "unposted": doc.get("docstatus") != 1,
    }
