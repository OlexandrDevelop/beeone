# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-013, BUH-144: «Ledger Account Trial Balance» (ОСВ по рахунку).

BUH-013 gives the parameters, defaults and access; BUH-144 groups the account
by the ``levels`` and calculates the opening balance, turnover and closing
balance (quantity, currency amount and correspondence are BUH-145, BUH-146).
"""

import json

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, flt, get_first_day, get_last_day, getdate, today

from hivefirm.ledger.policy import organizations_with_ledger
from hivefirm.ledger.queries import MAX_LEVELS, REGISTER

ROLES = ("Бухгалтер", "Керівник", "Адміністратор")
LEVEL_SUBACCOUNTS = "Субрахунки"
LEVEL_CURRENCY = "Валюта"

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ACCOUNT = "Не вказано рахунок"
NO_ACCESS = "Немає доступу до звіту «Оборотно-сальдова відомість по рахунку»"


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _main_organization():
    from hivefirm.company.settings import get_setting

    return _user_default("organization") or get_setting("default_organization")


def _allowed_organizations():
    """Organizations the session user may use (User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


def organization_choices(on_date=None):
    """Organizations with accounting on the date that the user may see."""
    names = organizations_with_ledger(on_date or today())
    allowed = _allowed_organizations()
    return [name for name in names if allowed is None or name in allowed]


@frappe.whitelist()
def get_organization_choices(txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in organization_choices() if txt.lower() in name.lower()]


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    day = getdate(on_date or today())
    organization = _main_organization()
    return {
        "date_from": get_first_day(day),
        "date_to": get_last_day(day),
        "organizations": [organization] if organization else [],
        "account": None,
        "levels": [],
        "subconto_filters": None,
        "currency": None,
        "with_quantity": 0,
        "by_corr": 0,
    }


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def validate_filters(filters):
    if not filters.get("account"):
        frappe.throw(_(NO_ACCOUNT))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))


def execute(filters=None):
    check_access()
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    validate_filters(filters)
    return get_columns(), get_data(filters)


def get_columns():
    columns = [{"fieldname": "group_value", "label": _("Subconto / Subaccount"), "fieldtype": "Data", "width": 320}]
    for key, label in (("opening", "Opening Balance"), ("turnover", "Turnover"), ("closing", "Closing Balance")):
        for side, side_label in (("dr", "Dr"), ("cr", "Cr")):
            columns.append(
                {
                    "fieldname": f"{key}_{side}",
                    "label": _("{0} {1}").format(_(label), _(side_label)),
                    "fieldtype": "Currency",
                    "precision": 2,
                    "width": 140,
                }
            )
    return columns


def _as_list(value):
    if isinstance(value, str):
        value = value.strip()
        if value.startswith("["):
            return json.loads(value)
        return [part.strip() for part in value.split(",") if part.strip()]
    return [item.get("value") if isinstance(item, dict) else item for item in (value or [])]


def _subconto_filters(raw):
    """{kind: [values]} from the JSON text or the mapping of the parameter."""
    if isinstance(raw, str):
        raw = json.loads(raw) if raw.strip() else {}
    result = {}
    for kind, values in (raw or {}).items():
        values = [values] if isinstance(values, str) else list(values or [])
        if values:
            result[kind] = values
    return result


def _account_kinds(account):
    """Subconto of the account in slot order: [(kind, turnover_only)]."""
    rows = frappe.get_all(
        "Ledger Account Subconto",
        filters={"parent": account, "parenttype": "Ledger Account"},
        fields=["subconto_kind", "turnover_only"],
        order_by="idx",
    )
    return [(row.subconto_kind, bool(row.turnover_only)) for row in rows][:MAX_LEVELS]


def _postable_accounts(account):
    """The account itself, or its subaccounts down to the leaves when it is a group."""
    result, queue = [], [account]
    while queue:
        code = queue.pop(0)
        children = frappe.get_all("Ledger Account", filters={"parent_account": code}, pluck="name", order_by="name")
        if children:
            queue.extend(children)
        else:
            result.append(code)
    return result


def default_levels(account):
    levels = []
    if frappe.db.get_value("Ledger Account", account, "is_group"):
        levels.append(LEVEL_SUBACCOUNTS)
    return levels + [kind for kind, _only in _account_kinds(account)]


def _groups(account, levels, kind_filters):
    """One aq.Group per postable account (the slots differ by account) and whether its balance is readable."""
    subconto_levels = [level for level in levels if level not in (LEVEL_SUBACCOUNTS, LEVEL_CURRENCY)]
    groups = []
    for code in _postable_accounts(account):
        kinds = [kind for kind, _only in _account_kinds(code)]
        only = {kind for kind, turnover_only in _account_kinds(code) if turnover_only}
        if any(kind not in kinds for kind in kind_filters):
            continue
        slots = [kinds.index(kind) if kind in kinds else None for kind in subconto_levels]
        flt_slots = [(kinds.index(kind), values) for kind, values in kind_filters.items()]
        slow = bool(only & (set(subconto_levels) | set(kind_filters)))
        groups.append((aq.Group([code], level_slots=slots, filters=flt_slots, slow=slow), slow))
    return groups


