"""Predefined company data created at install and migrate."""

import frappe

PREDEFINED_BUSINESS_UNITS = (
    ("main_warehouse", "Основний склад", "warehouse"),
    ("main_department", "Основний підрозділ", "department"),
)


def ensure_business_unit_predefined_field():
    """Point the Business Unit Catalog record at its predefined field."""
    from beeone_app.company.platform import ensure_business_unit_catalog

    ensure_business_unit_catalog()
    name = frappe.db.get_value("Catalog", {"catalog_doctype": "Business Unit"})
    if frappe.db.get_value("Catalog", name, "predefined_field") != "predefined":
        frappe.db.set_value("Catalog", name, "predefined_field", "predefined")
        from frappe.beeone import catalog_meta

        catalog_meta.clear_cache()
        frappe.clear_document_cache("Catalog", name)


def ensure_predefined_business_units():
    """Create the predefined Business Units idempotently; found by `predefined`, never by title."""
    if not frappe.db.table_exists("Business Unit"):
        return
    ensure_business_unit_predefined_field()
    for predefined, title, unit_type in PREDEFINED_BUSINESS_UNITS:
        if frappe.db.exists("Business Unit", {"predefined": predefined}):
            continue
        frappe.get_doc(
            {
                "doctype": "Business Unit",
                "title": title,
                "unit_type": unit_type,
                "is_group": 0,
                "predefined": predefined,
            }
        ).insert(ignore_permissions=True)


def ensure_main_cash_box(organization):
    """Create the ordinary Cash Box «Основна каса» in the accounting currency when the database has no Cash Box yet.

    Returns its name, or None when a cash box already exists or the accounting currency is not set (currency is mandatory). The element is not predefined.
    """
    if frappe.db.exists("Cash Box"):
        return None
    from beeone_app.company.settings import get_setting

    currency = get_setting("accounting_currency")
    if not currency:
        return None
    return (
        frappe.get_doc(
            {
                "doctype": "Cash Box",
                "title": "Основна каса",
                "organization": organization,
                "currency": currency,
                "cash_limit": 0,
            }
        )
        .insert(ignore_permissions=True)
        .name
    )
