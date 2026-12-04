# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Numbering Setting form (KOM-165, FND-004).

Source of truth: docs/компанія/нумерація.md, "Поведінка полів › Шапка".
The checks on save are KOM-166, the number algorithm is KOM-167. The key is written by the
platform validate (frappe.core.doctype.numbering_setting.setting_key) on every server save.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Numbering Setting"
ADMIN_ROLE = "Адміністратор"
SEPARATORS = ("-", "/", ".", "")
COPY_KEPT = ("digits", "reset")
DATE_TYPES = ["Date", "Datetime"]


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _set(doc, field, value):
    if isinstance(doc, dict):
        doc[field] = value
    else:
        doc.set(field, value)


def _fields(ref_doctype):
    return frappe.get_meta(ref_doctype).fields if ref_doctype and frappe.db.exists("DocType", ref_doctype) else []


def _has_field(ref_doctype, fieldname):
    return any(f.fieldname == fieldname for f in _fields(ref_doctype))


def abbreviation(doctype):
    """The registry abbreviation (numbering.abbreviation, KOM-167); else the first letters of the name words."""
    try:
        from beeone_app.company.numbering import abbreviation as registry
    except ImportError:
        registry = None
    if registry:
        return registry(doctype)
    return "".join(word[0] for word in (doctype or "").split() if word).upper()


@on_create(DOCTYPE)
def on_create_numbering_setting(doc):
    _set(doc, "scope", "")
    _set(doc, "separator", "-")
    _set(doc, "digits", 8)
    _set(doc, "scope_chars", 0)
    _set(doc, "reset", "yearly")
    _set(doc, "prefix", "")


@on_copy(DOCTYPE)
def on_copy_numbering_setting(doc, source):
    for field in ("ref_doctype", "scope", "prefix", "setting_key"):
        _set(doc, field, "")
    for field in COPY_KEPT:
        _set(doc, field, _get(source, field))


@on_change(DOCTYPE, "ref_doctype")
def on_ref_doctype_change(doc, row=None):
    ref = _get(doc, "ref_doctype")
    _set(doc, "scope_field", "")
    _set(doc, "date_field", "")
    _set(doc, "scope", "")
    _set(doc, "scope_chars", 0)
    if not ref:
        return
    if _has_field(ref, "posting_date"):
        _set(doc, "date_field", "posting_date")
    elif any(f.fieldtype == "Date" for f in _fields(ref)):
        _set(doc, "date_field", next(f.fieldname for f in _fields(ref) if f.fieldtype == "Date"))
    if _has_field(ref, "organization"):
        _set(doc, "scope_field", "organization")
    _set(doc, "prefix", abbreviation(ref))
    _recalc_key(doc)


@on_change(DOCTYPE, "scope")
def on_scope_change(doc, row=None):
    scope = _get(doc, "scope")
    if not scope:
        _set(doc, "scope_chars", 0)
    _recalc_key(doc)
    if scope and _get(doc, "scope_field") == "organization":
        prefix = frappe.db.get_value("Organization", scope, "document_prefix")
        if prefix:
            _set(doc, "prefix", prefix)
    elif not scope and _get(doc, "ref_doctype"):
        _set(doc, "prefix", abbreviation(_get(doc, "ref_doctype")))


@on_change(DOCTYPE, "scope_field")
def on_scope_field_change(doc, row=None):
    _set(doc, "scope", "")
    _set(doc, "scope_chars", 0)
    _recalc_key(doc)


def _example(doc, row=None):
    """Only future numbers change; the example is recalculated from the current values (KOM-169)."""
    try:
        from beeone_app.company.numbering import example_number
    except ImportError:
        return
    _set(doc, "example_number", example_number(doc))


for _field in ("date_field", "prefix", "separator", "digits", "scope_chars", "reset"):
    on_change(DOCTYPE, _field)(_example)


def setting_key(doc):
    from frappe.core.doctype.numbering_setting.numbering_setting import setting_key as key

    return key(_get(doc, "ref_doctype"), _get(doc, "scope"))


def _recalc_key(doc):
    _set(doc, "setting_key", setting_key(doc))


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "ref_doctype", message="Документ «{значення}» не нумерується правилами")
def ref_doctype_choice(doc, row=None):
    names = frappe.get_all("DocType", filters={"autoname": "numbering"}, pluck="name")
    return {"name": ["in", names or [""]]}


def scope_field_choices(doc):
    return [f.fieldname for f in _fields(_get(doc, "ref_doctype")) if f.fieldtype == "Link"]


def date_field_choices(doc):
    return [f.fieldname for f in _fields(_get(doc, "ref_doctype")) if f.fieldtype in DATE_TYPES]


@choice(DOCTYPE, "scope_field", message="Поле «{значення}» не є посиланням")
def scope_field_choice(doc, row=None):
    return {"fieldname": ["in", scope_field_choices(doc) or [""]]}


@choice(DOCTYPE, "date_field", message="Поле «{значення}» не є датою")
def date_field_choice(doc, row=None):
    return {"fieldname": ["in", date_field_choices(doc) or [""]]}


@choice(DOCTYPE, "scope", message="Область «{значення}» недоступна для вибору")
def scope_choice(doc, row=None):
    target = _scope_target(doc)
    if not target:
        return {"name": ["in", [""]]}
    filters = {}
    if target == "Organization":
        marked = frappe.get_all("Organization", filters={"deletion_mark": 1}, pluck="name", ignore_permissions=True)
        if marked:
            filters["name"] = ["not in", marked]
    return filters


def _scope_target(doc):
    field = _get(doc, "scope_field")
    for f in _fields(_get(doc, "ref_doctype")):
        if f.fieldname == field and f.fieldtype == "Link":
            return f.options
    return None


@choice(DOCTYPE, "separator", message="Розділювач має бути «-», «/», «.» або порожнім")
def separator_choice(doc, row=None):
    return {}


def separator_allowed(value):
    return (value or "") in SEPARATORS


@choice(DOCTYPE, "reset", message="Невідомий період скидання")
def reset_choice(doc, row=None):
    return {}


# ---------------------------------------------------------------- visibility


def _multi_org():
    from beeone_app.company.settings import get_setting

    return bool(int(get_setting("use_multiple_organizations") or 0))


def _is_admin():
    roles = frappe.get_roles()
    return ADMIN_ROLE in roles or "System Manager" in roles


def number_assigned(ref_doctype, scope=None):
    """True when a number was assigned by the rule: the document type already has documents."""
    if not ref_doctype or not frappe.db.exists("DocType", ref_doctype):
        return False
    try:
        return bool(frappe.db.exists(ref_doctype, {}))
    except Exception:
        return False


def visible_fields(doc) -> set:
    shown = {"ref_doctype", "prefix", "digits", "reset"}
    if _multi_org():
        shown.add("scope")
    if _is_admin():
        shown |= {"scope_field", "date_field", "separator"}
    if _get(doc, "scope"):
        shown.add("scope_chars")
    return shown


def read_only_fields(doc) -> list:
    name = _get(doc, "name")
    if name and number_assigned(_get(doc, "ref_doctype"), _get(doc, "scope")):
        return ["ref_doctype", "setting_key"]
    return ["setting_key"]
