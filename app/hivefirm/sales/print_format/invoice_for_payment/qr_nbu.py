# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment QR payload of the NBU format, version 002 (PRD-038).

Source of truth: docs/продажі/замовлення-покупця.md, "Друковані форми" (Рахунок на оплату).
"""

import frappe


def build_nbu_qr(order) -> str:
    """Text of the QR for a Customer Order (a doc or its name); "" when the bank account is empty.

    One field per line, in the order of the specification: service node, version,
    encoding, identification, recipient, IBAN, currency+amount, EDRPOU, purpose.
    """
    if isinstance(order, str):
        order = frappe.get_doc("Customer Order", order)
    if not order.get("bank_account"):
        return ""

    iban = (frappe.db.get_value("Bank Account", order.bank_account, "iban") or "").replace(" ", "").upper()
    if not iban:
        return ""
    if not iban.startswith("UA"):
        iban = "UA" + iban

    org = frappe.db.get_value("Organization", order.organization, ["full_name", "title", "edrpou", "rnokpp"], as_dict=True) or {}
    name = org.get("full_name") or org.get("title") or order.organization
    code = org.get("edrpou") or org.get("rnokpp") or ""
    currency = order.get("currency") or "UAH"
    amount = f"{currency}{float(order.get('document_amount') or 0):.2f}"
    date = frappe.utils.formatdate(order.posting_date, "yyyy-mm-dd")
    purpose = f"Оплата за замовленням {order.name} від {date}"
    return "\n".join(["BCD", "002", "1", "UCT", name, iban, amount, code, purpose])


def order_payment_qr(order) -> str:
    """Jinja method of the print form «invoice_for_payment»: the QR text of the order (frappe.call takes no document)."""
    return build_nbu_qr(order)
