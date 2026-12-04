# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Counterparty Segment form (KNT-041, FND-004).

Source of truth: docs/контрагенти/сегменти-контрагентів.md, "Поведінка полів › Шапка".
Conditions columns are at the end of this file (KNT-042), members KNT-044, save checks KNT-045. The marked segment leaves the
choice lists through the FND-005 filter; its automatic refresh is stopped in KNT-047.
"""

import frappe
from frappe.utils import now_datetime

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.counterparties import segment_fields
from beeone_app.counterparties.enums import ENUMS

DOCTYPE = "Counterparty Segment"
COPY_SUFFIX = " (копія)"
DYNAMIC = "dynamic"
STATIC = "static"
ALL = "all"
TO_STATIC_TEXT = "Умови сегмента буде очищено, склад залишиться як є. Продовжити?"
TO_DYNAMIC_TEXT = "Склад сегмента буде очищено й сформовано за умовами. Продовжити?"


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _current_user():
    return frappe.session.user


@on_create(DOCTYPE)
def on_create_segment(doc):
    doc.segment_name = None
    doc.description = None
    doc.segment_kind = DYNAMIC
    doc.combine_mode = ALL
    doc.author = _current_user()
    doc.last_refresh = None
    doc.members_count = 0
    doc.deletion_mark = 0


@on_copy(DOCTYPE)
def on_copy_segment(doc, source):
    """Conditions are copied with the document; the members, counters and mark are not."""
    doc.segment_name = (_get(source, "segment_name", "")) + COPY_SUFFIX
    doc.description = _get(source, "description") or None
    doc.segment_kind = _get(source, "segment_kind", DYNAMIC)
    doc.combine_mode = _get(source, "combine_mode", ALL)
    doc.author = _current_user()
    doc.set("members", [])
    doc.last_refresh = None
    doc.members_count = 0
    doc.deletion_mark = 0


@on_change(DOCTYPE, "segment_name")
def on_change_segment_name(doc, row=None):
    name = doc.get("segment_name")
    if isinstance(name, str) and name != name.strip():
        doc.segment_name = name.strip()


@on_change(DOCTYPE, "segment_kind")
def on_change_segment_kind(doc, row=None):
    """Switching the kind clears the part that no longer applies, after confirmation."""
    if _get(doc, "segment_kind") == STATIC:
        confirm(TO_STATIC_TEXT, key="dynamic_to_static")
        doc.set("conditions", [])
    elif _get(doc, "segment_kind") == DYNAMIC:
        confirm(TO_DYNAMIC_TEXT, key="static_to_dynamic")
        doc.set("members", [])
        doc.members_count = 0
        doc.last_refresh = None
        doc.combine_mode = ALL


@totals(DOCTYPE)
def calc_segment_totals(doc):
    """The count of a static segment follows its members at every write; the last refresh is the write time."""
    if _get(doc, "segment_kind") != STATIC:
        return
    count = len(_get(doc, "members", []) or [])
    if count != _get(doc, "members_count", 0) or not _get(doc, "last_refresh"):
        doc.last_refresh = now_datetime()
    doc.members_count = count


def read_only_fields(doc):
    """The author and the counters are system fields; members only of a static segment are editable."""
    fields = ["author", "last_refresh", "members_count"]
    if _get(doc, "segment_kind", DYNAMIC) != STATIC:
        fields.append("members")
    return fields


def visible_fields(doc) -> set:
    """The combine mode needs a dynamic segment with several conditions; the refresh time is not for a static one."""
    kind = _get(doc, "segment_kind", DYNAMIC)
    visible = {"segment_name", "description", "segment_kind", "author", "members_count", "deletion_mark", "members"}
    if kind == DYNAMIC:
        visible |= {"conditions", "last_refresh"}
        if len(_get(doc, "conditions", []) or []) > 1:
            visible.add("combine_mode")
    return visible


# ---------------------------------------------------------------- conditions (KNT-042)

TABLE = "conditions"
DEFAULT_COMPARISON = "eq"


def _set(row, field, value):
    if isinstance(row, dict):
        row[field] = value
    else:
        row.set(field, value)


def renumber(doc, table=TABLE):
    """`idx` is the row number in order, renumbered after deleting or moving rows."""
    for number, row in enumerate(_get(doc, table, []) or [], start=1):
        _set(row, "idx", number)


@on_create(DOCTYPE)
def number_conditions_on_create(doc):
    renumber(doc)


@on_copy(DOCTYPE)
def number_conditions_on_copy(doc, source):
    """Rows are copied with the document, column values from the original; only `idx` is renumbered."""
    renumber(doc)


@totals(DOCTYPE)
def renumber_conditions(doc):
    renumber(doc)


@on_change(DOCTYPE, "conditions.condition_field")
def on_change_condition_field(doc, row=None):
    """The comparison becomes the first one allowed for the field, the value is cleared.

    The composition is not recalculated: only the "Оновити склад" command does it.
    """
    if row is None:
        return
    _set(row, "comparison", segment_fields.first_comparison(_get(row, "condition_field")))
    _set(row, "value", None)


@on_change(DOCTYPE, "conditions.comparison")
def on_change_comparison(doc, row=None):
    if row is None:
        return
    if not segment_fields.needs_value(_get(row, "comparison")):
        _set(row, "value", None)
        return
    # a single value cannot stay as a list and vice versa
    current = segment_fields.deserialize(_get(row, "value"))
    if segment_fields.is_list_comparison(_get(row, "comparison")):
        if current is not None and not isinstance(current, list):
            _set(row, "value", segment_fields.serialize([current]))
    elif isinstance(current, list):
        _set(row, "value", segment_fields.serialize(current[0]) if current else None)


def value_input_kind(row) -> str:
    """The input of the value: a list for `in`/`not_in`, else a single value."""
    return "list" if segment_fields.is_list_comparison(_get(row, "comparison")) else "single"


def value_input_type(row) -> str:
    """The element of the value input by the selection field: list, flag, string, link."""
    return segment_fields.value_type(_get(row, "condition_field")) or segment_fields.STRING


def _enum_values(name):
    return [code for code, _label in ENUMS[name]]


def value_options(row) -> list:
    """Fixed values of an enum or a flag field; empty for the other types."""
    field = _get(row, "condition_field")
    kind = segment_fields.value_type(field)
    if kind == segment_fields.ENUM:
        return _enum_values(segment_fields.value_target(field))
    if kind == segment_fields.BOOL:
        return list(segment_fields.BOOL_VALUES)
    return []


def comparison_choices(row) -> list:
    return segment_fields.allowed_comparisons(_get(row, "condition_field"))


def value_filters(row) -> dict:
    """Filters of the referenced catalog: not marked for deletion; groups only for the counterparty group."""
    field = _get(row, "condition_field")
    kind = segment_fields.value_type(field)
    if kind in (segment_fields.LINK, segment_fields.GROUP):
        filters = {"deletion_mark": 0}
        if kind == segment_fields.GROUP:
            filters["is_group"] = 1
        return filters
    if kind in (segment_fields.ENUM, segment_fields.BOOL):
        return {"name": ["in", value_options(row) or [""]]}
    return {}


def value_target(row):
    return segment_fields.value_target(_get(row, "condition_field"))


@choice(DOCTYPE, "conditions.condition_field", message="Поле «{значення}» не можна використовувати в умовах сегмента")
def condition_field_choice(doc, row=None):
    return {"name": ["in", list(segment_fields.SEGMENT_FIELDS)]}


@choice(DOCTYPE, "conditions.comparison", message="Порівняння «{значення}» недоступне для поля відбору")
def comparison_choice(doc, row=None):
    return {"name": ["in", comparison_choices(row) or [""]]}


@choice(DOCTYPE, "conditions.value", message="Значення «{значення}» недоступне для поля відбору")
def value_choice(doc, row=None):
    return value_filters(row) if row is not None else {}


def condition_read_only_fields(row) -> list:
    """`idx` always; the value when the comparison needs none (filled / not filled)."""
    fields = ["idx"]
    if not segment_fields.needs_value(_get(row, "comparison")):
        fields.append("value")
    return fields


def condition_visible_columns(doc, row=None) -> set:
    """The columns are for a dynamic segment; the comparison needs the selection field."""
    if _get(doc, "segment_kind", DYNAMIC) != DYNAMIC:
        return set()
    columns = {"idx", "condition_field"}
    if row is None or _get(row, "condition_field"):
        columns.add("comparison")
    if row is None or (_get(row, "condition_field") and segment_fields.needs_value(_get(row, "comparison"))):
        columns.add("value")
    return columns


# ---------------------------------------------------------------- members (KNT-044)

MEMBERS = "members"


@on_create(DOCTYPE)
def number_members_on_create(doc):
    renumber(doc, MEMBERS)


@on_copy(DOCTYPE)
def number_members_on_copy(doc, source):
    """The members are not copied (see `on_copy_segment`): a static copy is empty."""
    renumber(doc, MEMBERS)


@totals(DOCTYPE)
def renumber_members(doc):
    """`idx` follows the order of rows; `added_on` of a new row is the moment of the write, old rows keep theirs."""
    renumber(doc, MEMBERS)
    for row in _get(doc, MEMBERS, []) or []:
        if not _get(row, "added_on"):
            _set(row, "added_on", now_datetime())


@on_change(DOCTYPE, "members.counterparty")
def on_change_member_counterparty(doc, row=None):
    """A new or replaced counterparty is added now; the counter follows the rows."""
    if row is None:
        return
    _set(row, "added_on", now_datetime() if _get(row, "counterparty") else None)
    renumber(doc, MEMBERS)
    doc.members_count = len(_get(doc, MEMBERS, []) or [])


def member_read_only_fields(row=None) -> list:
    """`idx` and `added_on` are system columns."""
    return ["idx", "added_on"]


def member_visible_columns(doc, row=None) -> set:
    return {"idx", "counterparty", "added_on"}


@choice(DOCTYPE, "members.counterparty", message="Контрагента «{значення}» не можна додати до складу сегмента")
def member_counterparty_choice(doc, row=None):
    """Elements only, not marked, visible to the user, not yet in the segment."""
    filters = {"is_group": 0, "deletion_mark": 0}
    own = _get(row, "counterparty") if row is not None else None
    present = {
        _get(r, "counterparty")
        for r in _get(doc, MEMBERS, []) or []
        if _get(r, "counterparty") and _get(r, "counterparty") != own
    }
    visible = _visible_counterparty_names()
    if visible is not None:
        filters["name"] = ["in", [n for n in visible if n not in present] or [""]]
    elif present:
        filters["name"] = ["not in", sorted(present)]
    return filters


def _visible_counterparty_names(user=None):
    """Names of the counterparties visible to the user; None when the user is not restricted."""
    from beeone_app.counterparties.access import visible_counterparties_condition

    condition = visible_counterparties_condition(user)
    if condition is None:
        return None
    return [row[0] for row in frappe.db.sql(f"SELECT name FROM `tabCounterparty` WHERE {condition}")]  # noqa: S608


def add_members(doc, counterparties) -> int:
    """Append the counterparties that are not in the segment yet; returns the number added."""
    present = {_get(r, "counterparty") for r in _get(doc, MEMBERS, []) or []}
    added = 0
    for name in counterparties:
        if name in present:
            continue
        doc.append(MEMBERS, {"counterparty": name, "added_on": now_datetime()})
        present.add(name)
        added += 1
    renumber(doc, MEMBERS)
    doc.members_count = len(_get(doc, MEMBERS, []) or [])
    return added


@frappe.whitelist()
def segment_pick(segment, filters=None):
    """Add to a static segment all counterparties of the selection that are missing and visible to the user.

    Returns the number added.
    """
    filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})
    doc = frappe.get_doc(DOCTYPE, segment)
    if _get(doc, "segment_kind") != STATIC:
        frappe.throw("Підбір доступний лише для статичного сегмента")
    doc.check_permission("write")
    selection = dict(filters)
    selection.update({"is_group": 0, "deletion_mark": 0})
    names = frappe.get_list("Counterparty", filters=selection, pluck="name", order_by="name asc")
    visible = _visible_counterparty_names()
    if visible is not None:
        allowed = set(visible)
        names = [n for n in names if n in allowed]
    added = add_members(doc, names)
    if added:
        doc.save()
    return added
