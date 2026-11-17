# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Form behavior of the Counterparty flags (KNT-011, FND-004) and of groups (KNT-009).

Source of truth: docs/контрагенти/контрагенти.md, "Поведінка полів › Шапка".
"""

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import on_copy, on_create

FLAGS = ("is_customer", "is_supplier", "is_other_party")
_NO_DEFAULT_LISTS = ("segment", "group")

GROUP_FIELDS = ("code", "counterparty_name", "parent_counterparty", "comment", "deletion_mark")
_GROUP_CLEARED = {
    "full_name": "",
    "counterparty_kind": None,
    "edrpou": "",
    "itn": "",
    "is_customer": 0,
    "is_supplier": 0,
    "is_other_party": 0,
    "is_consignor": 0,
    "is_commission_agent": 0,
    "branch_code": "",
    "access_group": None,
}


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _set(doc, field, value):
    if isinstance(doc, dict):
        doc[field] = value
    else:
        doc.set(field, value)


def _list_context(doc):
    flags = _get(doc, "flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    context = (flags or {}).get("create_context") or {}
    return context.get("list")


@on_create("Counterparty")
def on_create_counterparty(doc):
    """Flags by the list the element is created from; no dependency between flags."""
    list_name = _list_context(doc)
    values = {"is_customer": 0, "is_supplier": 0, "is_other_party": 0}
    if list_name == "suppliers":
        values["is_supplier"] = 1
    elif list_name not in _NO_DEFAULT_LISTS:
        values["is_customer"] = 1
    for field, value in values.items():
        _set(doc, field, value)
    _set(doc, "is_consignor", 0)
    _set(doc, "is_commission_agent", 0)
    _set(doc, "branch_code", "")
    # A group is created only by the "Create group" command, which passes is_group=1.
    _set(doc, "is_group", 1 if int(_get(doc, "is_group", 0) or 0) else 0)
    context = (_get(doc, "flags") if isinstance(doc, dict) else getattr(doc, "flags", None)) or {}
    _set(doc, "parent_counterparty", (context.get("create_context") or {}).get("parent") or None)


@on_copy("Counterparty")
def on_copy_counterparty(doc, source):
    """Flags are copied from the source; the branch code is not."""
    for field in FLAGS + ("is_consignor", "is_commission_agent"):
        _set(doc, field, int(_get(source, field, 0) or 0))
    _set(doc, "branch_code", "")
    _set(doc, "is_group", int(_get(source, "is_group", 0) or 0))
    _set(doc, "parent_counterparty", _get(source, "parent_counterparty") or None)


def _subgroups(name) -> set:
    """Names of all groups below the given one, at any depth."""
    found, level = set(), [name]
    while level:
        level = [
            child
            for child in frappe.get_all("Counterparty", filters={"parent_counterparty": ["in", level]}, pluck="name")
            if child not in found
        ]
        found.update(level)
    return found


@choice("Counterparty", "parent_counterparty", message="„{значення}“ не є групою контрагентів")
def parent_counterparty_choice(doc, row=None):
    """Only live groups; a group being edited excludes itself and its subgroups."""
    filters = {"is_group": 1, "deletion_mark": 0}
    name = _get(doc, "name")
    if name and frappe.db.exists("Counterparty", name):
        filters["name"] = ["not in", [name, *_subgroups(name)]]
    return filters


def clear_group_fields(doc, method=None):
    """Server side of the group form: everything but the group fields is emptied on write."""
    if not int(_get(doc, "is_group", 0) or 0):
        return
    for field, value in _GROUP_CLEARED.items():
        _set(doc, field, value)


def visible_fields(doc) -> set:
    """Flag fields shown on the form; groups show none of them.

    For a group only the group fields are shown (GROUP_FIELDS); an element
    shows its flag fields here and the rest of its fields always.
    """
    if int(_get(doc, "is_group", 0) or 0):
        return set(GROUP_FIELDS)
    from hivefirm.company.settings import is_enabled

    visible = set(FLAGS)
    if is_enabled("use_commission_in"):
        visible.add("is_consignor")
    if is_enabled("use_commission_out"):
        visible.add("is_commission_agent")
    if is_enabled("use_vat_accounting") and (_get(doc, "itn") or "").strip():
        visible.add("branch_code")
    return visible


def invoice_number_suffix(counterparty_name) -> str:
    """"/" + branch_code of the counterparty, or "" when the code is empty."""
    code = frappe.db.get_value("Counterparty", counterparty_name, "branch_code") or ""
    code = code.strip()
    return f"/{code}" if code else ""
