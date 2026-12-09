# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The tab «Структура» of the ledger, VAT and tax reporting reports (T-2538).

The platform part is beeone `report_variants` (docs/05-платформа.md, «Звіти: вкладка «Структура»»); the pattern is
«Залишки та доступність» (stock_balance_report). A report declares its dimensions and resources with `declare` in
`get_report_structure(filters)`, reads the settings of the user with `settings_of`, takes the levels the user chose with
`chosen_levels` (None: the report keeps its own grouping, so without settings it looks as before), groups its rows with
`regroup` when it has no grouping of its own, and puts the resources «one under another» with `stack`.
"""

import frappe
from frappe.utils import cint, flt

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


# The parameter «Сума» of the accounting reports (user 2026-12-09): the amount is an indicator as «Кількість» and
# «Валюта» are — on by default, off it is not built (its columns, its lines «one under another», its bands; a band of a
# balance or a turnover stays over the quantity alone). A report drops the columns of the amount in its own columns, so
# the screen, the tab «Структура» (the resources of the amount have no columns, as when turned off in «Ресурси») and the
# files follow. Without any indicator the report would be empty: the user is told to turn one on (`check_indicators`).
AMOUNT_FILTER = "with_amount"
NO_INDICATOR = "Увімкніть хоча б один показник звіту: «Сума», «Кількість» або «Валюта»"


def with_amount(filters):
    """The amount is shown: «Сума» on, or not given (the saved variants and the drill-downs made before it)."""
    value = (filters or {}).get(AMOUNT_FILTER)
    return value in (None, "") or bool(cint(value))


def check_indicators(filters, *others):
    """«Сума» off needs another indicator on (`others`: the quantity, the currency) — a report without one is empty."""
    if not with_amount(filters) and not any(others):
        frappe.throw(frappe._(NO_INDICATOR), title=frappe._("With Amount"))


def chosen_levels(structure, settings):
    """The levels the user chose, outer first; None when none are chosen (the report keeps its grouping)."""
    if not settings.get("groupings"):
        return None
    return report_variants.resolve_groupings(structure, settings)


SIDES = (("dr", "Dr"), ("cr", "Cr"))
SIDE_SUFFIXES = {"_dr": "dr", "_debit": "dr", "_cr": "cr", "_credit": "cr"}
MEASURE_TOKENS = {"qty": "qty", "quantity": "qty", "cur": "cur", "currency": "cur"}
MEASURE_ORDER = ("amount", "qty", "cur")
MEASURE_LABELS = {"amount": "Amount", "qty": "Quantity", "cur": "Currency Amount"}


def _side_part(key):
    """(base, measure, side) of a part key «<…>_dr / _cr / _debit / _credit» or a bare «debit» / «credit» (the
    turnover of a card); None for any other part."""
    if key in ("debit", "credit"):
        return "", "amount", SIDE_SUFFIXES["_" + key]
    for suffix, side in SIDE_SUFFIXES.items():
        if key.endswith(suffix):
            tokens = key[: -len(suffix)].split("_")
            measure = next((MEASURE_TOKENS[t] for t in tokens if t in MEASURE_TOKENS), "amount")
            base = "_".join(t for t in tokens if t not in MEASURE_TOKENS and t != "amount")
            return base, measure, side
    return None


def side_layout(structure, present=None):
    """The resources for «one under another» of an accounting report (user 2026-11-27, T-2566): Dr and Cr are never
    one under another — a resource of Dr / Cr parts becomes a column per side, and only the measures (amount,
    quantity, currency amount) of one balance or turnover stand one under another in it. Other resources stay.

    The header as in 1C (two tiers, `bands`): the label of a side column is its band — the balance or the turnover
    («Сальдо на початок періоду») over the columns «Дебет» | «Кредит», whose lines are «Дебет» (the amount) and the
    measures under it («Кількість», «Валютна сума»). A card has no balance in its resources (the parts «debit» /
    «credit»): there the band is the side («Дебет»), the lines are the measures («Сума», «Кількість»). `present`: the
    fields of the columns shown (the lines are named by the parts that are there)."""
    from beeone_app.ledger.report import bands

    resources = (structure or {}).get("resources") or []
    out, sides, labels, order = [], {}, {}, []
    for res in resources:
        parsed = [(_side_part(p["key"]), p) for p in res.get("parts") or []]
        if not parsed or any(info is None for info, _p in parsed):
            out.append(res)
            continue
        for (base, measure, side), part in parsed:
            if base not in labels:
                order.append(base)
                out.append(base)  # the place of the base among the other resources
            if measure == "amount" or base not in labels:
                labels[base] = res["label"]
            sides.setdefault((base, side), []).append((MEASURE_ORDER.index(measure), part["key"], measure))
    result = []
    for item in out:
        if not isinstance(item, str):
            result.append(item)
            continue
        for side, _side_label in SIDES:
            parts = sorted(p for p in sides.get((item, side)) or [] if present is None or p[1] in present)
            if not parts:
                continue
            if item:
                band = bands.stage_band(item) or labels[item]
                names = [bands.side_label(side, measure) for _i, _key, measure in parts]
                if parts[0][2] == "amount":
                    names[1:] = [frappe._(MEASURE_LABELS[measure]) for _i, _key, measure in parts[1:]]
            else:
                band = bands.side_label(side)
                names = [frappe._(MEASURE_LABELS[measure]) for _i, _key, measure in parts]
            result.append({
                "key": f"{item}__{side}",
                "label": band,
                "parts": [{"key": key, "label": name} for (_i, key, _m), name in zip(parts, names, strict=True)],
            })
    return {**structure, "resources": result}


def apply_layout(columns, data, structure, settings):
    """`report_variants.apply_structure` with Dr and Cr never one under another (`side_layout`)."""
    s = report_variants.clean_settings(settings)
    drop = report_variants.hidden_parts(structure, s)
    if drop:
        columns = [c for c in columns if not (isinstance(c, dict) and c.get("fieldname") in drop)]
    if s["resource_layout"] == "stacked" and (structure or {}).get("resources"):
        present = {c.get("fieldname") for c in columns if isinstance(c, dict)}
        columns, data = report_variants.stack_columns(columns, data, side_layout(structure, present))
    return columns, data


def stack(columns, data, structure, settings, bold=True):
    """The resources as the user chose (turned off ones dropped, the others «one under another» by default — never Dr
    under Cr); a drill target of a part (`drill_targets`) is also given under the key of its resource.

    `bold=False`: the rows lose their bold (the reports of beeone_app/ledger/report, user 2026-11-27, T-2579/T-2611 — the
    hierarchy is shown by the indent and the tone of the group, so screen, print and export get the same rows). The
    other reports keep their bold totals."""
    columns, data = apply_layout(columns, data, structure, settings)
    if not bold:
        data = [
            {key: value for key, value in row.items() if key != "bold"} if isinstance(row, dict) else row
            for row in data
        ]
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


# ---------------------------------------------------------------- the level «Документ-реєстратор»
# (user 2026-11-23, as in 1C: to study the movements of an account by the documents that made them;
# administration/report/registrar_level). The ledger reports keep their balances in cells of the lowest level, so the
# registrar is always the innermost level (`registrar_last`): the balance before the period stays in the cell of the
# registrar "" («Залишок на початок»), the documents carry their turnovers, and `finish_registrars` runs the balances
# over the documents of one group.

REGISTRAR = "registrar"


def registrar_dimension():
    """(key, label) of the level for `declare`."""
    from beeone_app.administration.report import registrar_level

    return (registrar_level.KEY, registrar_level.LABEL)


def registrar_last(levels):
    """The levels with «Документ-реєстратор» moved to the end (the documents are the innermost groups)."""
    if not levels or REGISTRAR not in levels:
        return levels
    return [level for level in levels if level != REGISTRAR] + [REGISTRAR]


def registrar_turnover(groups, begin, end, organizations=(), currency=None, by_currency=False, n_levels=0, corr=False):
    """Turnovers of the days [begin, end) of the ledger by their registrar, read from the entries (the totals keep no
    registrar): ({(account, (level values), currency, registrar key[, corr account]): [Dr, Cr, qty Dr, qty Cr, cur
    Dr, cur Cr]}, {registrar key: (date, time) of its first movement}). The same SQL as `accounting_query.acc_turnover`
    with the registrar (and the correspondent account when `corr`) added to the grouping."""
    from frappe.beeone import accounting_query as aq

    from beeone_app.administration.report import registrar_level
    from beeone_app.ledger.queries import REGISTER

    src = aq.Source(REGISTER)
    m = src.m
    out, moments = {}, {}
    for group in groups:
        for side, other in (("debit", "credit"), ("credit", "debit")):
            where = aq.Where()
            if begin is not None:
                where.add(f"{src.date_field} >= %s", begin)
            where.add(f"{src.date_field} < %s", end)
            cols = src.entry_cols(side)
            aq._common_where(group, where, cols, organizations, currency)
            select, group_by = aq._select_dims(group, cols, by_currency)
            select.append(f"CONCAT(`registrar_type`, '{registrar_level.SEP}', `registrar`) AS reg")
            select.append(f"MIN({src.date_field}) AS reg_date, MIN(`posting_time`) AS reg_time")
            group_by += ["`registrar_type`", "`registrar`"]
            if corr:
                select.append(f"{m['account'][other]} AS corr")
                group_by.append(m["account"][other])
            amount, quantity, cur = m["amount"], m["quantity"][side], m["currency_amount"][side]
            sums = f"SUM({amount}) AS amount, SUM({quantity}) AS qty, SUM({cur}) AS cur"
            sql = (
                f"SELECT {', '.join(select)}, {sums} FROM `{src.entries}` WHERE {where.sql()} "
                f"GROUP BY {', '.join(group_by)}"
            )
            index = 0 if side == "debit" else 1
            for row in frappe.db.sql(sql, where.params, as_dict=True):
                key = (row["account"], tuple(row[f"l{i}"] or "" for i in range(n_levels)), row["currency"] or "", row["reg"] or "")
                if corr:
                    key += (row["corr"] or "",)
                vec = out.setdefault(key, [0.0] * 6)
                vec[index] += flt(row["amount"])
                vec[2 + index] += flt(row["qty"])
                vec[4 + index] += flt(row["cur"])
                moment = (str(row["reg_date"] or ""), str(row["reg_time"] or ""))
                if row["reg"] and (row["reg"] not in moments or moment < moments[row["reg"]]):
                    moments[row["reg"]] = moment
    return out, moments


def registrar_titles(keys):
    """{registrar key: «Видаткова накладна … від …»}; the key "" is «Залишок на початок»."""
    from beeone_app.administration.report import registrar_level

    return registrar_level.titles(set(keys) | {""})


def registrar_order(moments):
    """The sort key of a registrar key: the balance before the period first, then the documents by their moment."""
    return lambda key: (1, *moments[key]) if key and key in moments else (0, "", "")


def finish_registrars(rows, suffixes=(("", 2),), label_field=None):
    """The rows of the documents (`group_dimension` = registrar, the key in `registrar`): the document to open
    (`bo_document`) and the balances running over the documents of one group — the opening of a document is the
    closing of the one before, the first starts from the balance before the period. `suffixes` [(column infix, precision)]
    of the balance columns `opening<infix>_dr` … `closing<infix>_cr`. A row «Залишок на початок» that stays all zero is
    dropped. Returns the rows."""
    from beeone_app.administration.report import registrar_level

    siblings, parents = {}, []
    for row in rows:
        indent = row.get("indent") or 0
        del parents[indent:]
        if row.get("group_dimension") == REGISTRAR:
            title = row.get(label_field) if label_field else None
            row["bo_document"] = registrar_level.document(row.get(REGISTRAR), title)
            siblings.setdefault((indent, tuple(parents)), []).append(row)
        parents.append(id(row))
    for group in siblings.values():
        for infix, precision in suffixes:
            o_dr, o_cr = f"opening{infix}_dr", f"opening{infix}_cr"
            t_dr, t_cr = f"turnover{infix}_dr", f"turnover{infix}_cr"
            c_dr, c_cr = f"closing{infix}_dr", f"closing{infix}_cr"
            if all(r.get(o_dr) is None and r.get(o_cr) is None for r in group):
                continue  # no balance (a «turnover only» subconto, or the measure is not shown)
            running = sum(flt(r.get(o_dr)) - flt(r.get(o_cr)) for r in group)
            for r in group:
                r[o_dr], r[o_cr] = _signed_split(running, precision)
                running += flt(r.get(t_dr)) - flt(r.get(t_cr))
                r[c_dr], r[c_cr] = _signed_split(running, precision)
    drop = {
        id(r)
        for group in siblings.values()
        for r in group
        if not r.get(REGISTRAR)
        and not any(flt(v) for k, v in r.items() if k.startswith(("opening", "turnover", "closing")) and isinstance(v, (int, float)))
    }
    return [r for r in rows if id(r) not in drop] if drop else rows


def _signed_split(net, precision):
    net = flt(net, precision)
    return (net, 0.0) if net > 0 else (0.0, -net)
