# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Payment QR payload of the NBU format, version 002 (PRD-038).

Source of truth: docs/продажі/замовлення-покупця.md, "Друковані форми" (Рахунок на оплату).
"""

import frappe

from beeone_app.sales.print_format.nbu_qr import build_payment_qr


def build_nbu_qr(order) -> str:
    """Text of the QR for a Customer Order (a doc or its name); "" when the bank account is empty."""
    if isinstance(order, str):
        order = frappe.get_doc("Customer Order", order)
    return build_payment_qr(order, "Оплата за замовленням")


def order_payment_qr(order) -> str:
    """Jinja method of the print form «invoice_for_payment»: the QR text of the order (frappe.call takes no document)."""
    return build_nbu_qr(order)
