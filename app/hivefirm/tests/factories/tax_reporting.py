# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Factories for tax_reporting test data (Report Kind, Tax Parameter, Reporting Setting)."""

import random

import frappe
from hivefirm.tests.factories import make_tag


def _ensure_roles():
    """Ensure standard accounting and administration roles exist in Frappe DB."""
    if frappe and hasattr(frappe, "db") and frappe.db and hasattr(frappe.db, "exists"):
        for role_name in ("Головний бухгалтер", "Бухгалтер", "Керівник", "Адміністратор"):
            try:
                if not frappe.db.exists("Role", role_name):
                    frappe.get_doc({
                        "doctype": "Role",
                        "role_name": role_name,
                        "desk_access": 1,
                    }).insert(ignore_permissions=True)
            except Exception:
                pass


def make_report_kind(**values):
    """Create a Report Kind catalog entry for testing."""
    _ensure_roles()
    tag = make_tag()
    doc_values = {
        "doctype": "Report Kind",
        "code": f"rep_{tag}",
        "title": f"Report Kind {tag}",
        "periodicity": "quarter",
        "generator": "hivefirm.tax_reporting.gen",
        "signer_role": "Керівник",
        "is_submitted": 0,
        "is_active": 1,
        "deletion_mark": 0,
    }
    if values.get("is_submitted") == 1:
        if "form_code" not in values:
            doc_values["form_code"] = "J02001"
        if "form_sub" not in values:
            doc_values["form_sub"] = "01"
        if "form_version" not in values:
            doc_values["form_version"] = "26"
        if "xsd_name" not in values:
            doc_values["xsd_name"] = "J0200126.xsd"
        if "deadline_days" not in values:
            doc_values["deadline_days"] = 20

    doc_values.update(values)
    doc = frappe.get_doc(doc_values)
    doc.insert(ignore_permissions=True)
    return doc


def make_tax_parameter(**values):
    """Create a Tax Parameter register record; the default date is unique per call."""
    if "valid_from" not in values:
        # a random day in 2001–2025 keeps (valid_from, parameter, organization) conflict-free
        values["valid_from"] = str(frappe.utils.add_days("2001-01-01", random.randint(0, 9000)))
    doc_values = {
        "doctype": "Tax Parameter",
        "parameter": "min_wage",
        "value": 8647,
    }
    doc_values.update(values)
    doc = frappe.get_doc(doc_values)
    doc.insert(ignore_permissions=True)
    return doc


def make_reporting_setting(**values):
    """Create a Reporting Setting; a new Organization is made unless one is given (one setting per organization)."""
    _ensure_roles()
    if not values.get("organization"):
        from hivefirm.tests.factories.company import make_organization

        values["organization"] = make_organization().name
    doc_values = {
        "doctype": "Reporting Setting",
        "tax_office_code": "2600",
        "provider": "iit_eusign",
        "sign_level": "cades_t",
        "ca_mode": "online",
        "dps_environment": "production",
    }
    doc_values.update(values)
    doc = frappe.get_doc(doc_values)
    doc.insert(ignore_permissions=True)
    return doc
