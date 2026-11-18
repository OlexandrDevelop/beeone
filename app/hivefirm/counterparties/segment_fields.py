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
