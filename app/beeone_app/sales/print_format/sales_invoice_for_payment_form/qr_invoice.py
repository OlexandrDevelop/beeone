# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Payment QR payload of the NBU format, version 002, for a Sales Invoice for Payment (PRD-048).

Source of truth: docs/продажі/рахунок-на-оплату.md, "Друковані форми" (Рахунок на оплату).
"""

import frappe

from beeone_app.sales.print_format.nbu_qr import build_payment_qr


def build_nbu_qr(invoice) -> str:
    """Text of the QR for a Sales Invoice for Payment (a doc or its name); "" when the bank account is empty."""
    if isinstance(invoice, str):
        invoice = frappe.get_doc("Sales Invoice for Payment", invoice)
    return build_payment_qr(invoice, "Оплата за рахунком")


def invoice_payment_qr(invoice) -> str:
    """Jinja method of the print form «Invoice for Payment»: the QR text of the invoice (frappe.call takes no document)."""
    return build_nbu_qr(invoice)
