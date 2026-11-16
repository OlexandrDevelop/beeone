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
    from hivefirm.tests.factories.payroll import make_work_schedule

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
