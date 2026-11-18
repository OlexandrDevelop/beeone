"""Trial Balance calculation by accounts (FIN-341): opening balance, turnovers, closing balance.

Turnovers and balances come from ``frappe.beeone.accounting_query`` over the register «Management Entry»;
it reads whole months from Management Totals and the edge days from the entries (see ``periods.split``).
Subconto levels (FIN-342) expand an account row into subconto rows; quantity/currency/off-balance
belong to FIN-343, presentation to FIN-344.
"""

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, flt, getdate

REGISTER = "Management Entry"
SHOW_TURNOVER = "Обороти"
SHOW_BALANCE = "Тільки сальдо"

AMOUNTS = (
    "opening_debit",
    "opening_credit",
    "turnover_debit",
    "turnover_credit",
    "closing_debit",
    "closing_credit",
)


def _organizations(filters):
    """The chosen organization, else every organization the user may read."""
    if filters.get("organization"):
        return [filters.organization]
    return frappe.get_list("Organization", pluck="name", limit_page_length=0)


def _chart():
    return frappe.get_all(
        "Management Account",
        filters={"deletion_mark": 0},
        fields=["name", "code", "parent_account", "is_group", "off_balance"],
        order_by="code",
        limit_page_length=0,
    )


def split_balance(net):
    """Net balance (debit minus credit) -> (debit, credit); one of the two is zero."""
    net = flt(net, 2)
    return (net, 0.0) if net > 0 else (0.0, -net)


def _leaf_row(account, opening, turnover):
    """One row of an account: opening, turnover and closing = opening + turnover (debit +, credit −)."""
    debit, credit = flt(turnover[0], 2), flt(turnover[1], 2)
    closing = flt(opening, 2) + debit - credit
    row = {"account": account.name if account else None, "indent": 0}
    row["opening_debit"], row["opening_credit"] = split_balance(opening)
    row["turnover_debit"], row["turnover_credit"] = debit, credit
    row["closing_debit"], row["closing_credit"] = split_balance(closing)
    return row


def _is_empty(row):
    return not any(row[f] for f in AMOUNTS)


def _add(target, row):
    for field in AMOUNTS:
        target[field] = flt(target.get(field, 0) + row[field], 2)


def calculate(filters):
    """Rows of the report by accounts: groups of accounts -> accounts by code, then the total row «Разом»."""
    start, end = getdate(filters.period_from), getdate(filters.period_to)
    organizations = _organizations(filters)
    if not organizations:
        return []

    chart = _chart()
    by_name = {a.name: a for a in chart}
    if filters.get("preset_accounts") and not filters.get("accounts"):
        return []
    if filters.get("accounts"):
        wanted = set(filters.accounts)
        root = filters.get("account")
    else:
        wanted = {a.name for a in chart if not a.is_group}
        root = None
    leaves = [a for a in chart if a.name in wanted and not a.is_group]
    if not filters.get("show_off_balance"):
        leaves = [a for a in leaves if not a.off_balance]
    if not leaves:
        return []

    levels = int(filters.get("subconto_levels") or 0)
    types = _subconto_types([a.name for a in leaves])
    wanted_filters = [(i, filters.get(f"subconto_{i + 1}")) for i in range(3) if filters.get(f"subconto_{i + 1}")]
    by_group = {}
    for account in leaves:
        count = len(types.get(account.name, ()))
        if any(i >= count for i, _value in wanted_filters):
            continue  # the account has no such subconto: the filter excludes it
        used = min(levels, count)
        by_group.setdefault((used, count if wanted_filters else None), []).append(account.name)
    if not by_group:
        return []
    groups = [
        aq.Group(
            names,
            level_slots=list(range(used)) + [None] * (levels - used),
            filters=[(i, [value]) for i, value in wanted_filters],
        )
        for (used, _count), names in by_group.items()
    ]
    turnovers = aq.acc_turnover(REGISTER, start, add_days(end, 1), groups, organizations, n_levels=levels)
    balances = aq.acc_balance(REGISTER, add_days(start, -1), groups, organizations, n_levels=levels)

    # data[account][path of subconto values] = [opening (debit +, credit −), turnover debit, turnover credit]
    data = {}
    for (name, values, _currency), vec in turnovers.items():
        path = values[: len(types.get(name, ()))][:levels]
        cell = data.setdefault(name, {}).setdefault(path, [0.0, 0.0, 0.0])
        cell[1] += vec[0]
        cell[2] += vec[1]
    for (name, values, _currency), bal in balances.items():
        path = values[: len(types.get(name, ()))][:levels]
        data.setdefault(name, {}).setdefault(path, [0.0, 0.0, 0.0])[0] += bal["amount"]

    leaf_rows = {}
    sub_rows = {}
    for account in leaves:
        cells = data.get(account.name, {})
        if wanted_filters and not cells:
            continue
        opening = sum(c[0] for c in cells.values())
        row = _leaf_row(account, opening, (sum(c[1] for c in cells.values()), sum(c[2] for c in cells.values())))
        if filters.get("only_with_movement") and _is_empty(row):
            continue
        leaf_rows[account.name] = row
        if levels and cells and types.get(account.name):
            sub_rows[account.name] = _subconto_rows(types[account.name], cells, levels, bool(filters.get("only_with_movement")))

    # groups: ancestors of the shown accounts; with an account filter only the group itself and below
    group_rows = {}
    for name, leaf in leaf_rows.items():
        parent = by_name[name].parent_account
        while parent and parent in by_name:
            if root and not _is_under(by_name, parent, root):
                break
            group_rows.setdefault(parent, {"account": parent, "indent": 0, "is_group": 1})
            _add(group_rows[parent], leaf)
            parent = by_name[parent].parent_account

    rows = _tree(by_name, leaf_rows, group_rows, sub_rows)

    total = {"account": None, "subconto": _("Total"), "is_total": 1}
    for account in leaves:
        if account.name in leaf_rows and not account.off_balance:
            _add(total, leaf_rows[account.name])
    for field in AMOUNTS:
        total.setdefault(field, 0.0)
    rows.append(total)
    return _apply_show(rows, filters.get("show"))


