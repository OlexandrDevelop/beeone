"""Helpers shared by the dossier sections built from the counterparty subsystem data."""

import frappe


def column(fieldname, label, fieldtype="Data", total=None):
    col = {"fieldname": fieldname, "label": label, "fieldtype": fieldtype}
    if total:
        col["total"] = total
    return col


def title(doctype, name):
    """Display title of a linked record: its title field, else the name."""
    if not name:
        return ""
    title_field = frappe.get_meta(doctype).title_field
    value = frappe.db.get_value(doctype, name, title_field) if title_field else None
    return value or name
