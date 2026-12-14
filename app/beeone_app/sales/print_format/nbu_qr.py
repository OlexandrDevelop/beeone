# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""One builder of the payment QR payload of the NBU format, version 002, shared by the print forms of
the Customer Order (PRD-038) and the Sales Invoice for Payment (PRD-048)."""

import frappe


def build_payment_qr(doc, purpose_label: str) -> str:
    """Text of the QR for a document with bank_account/organization/currency/document_amount/posting_date.

    One field per line: BCD, 002, 1, UCT, empty (BIC), recipient, IBAN, currency+amount, EDRPOU,
    two empty fields (purpose code, reference), purpose. "" when the bank account or IBAN is empty.
    """
    if not doc.get("bank_account"):
        return ""

    iban = (frappe.db.get_value("Bank Account", doc.bank_account, "iban") or "").replace(" ", "").upper()
    if not iban:
        return ""
    if not iban.startswith("UA"):
        iban = "UA" + iban

    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou", "rnokpp"], as_dict=True) or {}
    name = org.get("full_name") or org.get("title") or doc.organization
    code = org.get("edrpou") or org.get("rnokpp") or ""
    currency = doc.get("currency") or "UAH"
    amount = f"{currency}{float(doc.get('document_amount') or 0):.2f}"
    date = frappe.utils.formatdate(doc.posting_date, "yyyy-mm-dd")
    purpose = f"{purpose_label} {doc.name} від {date}"
    return "\n".join(["BCD", "002", "1", "UCT", "", name, iban, amount, code, "", "", purpose])
