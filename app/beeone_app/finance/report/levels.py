# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The levels of the tab «Структура» in the money, finance, settlements, budgeting and payroll reports (T-2540).

The structure a report declares, the settings of the user and the resources «one under another» are the shared helper
beeone_app/ledger/report/structure.py (T-2538) over beeone `report_variants`; the pattern is «Залишки та доступність»
(stock_balance_report). A report that has its own grouping maps the chosen levels onto it. A report with flat rows
groups them here with `regroup`: the groups of the chosen levels with their totals and a column «Group» in front.
Without a choice of the user, or with the default levels of the report, the rows stay as they are.
"""

import frappe
from frappe.utils import flt

from beeone_app.ledger.report import structure

GROUP_FIELD = "group_label"
NOT_SET = "Not Specified"
# fields of a row that a group row never copies from its rows
LAYOUT_FIELDS = (
    "indent", "bold", "is_total", "is_group", "group_dimension", "tones", "red", "drill", "drill_targets", "row_key",
)


def group_column(width=260):
    return {"fieldname": GROUP_FIELD, "label": frappe._("Group"), "fieldtype": "Data", "width": width}


def chosen(declared, settings):
    """The levels the user chose, outer first; None when none are chosen or they are the default of the report (then
    the report builds its rows as before)."""
    levels = structure.chosen_levels(declared, settings)
    return levels if levels and list(levels) != list(declared["default"]) else None


def by_field(name, title=None):
    """A dimension that is a field of the rows: the value and the text of its group row (`title(value)`)."""

    def label(row):
        value = row.get(name)
        if value in (None, ""):
            return frappe._(NOT_SET)
        return str((title(value) if title else value) or value)

    return (lambda row: row.get(name), label)


def link(name, doctype):
    """A dimension that is a link field of the rows: the group row shows the title of the record (its title field)."""
    titles = {}
    field = frappe.get_meta(doctype).title_field

    def title(value):
        if value not in titles:
            titles[value] = (frappe.db.get_value(doctype, value, field) if field else None) or value
        return titles[value]

    return by_field(name, title)


def _sort_key(value):
    if isinstance(value, tuple):  # an order of its own (the moment of a registrar)
        return (False, value)
    return (value in (None, ""), value if isinstance(value, (int, float)) else str(value or "").casefold())


def _total(rows, measures, finish):
    out = {}
    first = rows[0]
    for key, value in first.items():
        if key in measures or key in LAYOUT_FIELDS or key == GROUP_FIELD:
            continue
        if all(r.get(key) == value for r in rows[1:]):
            out[key] = value
    for field, how in measures.items():
        values = [flt(r.get(field)) for r in rows if r.get(field) not in (None, "")]
        if values:
            out[field] = flt(max(values) if how == "max" else sum(values), 6)
    if finish:
        finish(out)
    return out


def group_rows(rows, levels, dimensions, measures, detail=None, finish=None):
    """The rows grouped by `levels`, outer first, with the totals of every group.

    `dimensions` {key: (value(row), label(row)[, order(row)])}; `measures` {field: "sum" | "max"}; `finish(row)` fills
    the derived figures of a group row (a percentage). `detail` is the key of the dimension the rows themselves are
    (a document): chosen, it is the last level and the rows stay under the groups in their order; not chosen, the last
    level is one row with the totals of its rows. A group row keeps the fields that have one value in all its rows
    (the drill-down of the group) and its dimension in `group_dimension`. None when there is nothing to group.
    """
    keep = bool(detail) and detail in levels
    levels = [level for level in levels if level != detail]
    if not levels or not rows:
        return None
    out = []

    def walk(part, depth):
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
            row = _total(group, measures, finish)
            row[GROUP_FIELD] = label(group[0])
            row["indent"] = depth
            row["group_dimension"] = levels[depth]
            if not last or keep:
                row["bold"] = 1
                row["is_group"] = 1
            out.append(row)
            if not last:
                walk(group, depth + 1)
            elif keep:
                out.extend({**item, "indent": depth + 1} for item in group)

    walk(list(rows), 0)
    return out


def regroup(columns, rows, declared, settings, dimensions, measures, detail=None, finish=None):
    """(columns, rows) by the levels the user chose (see `group_rows`), with the column «Group» in front; as they
    are without a choice. The resources are not stacked here (`structure.stack`)."""
    levels = chosen(declared, settings)
    grouped = group_rows(rows, levels, dimensions, measures, detail, finish) if levels else None
    if grouped is None:
        return columns, rows
    return [group_column(), *columns], grouped


def registrar(rows):
    """The dimension «Документ-реєстратор» (administration/report/registrar_level): the rows carry `registrar` (the key
    "<type>\x1f<name>", empty for the balance before the period) and `_reg_date` / `_reg_time`; the groups go in the order
    of the documents and show them as in 1C."""
    from beeone_app.administration.report import registrar_level

    titles = registrar_level.titles({r.get(registrar_level.KEY) or "" for r in rows})

    def value(row):
        return row.get(registrar_level.KEY) or ""

    return (value, lambda row: titles.get(value(row), value(row)), lambda row: registrar_level.moment([row]))


def finish_registrars(rows, balances, finish=None):
    """The group rows of the registrars: the document to open (`bo_document`) and the running balances over the
    documents of one parent group (see registrar_level.run_balances)."""
    from beeone_app.administration.report import registrar_level

    siblings: dict = {}
    parents: list = []
    for row in rows:
        indent = row.get("indent") or 0
        del parents[indent:]
        if row.get("group_dimension") == registrar_level.KEY:
            row["bo_document"] = registrar_level.document(row.get(registrar_level.KEY), row.get(GROUP_FIELD))
            siblings.setdefault((indent, tuple(parents)), []).append(row)
        parents.append(id(row))
    for group in siblings.values():
        registrar_level.run_balances(group, balances, finish)
    return rows
