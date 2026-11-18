"""Trial Balance calculation by accounts (FIN-341): opening balance, turnovers, closing balance.

Turnovers and balances come from ``frappe.beeone.accounting_query`` over the register «Management Entry»;
it reads whole months from Management Totals and the edge days from the entries (see ``periods.split``).
Subconto levels belong to FIN-342, quantity/currency/off-balance to FIN-343, presentation to FIN-344.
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
    row = {"account": account.name, "indent": 0}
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

    groups = [aq.Group([a.name for a in leaves])]
    turnovers = aq.acc_turnover(REGISTER, start, add_days(end, 1), groups, organizations)
    balances = aq.acc_balance(REGISTER, add_days(start, -1), groups, organizations)
    turnover_of = {key[0]: vec for key, vec in turnovers.items()}
    opening_of = {key[0]: bal["amount"] for key, bal in balances.items()}

    leaf_rows = {}
    for account in leaves:
        row = _leaf_row(account, opening_of.get(account.name, 0), turnover_of.get(account.name, (0, 0)))
        if filters.get("only_with_movement") and _is_empty(row):
            continue
        leaf_rows[account.name] = row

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

    rows = _tree(by_name, leaf_rows, group_rows)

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


def _tree(by_name, leaf_rows, group_rows):
    """Flatten group -> account in code order, indent by depth."""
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
