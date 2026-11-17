# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Form behavior of the Counterparty flags (KNT-011, FND-004).

Source of truth: docs/контрагенти/контрагенти.md, "Поведінка полів › Шапка".
"""

import frappe

from hivefirm.core.forms import on_copy, on_create

FLAGS = ("is_customer", "is_supplier", "is_other_party")
_NO_DEFAULT_LISTS = ("segment", "group")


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


@on_copy("Counterparty")
def on_copy_counterparty(doc, source):
    """Flags are copied from the source; the branch code is not."""
    for field in FLAGS + ("is_consignor", "is_commission_agent"):
        _set(doc, field, int(_get(source, field, 0) or 0))
    _set(doc, "branch_code", "")


def visible_fields(doc) -> set:
    """Flag fields shown on the form; groups show none of them."""
    if int(_get(doc, "is_group", 0) or 0):
        return set()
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
