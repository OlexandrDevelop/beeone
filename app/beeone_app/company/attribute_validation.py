# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Checks of additional attribute values on saving an object (KOM-150).

Source of truth: docs/компанія/додаткові-реквізити.md, docs/компанія/види-додаткових-реквізитів.md.
"""

import re

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.company.attributes import (
    ATTRIBUTE_COLUMN,
    KIND,
    LIST_TYPE,
    PRIMITIVE_TYPES,
    VALUE_COLUMN,
    VALUES_FIELD,
    _existing_values,
    effective_attributes,
    effective_precision,
)

ADMIN_ROLE = "Адміністратор"
INT_RE = re.compile(r"^[+-]?\d+$")


def _empty(value):
    return value is None or (isinstance(value, str) and value.strip() == "")


def _fits_type(value_type, precision, value, list_values):
    text = str(value).strip() if not isinstance(value, str) else value.strip()
    if value_type == "Int":
        return bool(INT_RE.match(text))
    if value_type in ("Float", "Currency"):
        try:
            float(text.replace(",", "."))
        except ValueError:
            return False
        return True
    if value_type in ("Date", "Datetime"):
        try:
            getdate(text) if value_type == "Date" else frappe.utils.get_datetime(text)
        except Exception:
            return False
        return True
    if value_type == "Check":
        return text in ("0", "1")
    if value_type == "Data":
        return precision is None or len(value if isinstance(value, str) else text) <= precision
    if value_type == LIST_TYPE:
        return text in list_values
    # DocType: an existing record
    return bool(frappe.db.exists(value_type, text))


def value_matches(entry, value):
    """True when the value belongs to at least one value type of the kind."""
    list_values = {row["list_value"] for row in entry["list_values"]}
    for row in entry["value_types"]:
        value_type = row.get("value_type")
        if value_type and _fits_type(value_type, effective_precision(row), value, list_values):
            return True
    return False


def _is_privileged():
    if frappe.flags.in_import or frappe.flags.in_install or frappe.flags.in_migrate:
        return True
    if frappe.session.user == "Administrator":
        return True
    return ADMIN_ROLE in frappe.get_roles()


def _values_of(rows):
    """{kind: sorted non-empty values} of value rows."""
    result = {}
    for row in rows:
        kind = row.get(ATTRIBUTE_COLUMN)
        if kind:
            result.setdefault(kind, [])
            if not _empty(row.get(VALUE_COLUMN)):
                result[kind].append(str(row.get(VALUE_COLUMN)))
    return {kind: sorted(values) for kind, values in result.items()}


def validate_attribute_values(doc, method=None):
    """Required, read-only and value-type checks of `attribute_values` of the object."""
    if not frappe.get_meta(doc.doctype).has_field(VALUES_FIELD):
        return
    from beeone_app.company.settings import is_enabled

    if not is_enabled("use_additional_attributes"):
        return

    name = None if doc.is_new() else doc.name
    entries = {e["attribute_kind"]: e for e in effective_attributes(doc.doctype, name, include_existing=True)}
    rows = doc.get(VALUES_FIELD) or []

    for row in rows:
        kind = row.get(ATTRIBUTE_COLUMN)
        if kind and kind not in entries and not _empty(row.get(VALUE_COLUMN)):
            frappe.throw(_("Вид „{0}“ не належить наборам об'єкта").format(_title(kind)))
        if kind in entries and not _empty(row.get(VALUE_COLUMN)):
            if not value_matches(entries[kind], row.get(VALUE_COLUMN)):
                frappe.throw(_("Значення додаткового реквізиту „{0}“ не відповідає типу").format(entries[kind]["title"]))

    filled = _values_of(rows)
    for kind, entry in entries.items():
        required = entry["required"] or frappe.db.get_value(KIND, kind, "required")
        if required and not filled.get(kind):
            frappe.throw(_("Не заповнено додатковий реквізит „{0}“").format(entry["title"]))

    if _is_privileged() or doc.flags.ignore_permissions:
        return
    read_only = [kind for kind, entry in entries.items() if entry["read_only"]]
    if not read_only:
        return
    before = _values_of([r for kinds in _existing_values(doc.doctype, name).values() for r in kinds]) if name else {}
    for kind in read_only:
        if before.get(kind, []) != filled.get(kind, []):
            frappe.throw(_("Додатковий реквізит „{0}“ доступний лише для читання").format(entries[kind]["title"]))


def _title(kind):
    return frappe.db.get_value(KIND, kind, "title") or kind


def validate_doc(doc, method=None):
    """doc_events hook: runs the check for every DocType that has `attribute_values`."""
    validate_attribute_values(doc, method)
