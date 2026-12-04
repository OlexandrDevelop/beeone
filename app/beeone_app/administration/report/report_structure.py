# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The tab «Структура» of the report settings for the HiveFirm script reports (beeone `report_variants`, T-2533).

A report declares its structure with `get_report_structure(filters)` (see `build`): the dimensions the rows can be
grouped by, the default levels (the grouping the report has without the user's settings) and the resources (pairs
of numeric columns that can stand «one under another»). In `execute()` the report takes the user's settings
(`settings`), the levels the user chose (`chosen_levels`, None when none: the report keeps its own grouping) and,
for the stacked layout, merges the parts of the resources into one column (`stack`).

A list report that has no grouping of its own declares a detail dimension (the key of its rows: a document, an
event, an asset): it is the default level, so the report stays a list. The levels before it are groups with the
sums of their rows (`group_rows`); without it among the levels only the groups are shown.
"""

import frappe
from frappe.beeone import report_variants

NOT_SPECIFIED = "Not specified"
GROUP_COLUMN = {"fieldname": "group", "label": "Group", "fieldtype": "Data", "width": 260}


def dimension(key, label):
    return {"key": key, "label": frappe._(label)}


def resource(key, label, *parts):
    """A resource of the stacked layout: `parts` are (column fieldname, label) pairs, the upper part first."""
    return {"key": key, "label": frappe._(label), "parts": [{"key": k, "label": frappe._(l)} for k, l in parts]}


def build(dimensions=(), default=(), resources=(), max_levels=None):
    """The structure a report declares (frappe.beeone.report_variants.clean_structure). `dimensions` are
    (key, label) pairs or dicts; with no dimensions the tab has no levels (`max_levels` 0)."""
    dims = [d if isinstance(d, dict) else dimension(*d) for d in dimensions]
    return {
        "dimensions": dims,
        "default": list(default),
        "max_levels": len(dims) if max_levels is None else max_levels,
        "resources": [r if isinstance(r, dict) else resource(*r) for r in resources],
    }


def settings(report):
    """The tab «Структура» of the user's default variant; a platform without it builds the report as before."""
    current = getattr(report_variants, "current_settings", None)
    return current(report) if current else {"groupings": [], "resource_layout": "stacked", "hidden_resources": []}


def chosen_levels(structure, user_settings):
    """The levels the user chose (in the user's order, the known dimensions, at most `max_levels`); None when the
    user chose none or the report has no dimensions: then the report keeps its own grouping."""
    if not user_settings.get("groupings") or not structure.get("dimensions"):
        return None
    return report_variants.resolve_groupings(structure, user_settings)


def stack(columns, data, structure, user_settings, drill_key="drill_targets"):
    """The resources as the user chose (turned off ones dropped, the others «one under another» by default); the drill
    targets of a part go to the resource."""
    if not structure.get("resources"):
        return columns, data
    from beeone_app.ledger.report.structure import apply_layout

    # T-2566: Dr and Cr are never one under another
    columns, data = apply_layout(columns, data, structure, user_settings)
    for row in data:
        targets = row.get(drill_key) if isinstance(row, dict) else None
        if not targets:
            continue
        for res in structure["resources"]:
            for part in res["parts"]:
                if part["key"] in targets:
                    targets.setdefault(res["key"], targets[part["key"]])
    return columns, data


def link_title(doctype, name):
    """The title of a linked record (the name when the doctype shows no title)."""
    if not name:
        return ""
    from frappe.desk.search import get_link_title

    return get_link_title(doctype, name) or name


def labeller(doctypes=None, labels=None):
    """label(key, value) of a group: a fixed text of `labels[key]` {value: text}, the title of `doctypes[key]`
    or the value; an empty value is «Не вказано»."""
    doctypes, labels = doctypes or {}, labels or {}
    cache = {}

    def label(key, value):
        if value in (None, ""):
            return frappe._(NOT_SPECIFIED)
        if key in labels:
            return frappe._(labels[key].get(value, value))
        if key in doctypes:
            if (key, value) not in cache:
                cache[(key, value)] = link_title(doctypes[key], value)
            return cache[(key, value)]
        return str(value)

    return label


def _sort_key(value, text):
    return (value in (None, ""), str(text).lower())


def group_rows(rows, levels, sums=(), detail=None, label=None, label_field="group", precision=None, value=None):
    """Plain rows → group rows with the sums of `sums` by `levels` (outer first), the rows under the deepest group.

    `detail` is the dimension that stands for the rows themselves: the levels after it are dropped, and when it is
    not among the levels only the groups are given (totals). A group row is {label_field, indent, is_group, bold,
    the sums}; a row keeps its fields and gets `indent` (and its label in `label_field` when it has none).
    `value(row, key)` gives a dimension value (default the field), `precision` {field: digits} rounds the sums."""
    label = label or labeller()
    value = value or (lambda row, key: row.get(key))
    precision = precision or {}
    levels = list(levels)
    show_rows = detail is None or detail in levels
    if detail in levels:
        levels = levels[: levels.index(detail)]
    out = []

    def total(members):
        return {f: frappe.utils.flt(sum(frappe.utils.flt(m.get(f)) for m in members), precision.get(f, 2)) for f in sums}

    def walk(members, depth, dims):
        if depth == len(levels):
            if show_rows:
                for row in members:
                    row = dict(row)
                    row["indent"] = depth + (row.get("indent") or 0)
                    # the dimension values of the row (beeone report_variants.row_dimension: the fields of the
                    # dimensions as columns)
                    row["bo_dims"] = {**dims, **({detail: value(row, detail)} if detail else {})}
                    if detail and not row.get(label_field):
                        row[label_field] = label(detail, value(row, detail))
                    out.append(row)
            return
        key = levels[depth]
        groups = {}
        for row in members:
            groups.setdefault(value(row, key), []).append(row)
        for group_value in sorted(groups, key=lambda v: _sort_key(v, label(key, v))):
            group = groups[group_value]
            group_dims = {**dims, key: group_value}
            out.append({label_field: label(key, group_value), "indent": depth, "is_group": 1, "bold": 1,
                        "bo_dims": group_dims, **total(group)})
            walk(group, depth + 1, group_dims)

    walk([r for r in rows if not (isinstance(r, dict) and r.get("is_group"))], 0, {})
    return out


def with_group_column(columns, label="Group"):
    """The columns with the group column in front (a list report grouped by the user's levels)."""
    if any(c.get("fieldname") == GROUP_COLUMN["fieldname"] for c in columns):
        return columns
    return [{**GROUP_COLUMN, "label": frappe._(label)}, *columns]


def apply_list(report, structure, columns, rows, sums=(), detail=None, **options):
    """A list report with the tab «Структура»: the user's levels group the rows (a group column in front), the
    stacked layout merges the resources. Without the user's levels (or with the detail level only) the rows stay."""
    user_settings = settings(report)
    levels = chosen_levels(structure, user_settings)
    if levels and levels != [detail]:
        rows = group_rows(rows, levels, sums, detail=detail, **options)
        columns = with_group_column(columns)
    return stack(columns, rows, structure, user_settings)