def _is_under(by_name, name, root):
    """True when `name` is `root` or one of its descendants."""
    while name and name in by_name:
        if name == root:
            return True
        name = by_name[name].parent_account
    return False


def _tree(by_name, leaf_rows, group_rows, sub_rows=None):
    """Flatten group -> account (-> subconto rows) in code order, indent by depth."""
    sub_rows = sub_rows or {}
    shown = set(leaf_rows) | set(group_rows)
    children = {}
    for name in shown:
        children.setdefault(by_name[name].parent_account if by_name[name].parent_account in shown else None, []).append(name)
    out = []

    def walk(parent, depth):
        for name in sorted(children.get(parent, []), key=lambda n: by_name[n].code or n):
            row = group_rows.get(name) or leaf_rows[name]
            row["indent"] = depth
            out.append(row)
            for sub in sub_rows.get(name, ()):
                sub["indent"] += depth + 1
                out.append(sub)
            walk(name, depth + 1)

    walk(None, 0)
    return out


def _apply_show(rows, show):
    """«Тільки сальдо» drops turnover_*; «Обороти» drops opening_* and closing_*."""
    drop = {SHOW_BALANCE: ("turnover_",), SHOW_TURNOVER: ("opening_", "closing_")}.get(show, ())
    if drop:
        for row in rows:
            for field in AMOUNTS:
                if field.startswith(drop):
                    row.pop(field, None)
    return rows


UNSPECIFIED = "<не вказано>"


def _subconto_types(accounts):
    """{account: [reference_doctype by row order]} of the Management Account Subconto tables."""
    out = {}
    if not accounts:
        return out
    rows = frappe.get_all(
        "Management Account Subconto",
        filters={"parent": ["in", accounts], "parenttype": "Management Account"},
        fields=["parent", "reference_doctype"],
        order_by="idx",
        limit_page_length=0,
    )
    for r in rows:
        out.setdefault(r.parent, []).append(r.reference_doctype)
    return out


def _titles(doctype, names):
    """{name: presentation} of the values: the title field of the DocType, else the name."""
    names = [n for n in names if n]
    if not names:
        return {}
    field = frappe.get_meta(doctype).title_field
    if not field or field == "name":
        return {n: n for n in names}
    found = frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", field], limit_page_length=0)
    out = {r.name: r.get(field) or r.name for r in found}
    return {n: out.get(n, n) for n in names}


def _subconto_rows(types, cells, levels, only_with_movement):
    """Subconto rows of one account, depth first, siblings by presentation ascending.

    Every row is the sum of its descendants; its sign is its own (opening + turnover per row).
    Empty value -> «<не вказано>». `indent` here is relative to the account row.
    """
    depth = min(levels, len(types))
    titles = {}
    for i in range(depth):
        titles[i] = _titles(types[i], {path[i] for path in cells if len(path) > i})

    out = []

    def walk(prefix):
        i = len(prefix)
        values = {path[i] for path in cells if path[: i] == prefix and len(path) > i}
        for value in sorted(values, key=lambda v: ((v == ""), (titles[i].get(v) or v).casefold())):
            path = prefix + (value,)
            members = [c for p, c in cells.items() if p[: i + 1] == path]
            opening = sum(c[0] for c in members)
            row = _leaf_row(None, opening, (sum(c[1] for c in members), sum(c[2] for c in members)))
            row["account"] = None
            row["subconto"] = titles[i].get(value) or value or UNSPECIFIED
            row["subconto_type"] = types[i]
            row["indent"] = i
            if not (only_with_movement and _is_empty(row)):
                out.append(row)
                if i + 1 < depth:
                    walk(path)

    walk(())
    return out