def _presenter():
    cache = {}

    def present(kind, value):
        if not value:
            return ""
        key = (kind, value)
        if key not in cache:
            doctype = frappe.db.get_value("Subconto Kind", kind, "reference_doctype") if kind else None
            title = None
            if doctype and frappe.db.exists("DocType", doctype):
                title_field = frappe.get_meta(doctype).title_field
                if title_field:
                    title = frappe.db.get_value(doctype, value, title_field)
            cache[key] = title or value
        return cache[key]

    return present


def _split(net):
    net = flt(net, 2)
    return (net, 0.0) if net > 0 else (0.0, -net)


def get_data(filters):
    account = filters.account
    levels = _as_list(filters.levels) or default_levels(account)
    kind_filters = _subconto_filters(filters.subconto_filters)
    organizations = _as_list(filters.organizations)
    currency = filters.currency or None
    by_currency = LEVEL_CURRENCY in levels
    subconto_levels = [level for level in levels if level not in (LEVEL_SUBACCOUNTS, LEVEL_CURRENCY)]
    n_levels = len(subconto_levels)
    begin, end = getdate(filters.date_from), add_days(getdate(filters.date_to), 1)

    # cells: lowest-level key -> [turnover dr, turnover cr, opening net, closing net, has balance]
    cells = {}

    def cell(key):
        return cells.setdefault(key, [0.0, 0.0, 0.0, 0.0, False])

    def key_of(account_code, values, cur):
        values, out = iter(values), []
        for level in levels:
            if level == LEVEL_SUBACCOUNTS:
                out.append(account_code)
            elif level == LEVEL_CURRENCY:
                out.append(cur)
            else:
                out.append(next(values))
        return tuple(out)

    for group, slow in _groups(account, levels, kind_filters):
        args = dict(organizations=organizations, currency=currency, by_currency=by_currency, n_levels=n_levels)
        for (code, values, cur), vec in aq.acc_turnover(REGISTER, begin, end, [group], **args).items():
            row = cell(key_of(code, values, cur))
            row[0] += vec[0]
            row[1] += vec[1]
        if slow:
            continue
        for at, index in ((add_days(begin, -1), 2), (getdate(filters.date_to), 3)):
            for (code, values, cur), res in aq.acc_balance(REGISTER, at, [group], **args).items():
                row = cell(key_of(code, values, cur))
                row[index] += res["amount"]
                row[4] = True

    present = _presenter()
    kinds_of_levels = [None if level in (LEVEL_SUBACCOUNTS, LEVEL_CURRENCY) else level for level in levels]

    def shown(depth, value):
        return value if levels[depth] in (LEVEL_SUBACCOUNTS, LEVEL_CURRENCY) else present(kinds_of_levels[depth], value)

    # nodes: prefix -> [turnover dr, turnover cr, opening dr, opening cr, closing dr, closing cr, has balance]
    nodes = {}
    for key, (t_dr, t_cr, opening, closing, has_balance) in cells.items():
        o_dr, o_cr = _split(opening)
        c_dr, c_cr = _split(closing)
        if not any(flt(v, 2) for v in (t_dr, t_cr, o_dr, o_cr, c_dr, c_cr)):
            continue
        for depth in range(1, len(key) + 1):
            node = nodes.setdefault(key[:depth], [0.0] * 6 + [False])
            for i, value in enumerate((t_dr, t_cr, o_dr, o_cr, c_dr, c_cr)):
                node[i] += value
            node[6] = node[6] or has_balance

    data = []

    def walk(prefix):
        children = sorted(
            (k for k in nodes if len(k) == len(prefix) + 1 and k[: len(prefix)] == prefix),
            key=lambda k: (shown(len(prefix), k[-1]) or "").lower() if levels[len(prefix)] != LEVEL_SUBACCOUNTS else k[-1],
        )
        for child in children:
            t_dr, t_cr, o_dr, o_cr, c_dr, c_cr, has_balance = nodes[child]
            blank = lambda v: flt(v, 2) if has_balance else None  # noqa: E731
            data.append(
                {
                    "group_value": shown(len(child) - 1, child[-1]),
                    "indent": len(child) - 1,
                    "opening_dr": blank(o_dr),
                    "opening_cr": blank(o_cr),
                    "turnover_dr": flt(t_dr, 2),
                    "turnover_cr": flt(t_cr, 2),
                    "closing_dr": blank(c_dr),
                    "closing_cr": blank(c_cr),
                }
            )
            if len(child) < len(levels):
                walk(child)

    if levels:
        walk(())
    return data
