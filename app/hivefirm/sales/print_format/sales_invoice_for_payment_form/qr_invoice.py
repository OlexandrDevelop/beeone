# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment QR payload of the NBU format, version 002, for a Sales Invoice for Payment (PRD-048).

Source of truth: docs/продажі/рахунок-на-оплату.md, "Друковані форми" (Рахунок на оплату).
"""

import frappe


def build_nbu_qr(invoice) -> str:
    """Text of the QR for a Sales Invoice for Payment (a doc or its name); "" when the bank account is empty.

    One field per line: BCD, 002, 1, UCT, empty, recipient, IBAN, currency+amount, EDRPOU,
    two empty fields, purpose.
    """
    if isinstance(invoice, str):
        invoice = frappe.get_doc("Sales Invoice for Payment", invoice)
    if not invoice.get("bank_account"):
        return ""

    iban = (frappe.db.get_value("Bank Account", invoice.bank_account, "iban") or "").replace(" ", "").upper()
    if not iban:
        return ""
    if not iban.startswith("UA"):
        iban = "UA" + iban

    org = frappe.db.get_value("Organization", invoice.organization, ["full_name", "title", "edrpou", "rnokpp"], as_dict=True) or {}
    name = org.get("full_name") or org.get("title") or invoice.organization
    code = org.get("edrpou") or org.get("rnokpp") or ""
    currency = invoice.get("currency") or "UAH"
    amount = f"{currency}{float(invoice.get('document_amount') or 0):.2f}"
    date = frappe.utils.formatdate(invoice.posting_date, "yyyy-mm-dd")
    purpose = f"Оплата за рахунком {invoice.name} від {date}"
    return "\n".join(["BCD", "002", "1", "UCT", "", name, iban, amount, code, "", "", purpose])


def invoice_payment_qr(invoice) -> str:
    """Jinja method of the print form «Invoice for Payment»: the QR text of the invoice (frappe.call takes no document)."""
    return build_nbu_qr(invoice)
