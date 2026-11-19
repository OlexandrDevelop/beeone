# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Thin layer between the retail subsystem and the tax book (ROZ-086).

Source of truth: docs/роздріб/чек.md (Рухи по регістрах › Книга обліку доходів і витрат),
docs/компанія/облікова-політика.md, docs/звітність/регістр-книга-обліку.md.
"""

import frappe

SINGLE_TAX_SYSTEMS = ("simplified_1", "simplified_2", "simplified_3", "simplified_4")


def book_kind(organization, date=None):
    """The book the organization keeps at the date, by its accounting policy.

    "fop_general" — a sole proprietor on the general system; "fop_single" — a sole proprietor on the single tax;
    "llc_single3" — a legal entity on the single tax; None — any other organization (including a legal entity on the general system).
    """
    if not organization:
        return None
    kind = frappe.db.get_value("Organization", organization, "legal_entity_kind")
    if not kind:
        return None
    filters = {"organization": organization}
    if date:
        filters["valid_from"] = ["<=", date]
    system = frappe.db.get_value("Accounting Policy", filters, "tax_system", order_by="valid_from desc")
    if not system:
        system = frappe.db.get_value("Organization", organization, "current_tax_system")
    if kind == "individual_entrepreneur":
        if system == "general":
            return "fop_general"
        if system in SINGLE_TAX_SYSTEMS:
            return "fop_single"
    elif kind == "legal_entity" and system in SINGLE_TAX_SYSTEMS:
        return "llc_single3"
    return None
