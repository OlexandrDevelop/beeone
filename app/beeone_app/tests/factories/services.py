"""Factories for services test data."""

import random
import string

import frappe


def _tag(length=6):
    return "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(length))


def make_resource_kind(**values):
    """Create a Resource Kind catalog entry."""
    tag = _tag()
    doc_values = {
        "doctype": "Resource Kind",
        "title": f"Resource Kind {tag}",
        "resource_type": "equipment",
        "comment": None,
        "deletion_mark": 0,
    }
    doc_values.update(values)
    doc = frappe.get_doc(doc_values)
    doc.insert(ignore_permissions=True)
    return doc


def make_work_kind(**values):
    """Create a Work Kind catalog entry."""
    tag = _tag()
    is_group = values.get("is_group", 0)
    doc_values = {
        "doctype": "Work Kind",
        "title": f"Work Kind {tag}",
        "is_group": is_group,
        "is_billable": 0 if is_group else 1,
        "deletion_mark": 0,
        "comment": None,
    }
    doc_values.update(values)
    doc = frappe.get_doc(doc_values)
    doc.insert(ignore_permissions=True)
    return doc


def make_enterprise_resource(**values):
    """Create an Enterprise Resource: equipment kind and a five-day schedule unless given."""
    from beeone_app.tests.factories.payroll import make_work_schedule

    tag = _tag()
    doc_values = {
        "doctype": "Enterprise Resource",
        "title": f"Resource {tag}",
        "capacity": 1,
        "is_active": 1,
        "deletion_mark": 0,
    }
    if "resource_kind" not in values:
        doc_values["resource_kind"] = make_resource_kind().name
    if "work_schedule" not in values:
        doc_values["work_schedule"] = make_work_schedule().name
    doc_values.update(values)
    doc = frappe.get_doc(doc_values)
    doc.insert(ignore_permissions=True)
    return doc


def make_piecework_order(**values):
    """Create a Piecework Order: new organization and department unless given, one works row unless 'works' given."""
    from beeone_app.tests.factories.company import make_business_unit, make_beeone_settings, make_organization
    from beeone_app.tests.factories.payroll import make_employee
    from beeone_app.tests.factories.products import make_item

    from beeone_app.tests.factories.company import make_currency

    flags = {"use_payroll": 1, "use_piecework": 1, "accounting_start_date": "2026-01-01"}
    if not frappe.db.get_single_value("BeeOne Settings", "accounting_currency"):
        flags["accounting_currency"] = make_currency().name
    make_beeone_settings(**flags)
    organization = values.get("organization") or make_organization().name
    doc_values = {
        "doctype": "Piecework Order",
        "posting_date": frappe.utils.today(),
        "organization": organization,
        "department": values.get("department") or make_business_unit(unit_type="department").name,
    }
    doc_values.update(values)
    if "works" not in doc_values:
        item = make_item(item_type="service")
        doc_values["works"] = [{
            "employee": make_employee(organization=organization).name,
            "item": item.name,
            "uom": item.stock_uom,
            "conversion_factor": 1,
            "qty": 2,
            "rate": 10,
        }]
    doc = frappe.get_doc(doc_values)
    doc.insert(ignore_permissions=True)
    return doc


def make_time_sheet_entry(**values):
    """Create a Time Sheet Entry: time tracking on, new organization, department and employee, one entries row unless 'entries' given."""
    from beeone_app.tests.factories.company import make_business_unit, make_currency, make_beeone_settings, make_organization
    from beeone_app.tests.factories.payroll import make_employee

    flags = {"use_time_tracking": 1, "accounting_start_date": "2026-01-01"}
    if not frappe.db.get_single_value("BeeOne Settings", "accounting_currency"):
        flags["accounting_currency"] = make_currency().name
    make_beeone_settings(**flags)
    organization = values.get("organization") or make_organization().name
    doc_values = {
        "doctype": "Time Sheet Entry",
        "posting_date": frappe.utils.today(),
        "organization": organization,
        "department": values.get("department") or make_business_unit(unit_type="department").name,
    }
    doc_values["employee"] = values.get("employee") or make_employee(organization=organization).name
    doc_values.update(values)
    if "entries" not in doc_values:
        doc_values["entries"] = [{
            "work_date": frappe.utils.today(),
            "work_kind": make_work_kind().name,
            "hours": 2,
        }]
    doc = frappe.get_doc(doc_values)
    doc.insert(ignore_permissions=True)
    return doc
