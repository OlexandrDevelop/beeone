# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Test data factories for the counterparties module."""

from beeone_app.tests.factories import make_tag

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


def make_counterparty_contract(**values):
    """Create a Counterparty Contract: with a customer, by contract, own owner and organization.

    The settlement currency defaults to the accounting currency: another one needs use_multi_currency (KNT-021).
    A commission kind switches on its commission trade option.
    """
    from beeone_app.company.settings import get_setting
    from beeone_app.counterparties.doctype.counterparty_contract.counterparty_contract import COMMISSION_OPTIONS
    from beeone_app.tests.factories import make
    from beeone_app.tests.factories.company import enable_options, make_currency

    if values.get("contract_kind") in COMMISSION_OPTIONS:
        enable_options(COMMISSION_OPTIONS[values["contract_kind"]])
    defaults = {
        "doctype": "Counterparty Contract",
        "counterparty": values.get("counterparty") or make("Counterparty").name,
        "organization": values.get("organization") or make("Organization").name,
        "contract_kind": "with_customer",
        "contract_date": "2026-03-15",
        "settlement_currency": values.get("settlement_currency")
        or get_setting("accounting_currency")
        or make_currency("UAH").name,
        "settlement_mode": "by_contract",
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_contact_person(**values):
    """Create a Contact Person: with its own counterparty and a unique name."""
    from beeone_app.tests.factories import make

    defaults = {
        "doctype": "Contact Person",
        "contact_name": f"Contact Person {make_tag()}",
        "counterparty": values.get("counterparty") or make("Counterparty").name,
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_segment_condition(field, comparison, value):
    """Return a condition row (dict) for a counterparty segment."""
    return {"condition_field": field, "comparison": comparison, "value": value}


def make_counterparty_segment(**values):
    """Create a dynamic Counterparty Segment with one condition is_customer = 1."""
    defaults = {
        "doctype": "Counterparty Segment",
        "segment_name": f"Segment {make_tag()}",
        "segment_kind": "dynamic",
        "combine_mode": "all",
        "conditions": [make_segment_condition("is_customer", "eq", "1")],
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc
