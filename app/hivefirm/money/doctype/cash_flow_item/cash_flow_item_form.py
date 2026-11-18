# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Field behaviour of the Cash Flow Item form (GRO-261, FND-004).

Source of truth: docs/гроші/статті-руху-грошових-коштів.md, "Поведінка полів › Шапка".
Checks on save and their texts are GRO-262; choice forms are GRO-263.
"""

import frappe

from hivefirm.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Cash Flow Item"
CODE_DIGITS = 9
DEFAULT_ACTIVITY = "operating"
COPY_KEPT = ("is_group", "parent_item", "direction", "cash_flow_activity", "comment")
GROUP_CLEARED = ("direction", "cash_flow_activity")
PREDEFINED_READ_ONLY = ("direction", "parent_item")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def next_code():
    """Next code: the largest numeric code + 1, padded with zeros to 9 digits."""
    codes = frappe.get_all(DOCTYPE, pluck="code")
    numbers = [int(c) for c in codes if c and str(c).isdigit()]
    return str(max(numbers, default=0) + 1).zfill(CODE_DIGITS)


def _parent_direction(parent):
    if not parent:
        return None
    return frappe.db.get_value(DOCTYPE, parent, "direction") or None


def _children(name):
    return frappe.get_all(DOCTYPE, filters={"parent_item": name}, pluck="name")


def _descendants(name):
    """All descendants by parent_item, independent of lft/rgt."""
    result, queue = [], _children(name)
    while queue:
        child = queue.pop()
        if child in result:
            continue
        result.append(child)
        queue.extend(_children(child))
    return result


@on_create(DOCTYPE)
def on_create_item(doc):
    """parent_item is the current list group passed as the create parameter; 'Create group' sets is_group = 1."""
    doc.code = next_code()
    if doc.is_group is None:
        doc.is_group = 0
    doc.predefined_id = None
    doc.deletion_mark = 0
    if _get(doc, "is_group"):
        for field in GROUP_CLEARED:
            doc.set(field, None)
        return
    doc.direction = _parent_direction(_get(doc, "parent_item")) or None
    doc.cash_flow_activity = DEFAULT_ACTIVITY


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
    """A group has neither direction nor activity."""
    if _get(doc, "is_group"):
        for field in GROUP_CLEARED:
            doc.set(field, None)


@on_change(DOCTYPE, "parent_item")
def on_change_parent_item(doc, row=None):
    """Own direction is kept; an empty one is inherited from the parent group when the parent has it."""
    if not _get(doc, "direction"):
        direction = _parent_direction(_get(doc, "parent_item"))
        if direction:
            doc.direction = direction


@on_change(DOCTYPE, "deletion_mark")
def on_change_deletion_mark(doc, row=None):
    """Marking a group with children asks to mark the descendants too; without confirmation only the group is marked."""
    if not _get(doc, "deletion_mark") or not _get(doc, "is_group"):
        return
    name = _get(doc, "name")
    if not name or not frappe.db.exists(DOCTYPE, name):
        return
    descendants = _descendants(name)
    if not descendants:
        return
    confirm("Позначити також підлеглі?")
    for child in descendants:
        frappe.db.set_value(DOCTYPE, child, "deletion_mark", 1)


def _is_saved(doc):
    name = _get(doc, "name")
    return bool(name) and bool(frappe.db.exists(DOCTYPE, name))


def field_state(doc, field):
    """Availability of a header field for the form: {"read_only": bool, "hidden": bool}."""
    read_only = False
    if field in ("code", "predefined_id"):
        read_only = True
    elif field == "is_group":
        read_only = _is_saved(doc)
    elif field in GROUP_CLEARED:
        read_only = bool(_get(doc, "is_group")) or (
            field in PREDEFINED_READ_ONLY and bool(_get(doc, "predefined_id"))
        )
    elif field in PREDEFINED_READ_ONLY:
        read_only = bool(_get(doc, "predefined_id"))
    return {"read_only": read_only, "hidden": field == "predefined_id"}
