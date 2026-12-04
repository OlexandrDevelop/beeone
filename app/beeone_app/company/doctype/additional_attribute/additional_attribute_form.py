# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Additional Attribute set form (KOM-145, FND-004).

Source of truth: docs/компанія/додаткові-реквізити.md, "Поведінка полів › Шапка".
Code assignment is in AdditionalAttribute.assign_code (first save); the checks on save are
KOM-146, the predefined sets KOM-147, the table KOM-148, the object cards (active sets) KOM-149.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Additional Attribute"
DEFAULT_SCOPE = "item"
COPY_KEPT = ("scope", "comment")
TABLE = "attributes"
SCOPE_MESSAGE = "Реквізити набору буде очищено, бо область інша. Продовжити?"


def _get(doc, field, default=None):
    if isinstance(doc, dict):
        return doc.get(field, default)
    return getattr(doc, field, default)


def _set(doc, field, value):
    if hasattr(doc, "set"):
        doc.set(field, value)
    else:
        doc[field] = value


def _context(doc):
    flags = _get(doc, "flags")
    return (flags or {}).get("create_context") or {}


@on_create(DOCTYPE)
def on_create_attribute_set(doc):
    context = _context(doc)
    filters = context.get("filters") or {}
    doc.scope = filters.get("scope") or context.get("scope") or DEFAULT_SCOPE
    doc.disabled = 0


@on_copy(DOCTYPE)
def on_copy_attribute_set(doc, source):
    for field in COPY_KEPT:
        _set(doc, field, source.get(field))
    doc.title = (source.get("title") or "") + " (копія)"
    doc.disabled = 0
    doc.predefined = 0
    doc.code = None  # a new number is assigned on the first save
    # the table rows are copied with the document


@on_change(DOCTYPE, "scope")
def on_change_scope(doc, row=None):
    """A different scope clears the attribute table after the user confirms."""
    if not list(_get(doc, TABLE) or []):
        return
    confirm(SCOPE_MESSAGE)
    _set(doc, TABLE, [])


# on_change("disabled"): the written values stay; a disabled set is hidden in the cards by
# active_sets (KOM-149).


@choice(DOCTYPE, "scope", message='Область „{значення}“ недоступна: вимкнено відповідну опцію')
def choice_scope(doc, row=None):
    """Same restriction as for kinds (KOM-141): scopes tied to an option need it on."""
    from beeone_app.company.attributes import available_scopes

    return {"name": ["in", available_scopes()]}


def set_in_use(name):
    """True if an object of the set's scope holds a value of a kind from the set."""
    from beeone_app.company.attributes import SCOPE_DOCTYPES, _used_objects

    if not name or not frappe.db.exists(DOCTYPE, name):
        return False
    scope = frappe.db.get_value(DOCTYPE, name, "scope")
    kinds = frappe.get_all(
        "Additional Attribute Item",
        filters={"parent": name, "parenttype": DOCTYPE, "parentfield": TABLE},
        pluck="attribute_kind",
    )
    for kind in {k for k in kinds if k}:
        for doctype, _name in _used_objects(kind):
            if SCOPE_DOCTYPES.get(doctype, "document") == scope:
                return True
    return False


def read_only_fields(doc):
    """The code is assigned automatically; the scope is locked while the set acts in objects."""
    fields = ["code"]
    name = _get(doc, "name")
    if name and set_in_use(name):
        fields.append("scope")
    return fields


KIND_MESSAGE = "Вид „{значення}“ недоступний для вибору"
KIND_DOCTYPE = "Additional Attribute Kind"


@choice(DOCTYPE, "attributes.attribute_kind", message=KIND_MESSAGE)
def choice_attribute_kind(doc, row=None):
    """Kinds of the set's scope, not disabled, not yet in the table of this set."""
    filters = {"scope": _get(doc, "scope") or DEFAULT_SCOPE, "disabled": 0}
    taken = [
        _get(r, "attribute_kind")
        for r in _get(doc, TABLE) or []
        if _get(r, "attribute_kind") and r is not row
    ]
    if taken:
        filters["name"] = ["not in", taken]
    return filters


@on_change(DOCTYPE, "attributes.attribute_kind")
def on_change_attribute_kind(doc, row=None):
    """The row flags come from the kind; the user may change `required_in_set` by hand."""
    if row is None:
        return
    kind = _get(row, "attribute_kind")
    required = frappe.db.get_value(KIND_DOCTYPE, kind, "required") if kind else 0
    _set(row, "required_in_set", 1 if required else 0)
    _set(row, "read_only", 0)
    _set(row, "section", None)


def row_readonly_columns(row):
    """`idx` is the row order; it is not editable."""
    return ["idx"]
