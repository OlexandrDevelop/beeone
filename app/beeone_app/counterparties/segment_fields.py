# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Selection fields of the segment conditions (KNT-042).

Source of truth: docs/контрагенти/сегменти-контрагентів.md, "Табличні частини › Умови".
The fixed table maps `condition_field` to its value type and the allowed comparisons; the server
checks of the conditions are KNT-043.
"""

import json

ENUM = "enum"
GROUP = "group"
BOOL = "bool"
LINK = "link"
STRING = "string"
TEXT = "text"

_LINK_COMPARISONS = ("eq", "ne", "in", "filled", "not_filled")
_FLAG = (BOOL, None, ("eq",))

# condition_field -> (value type, link target or enum name, allowed comparisons; the first is the default)
SEGMENT_FIELDS = {
    "counterparty_kind": (ENUM, "counterparty_kind", ("eq", "ne", "in", "not_in")),
    "parent_counterparty": (GROUP, "Counterparty", ("eq", "ne", "in_group", "not_in_group")),
    "is_customer": _FLAG,
    "is_supplier": _FLAG,
    "is_other_party": _FLAG,
    "responsible": (LINK, "Employee", _LINK_COMPARISONS),
    "access_group": (LINK, "Counterparty Access Group", _LINK_COMPARISONS),
    "lead_source": (LINK, "Lead Source", _LINK_COMPARISONS),
    "city": (STRING, None, ("eq", "ne", "contains")),
    "counterparty_name": (STRING, None, ("eq", "contains")),
    "comment": (TEXT, None, ("contains", "filled", "not_filled")),
}

NO_VALUE = {"filled", "not_filled"}
LIST_COMPARISONS = {"in", "not_in"}
BOOL_VALUES = ("1", "0")


def value_type(field):
    return SEGMENT_FIELDS[field][0] if field in SEGMENT_FIELDS else None


def value_target(field):
    return SEGMENT_FIELDS[field][1] if field in SEGMENT_FIELDS else None


def allowed_comparisons(field):
    return list(SEGMENT_FIELDS[field][2]) if field in SEGMENT_FIELDS else []


def first_comparison(field):
    allowed = allowed_comparisons(field)
    return allowed[0] if allowed else "eq"


def needs_value(comparison):
    return comparison not in NO_VALUE


def is_list_comparison(comparison):
    return comparison in LIST_COMPARISONS


def serialize(value):
    """A value is stored as a JSON string: one value `"a"`, a list `["a","b"]`."""
    if value is None or value == "":
        return None
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def deserialize(text):
    if text in (None, ""):
        return None
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


# condition_field -> label of the selection field as in the docs table "Поля відбору"
FIELD_LABELS = {
    "counterparty_kind": "Вид контрагента",
    "parent_counterparty": "Група контрагентів",
    "is_customer": "Покупець",
    "is_supplier": "Постачальник",
    "is_other_party": "Інша сторона",
    "responsible": "Відповідальний",
    "access_group": "Група доступу",
    "lead_source": "Джерело залучення",
    "city": "Місто",
    "counterparty_name": "Найменування",
    "comment": "Коментар",
}


def field_label(field):
    return FIELD_LABELS.get(field, field)


# --- server checks of the conditions (KNT-043) ---

_MISSING = object()


def _parse(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return _MISSING


def _is_text(value):
    return isinstance(value, str) and value != ""


def _scalar_ok(field, value):
    """One value recognised by the type of the selection field."""
    kind, target = SEGMENT_FIELDS[field][0], SEGMENT_FIELDS[field][1]
    if kind == BOOL:
        return not isinstance(value, bool) and value in (0, 1, "0", "1")
    if not _is_text(value):
        return False
    if kind == ENUM:
        from beeone_app.counterparties.enums import ids

        return value in ids(target)
    if kind in (LINK, GROUP):
        import frappe

        values = frappe.db.get_value(target, value, ["deletion_mark", "is_group"] if kind == GROUP else ["deletion_mark"], as_dict=True)
        if not values or values.get("deletion_mark"):
            return False
        return kind != GROUP or bool(values.get("is_group"))
    return True


def value_is_valid(field, comparison, text):
    value = _parse(text)
    if value is _MISSING or value is None:
        return False
    if is_list_comparison(comparison):
        return isinstance(value, list) and bool(value) and all(_scalar_ok(field, item) for item in value)
    return not isinstance(value, list) and _scalar_ok(field, value)


def check_condition(row):
    """Return the error text of a condition row, or None; clear the value of `filled`/`not_filled`."""
    from beeone_app.counterparties.enums import ids, label

    n = row.idx
    field = row.condition_field
    if not field:
        return f"Не заповнено колонку „Поле відбору“ в рядку {n} списку „Умови“"
    if field not in SEGMENT_FIELDS:
        return f"Поле „{field}“ не можна використовувати в умовах сегмента (рядок {n})"
    comparison = row.comparison
    if comparison not in SEGMENT_FIELDS[field][2]:
        shown = label("segment_comparison", comparison) if comparison in ids("segment_comparison") else (comparison or "")
        return f"Порівняння „{shown}“ недоступне для поля „{field_label(field)}“ (рядок {n})"
    if not needs_value(comparison):
        row.value = None
        return None
    if not row.value:
        return f"Не заповнено колонку „Значення“ в рядку {n} списку „Умови“"
    if not value_is_valid(field, comparison, row.value):
        return f"Некоректне значення умови в рядку {n}"
    return None
