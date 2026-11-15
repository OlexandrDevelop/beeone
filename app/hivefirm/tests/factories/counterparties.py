# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Test data factories for the counterparties module."""

from hivefirm.tests.factories import make_tag

import frappe


def make_counterparty_access_group(**values):
    """Create a Counterparty Access Group with a unique default name."""
    tag = make_tag()
    defaults = {
        "doctype": "Counterparty Access Group",
        "access_group_name": f"Access Group {tag}",
        "comment": None,
        "deletion_mark": 0,
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_contact_info(owner_type, owner, **rows):
    """Create a Contact Info row for an existing owner."""
    values = {
        "doctype": "Contact Info",
        "owner_type": owner_type,
        "owner": owner,
        "line_no": 1,
        "kind": "work_phone",
        "type": "phone",
        "presentation": "+380 (44) 123-45-67",
        "phone_country_code": "+380",
        "phone_area_code": "44",
        "phone_number": "1234567",
        "phone_digits": "380441234567",
    }
    values.update(rows)
    doc = frappe.get_doc(values)
    doc.insert(ignore_permissions=True)
    return doc


def make_counterparty(**values):
    """Create a Counterparty element: legal entity, customer, unique name."""
    tag = make_tag()
    defaults = {
        "doctype": "Counterparty",
        "counterparty_name": f"Counterparty {tag}",
        "is_group": 0,
        "counterparty_kind": "legal_entity",
        "is_customer": 1,
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_counterparty_group(**values):
    """Create a Counterparty group."""
    values.setdefault("counterparty_name", f"Counterparty Group {make_tag()}")
    values["is_group"] = 1
    return make_counterparty(**values)
