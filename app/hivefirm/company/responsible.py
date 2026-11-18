# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Responsible person on a document date (KOM-155)."""

import frappe
from frappe.utils import getdate
from hivefirm.company import enums
from hivefirm.company.doctype.responsible_person.responsible_person import short_signature


HEAD_POSITION = "Керівник"


def get_responsible(organization, kind, on_date):
    """The latest assignment of the kind with valid_from <= on_date; None when there is none.

    Fallbacks when there is no record: the head of a sole proprietor is the organization's
    proprietor_name (source "organization"); a VAT authorized person is the head on the same
    date (source "head_fallback"). Other kinds give None: the signature line stays empty.
    """
    if not organization or not kind:
        return None
    record = _latest_record(organization, kind, on_date)
    if record:
        return _result(record, "record")
    if kind == "head":
        return _proprietor(organization)
    if kind == "vat_authorized":
        head = get_responsible(organization, "head", on_date)
        if head:
            return {**head, "source": "head_fallback"}
    return None


def get_responsible_list(organization, on_date):
    """{kind: result} for every kind that has an assignment (or a fallback) on the date."""
    result = {}
    for kind in enums.options("responsible_kind").split("\n"):
        found = get_responsible(organization, kind, on_date)
        if found:
            result[kind] = found
    return result


def responsible_jinja(doc, kind):
    """Jinja helper: the responsible person on the document date of doc.organization."""
    get = doc.get if hasattr(doc, "get") else lambda key: getattr(doc, key, None)
    on_date = get("posting_date") or get("date")
    return get_responsible(get("organization"), kind, on_date)


def _latest_record(organization, kind, on_date):
    if not on_date:
        return None
    rows = frappe.get_all(
        "Responsible Person",
        filters={
            "organization": organization,
            "responsible_kind": kind,
            "deletion_mark": 0,
            "valid_from": ["<=", getdate(on_date)],
        },
        fields=["person_name", "position_name", "employee"],
        order_by="valid_from desc, creation desc",
        limit=1,
    )
    return rows[0] if rows else None


def _result(record, source):
    return {
        "person_name": record.get("person_name"),
        "position_name": record.get("position_name"),
        "short": short_signature(record.get("person_name")),
        "employee": record.get("employee"),
        "source": source,
    }


def _proprietor(organization):
    values = frappe.db.get_value(
        "Organization", organization, ["legal_entity_kind", "proprietor_name"], as_dict=True
    )
    if not values or values.legal_entity_kind != "individual_entrepreneur" or not values.proprietor_name:
        return None
    return _result(
        {"person_name": values.proprietor_name, "position_name": HEAD_POSITION, "employee": None},
        "organization",
    )
