# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import re

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

from beeone_app.company import enums

DOCTYPE = "Numbering Setting"

# The platform DocType already has every field; HiveFirm overrides what differs from the spec.
PROPERTIES = [
    ("scope", "length", "140", "Int"),
    ("scope_field", "length", "140", "Int"),
    ("date_field", "length", "140", "Int"),
    ("prefix", "length", "50", "Int"),
    ("prefix", "reqd", "0", "Check"),
    ("separator", "length", "5", "Int"),
    ("digits", "default", "8", "Text"),
    ("digits", "reqd", "1", "Check"),
    ("scope_chars", "default", "0", "Text"),
    ("reset", "options", None, "Text"),
    ("reset", "default", "yearly", "Text"),
    ("reset", "reqd", "1", "Check"),
    ("setting_key", "length", "140", "Int"),
]

# Platform values of `reset` before HiveFirm lowercased them.
_LEGACY_RESET = {"Never": "never", "Yearly": "yearly", "Monthly": "monthly"}

ADMIN_ROLE = "Адміністратор"


def ensure_fields():
    """Idempotently override platform Numbering Setting metadata and permissions."""
    for fieldname, prop, value, prop_type in PROPERTIES:
        if prop == "options":
            value = enums.options("numbering_reset")
        make_property_setter(DOCTYPE, fieldname, prop, value, prop_type, validate_fields_for_doctype=False)
    _migrate_reset_values()
    _ensure_permissions()
    frappe.clear_cache(doctype=DOCTYPE)


def _migrate_reset_values():
    for old, new in _LEGACY_RESET.items():
        frappe.db.sql("update `tabNumbering Setting` set reset=%s where reset=%s", (new, old))


def _ensure_permissions():
    """Everybody reads; only the administrator creates and changes (System Manager kept)."""
    wanted = [
        {"role": "All", "read": 1},
        {"role": "System Manager", "read": 1, "write": 1, "create": 1, "delete": 1},
        {"role": ADMIN_ROLE, "read": 1, "write": 1, "create": 1, "delete": 1},
    ]
    for perm in wanted:
        if not frappe.db.exists("Role", perm["role"]):
            continue
        filters = {"parent": DOCTYPE, "role": perm["role"], "permlevel": 0}
        name = frappe.db.get_value("Custom DocPerm", filters)
        if name:
            frappe.db.set_value("Custom DocPerm", name, {k: v for k, v in perm.items() if k != "role"})
            continue
        frappe.get_doc({"doctype": "Custom DocPerm", "parent": DOCTYPE, "permlevel": 0, **perm}).insert(
            ignore_permissions=True
        )


# ---------------------------------------------------------------- checks on save (KOM-166)

PREFIX_RE = re.compile(r"^[A-Za-zА-Яа-яІіЇїЄєҐґ0-9/-]*$")
SEPARATORS = ("-", "/", ".", "")
DATE_TYPES = ("Date", "Datetime")
DEFAULT_DATE_FIELDS = ("creation", "modified")


def _blank(value):
    return value is None or not str(value).strip()


def _field_type(ref_doctype, fieldname):
    """Fieldtype of a document field, None when the document has no such field."""
    field = frappe.get_meta(ref_doctype).get_field(fieldname)
    if field:
        return field.fieldtype
    return "Datetime" if fieldname in DEFAULT_DATE_FIELDS else None


def _not_found(fieldname, ref_doctype):
    frappe.throw(f"Поле „{fieldname}“ не знайдено в документі „{ref_doctype}“")


def validate(doc, method=None):
    ref = doc.get("ref_doctype")
    if _blank(ref):
        frappe.throw("Вкажіть вид документа")
    if not frappe.db.exists("DocType", ref) or frappe.db.get_value("DocType", ref, "autoname") != "numbering":
        frappe.throw("Вид документа не нумерується за правилами")
    _check_unique(doc, ref)
    _check_scope_field(doc, ref)
    _check_date_field(doc, ref)
    _check_prefix(doc)
    _check_digits(doc)
    _check_scope_chars(doc)
    if _blank(doc.get("reset")):
        frappe.throw("Не заповнено поле „Період скидання“")
    if (doc.get("separator") or "") not in SEPARATORS:
        frappe.throw("Розділювач має бути „-“, „/“, „.“ або порожнім")


def _check_unique(doc, ref):
    scope = doc.get("scope") or ""
    filters = {"ref_doctype": ref}
    if not doc.is_new():
        filters["name"] = ["!=", doc.name]
    for other in frappe.get_all("Numbering Setting", filters=filters, fields=["scope"], ignore_permissions=True):
        if (other.scope or "") == scope:
            frappe.throw("Правило нумерації для цього виду документа й області вже існує")


def _check_scope_field(doc, ref):
    scope_field = doc.get("scope_field")
    if not _blank(scope_field):
        if _field_type(ref, scope_field) is None:
            _not_found(scope_field, ref)
    elif not _blank(doc.get("scope")):
        frappe.throw("Вкажіть поле області")


def _check_date_field(doc, ref):
    date_field = doc.get("date_field")
    if _blank(date_field):
        return
    fieldtype = _field_type(ref, date_field)
    if fieldtype is None:
        _not_found(date_field, ref)
    if fieldtype not in DATE_TYPES:
        frappe.throw(f"Поле „{date_field}“ не є датою")


def _check_prefix(doc):
    if not PREFIX_RE.match(doc.get("prefix") or ""):
        frappe.throw("Префікс містить недопустимі символи")


def _int(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _check_digits(doc):
    if not 1 <= _int(doc.get("digits")) <= 12:
        frappe.throw("Кількість цифр має бути від 1 до 12")


def _check_scope_chars(doc):
    chars = _int(doc.get("scope_chars"))
    if chars < 0:
        frappe.throw("Кількість символів області не може бути від'ємною")
    if chars > 0 and _blank(doc.get("scope")):
        frappe.throw("Для символів області потрібна область")
