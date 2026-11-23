# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The tab «Структура» of the ledger, VAT and tax reporting reports (T-2538).

The platform part is beeone `report_variants` (docs/05-платформа.md, «Звіти: вкладка «Структура»»); the pattern is
«Залишки та доступність» (stock_balance_report). A report declares its dimensions and resources with `declare` in
`get_report_structure(filters)`, reads the settings of the user with `settings_of`, takes the levels the user chose with
`chosen_levels` (None: the report keeps its own grouping, so without settings it looks as before), groups its rows with
`regroup` when it has no grouping of its own, and puts the resources «one under another» with `stack`.
"""

import frappe
from frappe.utils import flt

from frappe.beeone import report_variants

NO_SETTINGS = {"groupings": [], "resource_layout": "stacked", "hidden_resources": []}
# A regulated form keeps its blank: the only level is the line of the form, as it is.
FORM_LINE = "line"
FORM_LINE_LABEL = "Form Line"
# fields of a row that a group row never copies from its rows
LAYOUT_FIELDS = ("indent", "bold", "is_total", "is_group", "group_dimension", "bo_dims")


def declare(dimensions, default=None, resources=(), max_levels=None):
    """The structure of a report for `report_variants`: dimensions [(key, label)], the default levels (all the
    dimensions when omitted), resources [(key, label, [(part key, part label)])] and the most levels."""
    dims = [{"key": key, "label": frappe._(label)} for key, label in dimensions]
    return {
        "dimensions": dims,
        "default": list(default) if default is not None else [d["key"] for d in dims],
        "max_levels": max_levels or len(dims) or 1,
        "resources": [
            {
                "key": key,
                "label": frappe._(label),
                "parts": [{"key": part, "label": frappe._(part_label)} for part, part_label in parts],
            }
            for key, label, parts in resources
        ],
    }


def form_structure(resources=()):
    """A regulated form (declaration, book, F1/F2): one level, the line of the form; only the resources change."""
    return declare([(FORM_LINE, FORM_LINE_LABEL)], [FORM_LINE], resources, 1)


def settings_of(report):
    """The settings of the user's default variant; a platform without the tab «Структура» builds the report as before."""
    current = getattr(report_variants, "current_settings", None)
    return current(report) if current else dict(NO_SETTINGS)


def chosen_levels(structure, settings):
    """The levels the user chose, outer first; None when none are chosen (the report keeps its grouping)."""
    if not settings.get("groupings"):
        return None
    return report_variants.resolve_groupings(structure, settings)


def stack(columns, data, structure, settings):
    """The resources as the user chose (turned off ones dropped, the others «one under another» by default); a drill
    target of a part (`drill_targets`) is also given under the key of its resource."""
    columns, data = report_variants.apply_structure(columns, data, structure, settings)
    for row in data:
        targets = row.get("drill_targets") if isinstance(row, dict) else None
        if not targets:
            continue
        for res in structure["resources"]:
            for part in res["parts"]:
                if part["key"] in targets:
                    targets.setdefault(res["key"], targets[part["key"]])
                    break
    return columns, data


def _sort_key(value):
    return (value in (None, ""), value if isinstance(value, (int, float)) else str(value or "").casefold())


def _total(rows, measures):
    """A row with the totals of the rows and the fields that have one value in all of them."""
    out = {}
    first = rows[0]
    for key in first:
        if key in measures or key in LAYOUT_FIELDS:
            continue
        value = first[key]
        if all(r.get(key) == value for r in rows[1:]):
            out[key] = value
    for field, agg in measures.items():
        if not any(r.get(field) not in (None, "") for r in rows):
            continue
        if agg == "sum":
            out[field] = flt(sum(flt(r.get(field)) for r in rows), 6)
            continue
        # a balance: the first / last row of every entity (the other dimensions), summed
        how, entity = agg
        by_entity = {}
        for r in rows:
            key = entity(r)
            if how == "last" or key not in by_entity:
                by_entity[key] = r
        out[field] = flt(sum(flt(r.get(field)) for r in by_entity.values()), 6)
    return out


def regroup(rows, levels, dimensions, measures, label_field=None, detail=False, indent=0):
    """The rows grouped by the levels the user chose, outer first, with the totals of the groups.

    `dimensions` {key: (value(row), label(row)[, sort(row)])}: the grouping value, the text of the group row (written to
    `label_field`) and the order of the groups (by the value when omitted). `measures` {field: "sum" | ("first", entity)
    | ("last", entity)}: a balance is taken from the first / last row of every `entity(row)` and summed. With `detail`
    the rows stay below the last level; otherwise the last level is one row with the totals of its rows. A group row
    keeps the other fields that have one value in all its rows (the drill-down of the group) and its dimension in
    `group_dimension`.
    """
    out = []

    def walk(part, depth, dims):
        spec = dimensions[levels[depth]]
        value, label = spec[0], spec[1]
        order = spec[2] if len(spec) > 2 else value
        buckets, sort = {}, {}
        for row in part:
            key = value(row)
            buckets.setdefault(key, []).append(row)
            sort.setdefault(key, order(row))
        last = depth == len(levels) - 1
        for key in sorted(buckets, key=lambda k: _sort_key(sort[k])):
            group = buckets[key]
            row = _total(group, measures)
            if label_field:
                row[label_field] = label(group[0])
            row["indent"] = indent + depth
            row["group_dimension"] = levels[depth]
            # the dimension values of the row (beeone report_variants.row_dimension: the fields of the dimensions
            # as columns)
            row_dims = {**dims, levels[depth]: key}
            row["bo_dims"] = row_dims
            if not last or detail:
                row["bold"] = 1
                row["is_group"] = 1
            out.append(row)
            if not last:
                walk(group, depth + 1, row_dims)
            elif detail:
                for item in group:
                    out.append({**item, "indent": indent + depth + 1, "bo_dims": row_dims})

    if levels and rows:
        walk(list(rows), 0, {})
    return out


def subconto_dimensions():
    """[(kind, label)] of the subconto kinds in use: the levels a ledger report may group by (the tab «Структура» does
    not know the account of the report, so every kind is offered and the report keeps those of its account)."""
    rows = frappe.get_all(
        "Subconto Kind", filters={"deletion_mark": 0}, fields=["name", "kind_name"], order_by="kind_name asc"
    )
    return [(row.name, row.kind_name or row.name) for row in rows]


def side_resources(measures):
    """Resources Dr over Cr: measures [(column prefix, label)] → `<prefix>_dr` / `<prefix>_cr`."""
    return [(prefix, label, ((f"{prefix}_dr", "Dr"), (f"{prefix}_cr", "Cr"))) for prefix, label in measures]


def stacked(report, columns, data, declared):
    """`stack` with the settings of the user's default variant of the report."""
    return stack(columns, data, declared, settings_of(report))
