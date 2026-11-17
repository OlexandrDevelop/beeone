# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Field behaviour of the Income Expense Item form (FIN-531, FND-004).

Source of truth: docs/фінанси/статті-доходів-і-витрат.md, "Поведінка полів › Шапка"
(code, title, is_group, parent_item). Checks on save and their texts are FIN-533…FIN-535;
type, class, distribution, account and element behaviour is FIN-532.
"""

import frappe

from hivefirm.core.forms import on_change, on_copy, on_create

DOCTYPE = "Income Expense Item"
DEFAULT_KIND = "expense"
CODE_DIGITS = 9
COPY_KEPT = ("is_group", "parent_item", "item_kind", "expense_class")
GROUP_CLEARED = ("expense_class", "distribution_method", "management_account", "expense_element")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def next_code():
    """Next code: the largest numeric code + 1, padded with zeros to 9 digits."""
    codes = frappe.get_all(DOCTYPE, pluck="code")
    numbers = [int(c) for c in codes if c and str(c).isdigit()]
    return str(max(numbers, default=0) + 1).zfill(CODE_DIGITS)


def _group_kind(group):
    if not group:
        return None
    return frappe.db.get_value(DOCTYPE, group, "item_kind") or None


@on_create(DOCTYPE)
def on_create_item(doc):
    """parent_item is the current list group passed as the create parameter; 'Create group' sets is_group = 1."""
    doc.code = next_code()
    doc.title = None
    if doc.is_group is None:
        doc.is_group = 0
    doc.item_kind = _group_kind(_get(doc, "parent_item")) or DEFAULT_KIND
    doc.deletion_mark = 0


@on_copy(DOCTYPE)
def on_copy_item(doc, source):
    for field in COPY_KEPT:
        doc.set(field, _get(source, field))
    doc.code = next_code()
    doc.title = f"{_get(source, 'title', '')} (копія)"
    doc.predefined_id = None
    doc.deletion_mark = 0


@on_change(DOCTYPE, "is_group")
def on_change_is_group(doc, row=None):
    """A group keeps item_kind (hidden in the form; it gives the inheritance), other item fields are cleared."""
    if _get(doc, "is_group"):
        for field in GROUP_CLEARED:
            doc.set(field, None)


@on_change(DOCTYPE, "parent_item")
def on_change_parent_item(doc, row=None):
    if not _get(doc, "item_kind"):
        kind = _group_kind(_get(doc, "parent_item"))
        if kind:
            doc.item_kind = kind


def _is_saved(doc):
    name = _get(doc, "name")
    return bool(name) and bool(frappe.db.exists(DOCTYPE, name))


def field_state(doc, field):
    """Availability of a header field for the form: {"read_only": bool, "hidden": bool}."""
    read_only = hidden = False
    predefined = bool(_get(doc, "predefined_id"))
    if field in ("code", "predefined_id"):
        read_only = True
    elif field == "is_group":
        read_only = _is_saved(doc)
    elif field == "parent_item":
        read_only = predefined
    elif field == "item_kind":
        hidden = bool(_get(doc, "is_group"))
    return {"read_only": read_only, "hidden": hidden}
