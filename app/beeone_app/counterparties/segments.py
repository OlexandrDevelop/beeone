# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Composition of a dynamic counterparty segment (KNT-046).

Source of truth: docs/контрагенти/сегменти-контрагентів.md, "Алгоритми › А1".
The composition is built on behalf of the system (no RLS); the user sees only the allowed members.
"""

import frappe
from frappe.utils import now_datetime

from beeone_app.counterparties import segment_fields
from beeone_app.counterparties.contact_info_search import ADDRESS_KINDS, owners_by_city

DOCTYPE = "Counterparty Segment"
DYNAMIC = "dynamic"
ANY = "any"
COLUMNS = (
    "name",
    "counterparty_name",
    "counterparty_kind",
    "parent_counterparty",
    "is_customer",
    "is_supplier",
    "is_other_party",
    "responsible",
    "access_group",
    "lead_source",
    "comment",
)


def _text(value):
    return str(value).strip().casefold() if value not in (None, "") else ""


def _filled(value):
    return value not in (None, "") and str(value).strip() != ""


def _as_list(value):
    return value if isinstance(value, list) else [value]


def _group_closure(group, children):
    """The group and all its subgroups at any depth."""
    result, stack = set(), [group]
    while stack:
        current = stack.pop()
        if current in result:
            continue
        result.add(current)
        stack.extend(children.get(current, ()))
    return result


def _elements():
    """All elements (not groups) not marked for deletion, and the group tree of all catalog rows."""
    fields = ", ".join(f"`{c}`" for c in COLUMNS)
    rows = frappe.db.sql(
        f"SELECT {fields}, is_group, deletion_mark FROM `tabCounterparty`",  # noqa: S608
        as_dict=True,
    )
    children = {}
    for row in rows:
        if row.parent_counterparty:
            children.setdefault(row.parent_counterparty, []).append(row.name)
    elements = [r for r in rows if not r.is_group and not r.deletion_mark]
    return elements, children


def _city_names(comparison, value, all_names):
    """Owners with a legal or actual address by the city; `ne` takes also the owners without address."""
    value = value if isinstance(value, str) else ""
    if comparison == "ne":
        hit = set(owners_by_city("counterparty", value, ADDRESS_KINDS, "eq"))
        return {n for n in all_names if n not in hit}
    return set(owners_by_city("counterparty", value, ADDRESS_KINDS, comparison))


def _predicate(row, children, all_names):
    """Return a function `element -> bool` (or a set of names for `city`) of one condition row."""
    field, comparison = row.condition_field, row.comparison
    value = segment_fields.deserialize(row.value)
    if field == "city":
        names = _city_names(comparison, value, all_names)
        return lambda el: el.name in names
    kind = segment_fields.value_type(field)

    if comparison == "filled":
        return lambda el: _filled(el[field])
    if comparison == "not_filled":
        return lambda el: not _filled(el[field])
    if comparison == "contains":
        needle = _text(value)
        return lambda el: needle in _text(el[field])
    if comparison in ("in_group", "not_in_group"):
        groups = _group_closure(value, children)
        inside = comparison == "in_group"
        return lambda el: (el[field] in groups) == inside

    def same(actual, expected):
        if kind == segment_fields.BOOL:
            return int(actual or 0) == int(expected)
        if field == "counterparty_name":
            return _text(actual) == _text(expected)
        return actual == expected

    if comparison == "eq":
        return lambda el: same(el[field], value)
    if comparison == "ne":
        return lambda el: not same(el[field], value)
    items = _as_list(value)
    if comparison == "in":
        return lambda el: any(same(el[field], item) for item in items)
    if comparison == "not_in":
        return lambda el: not any(same(el[field], item) for item in items)
    frappe.throw(f"Unknown comparison: {comparison}")


def matching_counterparties(segment_doc):
    """Names of the counterparties that satisfy the conditions of the segment, by `combine_mode`."""
    conditions = list(segment_doc.get("conditions") or [])
    if not conditions:
        # a dynamic segment without conditions has an empty composition, not "everybody"
        return []
    elements, children = _elements()
    all_names = [el.name for el in elements]
    predicates = [_predicate(row, children, all_names) for row in conditions]
    combine = any if segment_doc.get("combine_mode") == ANY else all
    return sorted(el.name for el in elements if combine(p(el) for p in predicates))


def refresh_segment(segment, now=None) -> dict:
    """Recalculate the composition of a dynamic segment; a static one is not touched."""
    doc = segment if hasattr(segment, "get") and not isinstance(segment, str) else frappe.get_doc(DOCTYPE, segment)
    if doc.segment_kind != DYNAMIC:
        return {"added": 0, "removed": 0, "total": 0}
    now = now or now_datetime()
    target = set(matching_counterparties(doc))
    present = {row.counterparty for row in doc.get("members") or []}

    doc.set("members", [row for row in doc.get("members") or [] if row.counterparty in target])
    for name in sorted(target - present):
        doc.append("members", {"counterparty": name, "added_on": now})
    for number, row in enumerate(doc.members, start=1):
        row.idx = number
    doc.last_refresh = now
    doc.members_count = len(doc.members)
    doc.flags.ignore_permissions = True
    doc.save()
    return {"added": len(target - present), "removed": len(present - target), "total": len(doc.members)}


def segment_members_view(segment, user=None):
    """Members of the segment visible to the user (RLS by access groups); `members_count` stays total."""
    from beeone_app.counterparties.access import visible_counterparties_condition

    rows = frappe.get_all(
        "Counterparty Segment Member",
        filters={"parent": segment, "parenttype": DOCTYPE},
        fields=["idx", "counterparty", "added_on"],
        order_by="idx asc",
    )
    condition = visible_counterparties_condition(user)
    if condition is None:
        return rows
    visible = {r[0] for r in frappe.db.sql(f"SELECT name FROM `tabCounterparty` WHERE {condition}")}  # noqa: S608
    return [r for r in rows if r.counterparty in visible]


def prepare_for_use(segment) -> list:
    """Bring the segment up to date right before a mailing (crm/розсилка.md); returns its member names.

    A dynamic segment is refreshed first; a static one is returned as it is.
    """
    doc = segment if hasattr(segment, "get") and not isinstance(segment, str) else frappe.get_doc(DOCTYPE, segment)
    if doc.segment_kind == DYNAMIC:
        refresh_segment(doc)
    return [row.counterparty for row in doc.get("members") or []]


def refresh_all_dynamic(now=None) -> int:
    """Scheduled job (03:00 by default): refresh every dynamic segment not marked for deletion.

    A failure in one segment is written to the error log and does not stop the others.
    Returns the number of segments processed successfully.
    """
    names = frappe.get_all(DOCTYPE, filters={"segment_kind": DYNAMIC, "deletion_mark": 0}, pluck="name")
    processed = 0
    for name in names:
        try:
            refresh_segment(name, now)
            processed += 1
        except Exception:
            frappe.log_error(frappe.get_traceback(), f"Segment refresh failed: {name}")
    return processed


# --- Create a segment from the selection of the counterparty list (KNT-048) ---
# Source of truth: docs/контрагенти/сегменти-контрагентів.md, "Поведінка полів › Найменування" and "Склад сегмента".

STATIC = "static"
# selection field of the list -> default comparison of the condition
FILTER_COMPARISONS = {
    "counterparty_kind": "eq",
    "parent_counterparty": "in_group",
    "is_customer": "eq",
    "is_supplier": "eq",
    "is_other_party": "eq",
    "responsible": "eq",
    "access_group": "eq",
}


def _filter_label(field):
    meta = frappe.get_meta("Counterparty")
    if field in segment_fields.FIELD_LABELS:
        return segment_fields.field_label(field)
    label = meta.get_label(field) if meta.has_field(field) else None
    return label or field


def _filter_value(value):
    """A list filter `[operator, value]` carries the value in the second place."""
    if isinstance(value, (list, tuple)) and len(value) == 2 and isinstance(value[0], str):
        return value[1]
    return value


def segment_from_filters(filters, kind="dynamic") -> dict:
    """Draft of a segment for the form from the active selection of the counterparty list; nothing is saved.

    Dynamic: the selection becomes the conditions. Static: the current matching counterparties visible to
    the user become the composition (no conditions). A selection outside the field table is reported.
    """
    if isinstance(filters, str):
        filters = frappe.parse_json(filters) if filters.strip() else {}
    filters = filters or {}
    kind = STATIC if kind == STATIC else DYNAMIC

    conditions, messages = [], []
    for field, raw in filters.items():
        value = _filter_value(raw)
        if field not in FILTER_COMPARISONS or not _filled(value):
            messages.append(f"Відбір „{_filter_label(field)}“ не можна перенести в умови сегмента")
            continue
        if segment_fields.value_type(field) == segment_fields.BOOL:
            value = int(value)
        conditions.append(
            {
                "condition_field": field,
                "comparison": FILTER_COMPARISONS[field],
                "value": segment_fields.serialize(value),
            }
        )

    draft = {
        "doctype": DOCTYPE,
        "segment_kind": kind,
        "combine_mode": "all",
        "author": frappe.session.user,
        "conditions": [],
        "members": [],
    }
    if kind == DYNAMIC:
        for number, row in enumerate(conditions, start=1):
            row["idx"] = number
        draft["conditions"] = conditions
    else:
        from beeone_app.counterparties.access import visible_counterparties_condition

        if conditions:
            names = matching_counterparties(
                frappe._dict(combine_mode="all", conditions=[frappe._dict(c) for c in conditions])
            )
        else:
            names = sorted(el.name for el in _elements()[0])
        condition = visible_counterparties_condition()
        if condition is not None and names:
            visible = {r[0] for r in frappe.db.sql(f"SELECT name FROM `tabCounterparty` WHERE {condition}")}  # noqa: S608
            names = [n for n in names if n in visible]
        now = now_datetime()
        draft["members"] = [{"counterparty": n, "added_on": now, "idx": i} for i, n in enumerate(names, 1)]
    return {"doc": draft, "messages": messages}
