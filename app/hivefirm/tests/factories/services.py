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
