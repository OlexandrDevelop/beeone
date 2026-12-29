"""Context of the print form «Видатковий касовий ордер (КО-2)» of Cash Payment (GRO-135)."""

import frappe

# corresponding account by operation kind (plan of accounts of enterprises)
CORRESPONDING_ACCOUNT = {
    "supplier_payment": "631",
    "customer_refund": "681",
    "advance_issue": "372",
    "payroll": "661",
    "to_bank": "311",
}


def format_amount(value) -> str:
    """1250.5 -> «1 250,50»."""
    return f"{float(value or 0):,.2f}".replace(",", "\u00a0").replace(".", ",")


def cash_payment_order_context(doc):
    """Values of the КО-2 form; the language of the form is always uk."""
    if isinstance(doc, str):
        doc = frappe.get_doc("Cash Payment", doc)
    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou", "rnokpp"], as_dict=True) or {}
    cashier = None
    if doc.get("cashier"):
        cashier = frappe.db.get_value("Employee", doc.cashier, "employee_name")
    return {
        "organization_name": org.get("full_name") or org.get("title") or doc.organization,
        "edrpou": org.get("edrpou") or org.get("rnokpp") or "",
        "account": CORRESPONDING_ACCOUNT.get(doc.operation_kind, ""),
        "amount": format_amount(doc.document_amount),
        "cashier_name": cashier or doc.get("cashier") or "",
    }
