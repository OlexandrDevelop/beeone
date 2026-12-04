# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Field behaviour of the Customer Order State form (PRD-151, FND-004).

Source of truth: docs/продажі/стани-замовлень-покупців.md, "Поведінка полів › Шапка".
Checks on save and their texts are PRD-152.
"""

import frappe

from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Customer Order State"
DEFAULT_GROUP = "open"
GROUP_COLORS = {
    "open": "#9e9e9e",
    "in_progress": "#2196f3",
    "completed": "#4caf50",
    "canceled": "#f44336",
}
COPY_KEPT = ("state_group", "color", "for_work_orders", "comment")
ORDER_STEP = 10
CODE_DIGITS = 9


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _flags(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return flags if flags is not None else {}


def _next_sort_order():
    values = [int(v) for v in frappe.get_all(DOCTYPE, pluck="sort_order") if v]
    return max(values, default=0) + ORDER_STEP


def next_code():
    """Next code: the largest numeric code + 1, padded with zeros to 9 digits."""
    codes = frappe.get_all(DOCTYPE, pluck="code")
    numbers = [int(c) for c in codes if c and str(c).isdigit()]
    return str(max(numbers, default=0) + 1).zfill(CODE_DIGITS)


def assign_code(doc, method=None):
    """before_insert: the code is given at the first save (a loaded predefined element keeps its own)."""
    if not _get(doc, "code"):
        doc.code = next_code()


@on_create(DOCTYPE)
def on_create_order_state(doc):
    doc.state_group = DEFAULT_GROUP
    doc.color = GROUP_COLORS[DEFAULT_GROUP]
    doc.sort_order = _next_sort_order()
    doc.for_work_orders = 0
    doc.code = None
    _flags(doc)["previous_group"] = DEFAULT_GROUP


@on_change(DOCTYPE, "state_group")
def on_change_state_group(doc, row=None):
    """The colour follows the group only while it is empty or still the default of the previous group."""
    flags = _flags(doc)
    group = _get(doc, "state_group")
    previous = flags.get("previous_group")
    flags["previous_group"] = group
    color = (_get(doc, "color") or "").lower()
    # without the remembered previous group any group default counts as "not changed by the user"
    defaults = {GROUP_COLORS[previous]} if previous in GROUP_COLORS else set(GROUP_COLORS.values())
    if group in GROUP_COLORS and (not color or color in defaults):
        doc.color = GROUP_COLORS[group]


@on_copy(DOCTYPE)
def on_copy_order_state(doc, source):
    for field in COPY_KEPT:
        doc.set(field, _get(source, field))
    doc.code = None
    doc.title = f"{_get(source, 'title', '')} (копія)"
    doc.sort_order = _next_sort_order()
    doc.deletion_mark = 0
    doc.predefined_id = None
    _flags(doc)["previous_group"] = _get(doc, "state_group")


def _is_saved(doc):
    name = _get(doc, "name")
    return bool(name) and bool(frappe.db.exists(DOCTYPE, name))


def field_state(doc, field):
    """Availability of a header field for the form: {"read_only": bool, "hidden": bool}."""
    read_only = hidden = False
    predefined = bool(_get(doc, "predefined_id"))
    if field == "code":
        read_only = True
    elif field == "state_group":
        read_only = predefined or _is_saved(doc)
    elif field == "for_work_orders":
        from beeone_app.company.settings import is_enabled

        hidden = not is_enabled("use_work_orders")
    elif field == "deletion_mark":
        read_only = predefined
    return {"read_only": read_only, "hidden": hidden}


GROUP_LABELS = {
    "open": "Відкрите",
    "in_progress": "В роботі",
    "completed": "Завершене",
    "canceled": "Скасоване",
}


def color_for(doc):
    """Colour of a state in lists and pickers: its own, else the default of its group."""
    return _get(doc, "color") or GROUP_COLORS.get(_get(doc, "state_group"), GROUP_COLORS[DEFAULT_GROUP])
