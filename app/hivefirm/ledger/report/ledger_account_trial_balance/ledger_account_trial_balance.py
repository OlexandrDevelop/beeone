# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-013, BUH-144, BUH-145, BUH-146: «Ledger Account Trial Balance» (ОСВ по рахунку).

BUH-013 gives the parameters, defaults and access; BUH-144 groups the account
by the ``levels`` and calculates the opening balance, turnover and closing
balance. BUH-145 adds the quantity and the currency amount columns. BUH-146 shows, under
every lowest-level group, the turnover in the correspondence with other accounts (``by_corr``).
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
NO_CURRENCY = "Рахунок {0} не веде валютний облік"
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
    if filters.get("currency") and not _keeps(filters.account, "currency_accounting"):
        frappe.throw(_(NO_CURRENCY).format(filters.account))


def _keeps(account, flag):
    """The account or one of its subaccounts keeps quantity/currency records."""
    return any(frappe.db.get_value("Ledger Account", code, flag) for code in _postable_accounts(account))


def execute(filters=None):
    check_access()
    filters = frappe._dict(filters or {})
    if filters.get("account") and filters.get("with_quantity") in (None, ""):
        filters.with_quantity = int(_keeps(filters.account, "quantity_accounting"))
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    validate_filters(filters)
    return get_columns(filters), get_data(filters)


def _with_currency(filters):
    return bool(filters.get("currency")) or LEVEL_CURRENCY in _as_list(filters.get("levels"))


def get_columns(filters=None):
    filters = filters or {}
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
    if int(filters.get("by_corr") or 0):
        columns.insert(1, {"fieldname": "corr_account", "label": _("Correspondent Account"), "fieldtype": "Data", "width": 200})
    extra = []
    if int(filters.get("with_quantity") or 0):
        extra.append(("qty", "Quantity", "Float", 3))
    if _with_currency(filters):
        extra.append(("cur", "Currency Amount", "Currency", 2))
    for suffix, label, fieldtype, precision in extra:
        for key, key_label in (("opening", "Opening Balance"), ("turnover", "Turnover"), ("closing", "Closing Balance")):
            for side, side_label in (("dr", "Dr"), ("cr", "Cr")):
                columns.append(
                    {
                        "fieldname": f"{key}_{suffix}_{side}",
                        "label": _("{0} {1} {2}").format(_(label), _(key_label), _(side_label)),
                        "fieldtype": fieldtype,
                        "precision": precision,
                        "width": 130,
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


def _split(net, precision=2):
    net = flt(net, precision)
    return (net, 0.0) if net > 0 else (0.0, -net)


MEASURES = (("", 2), ("_qty", 3), ("_cur", 2))  # column suffix, precision; in the order of the vectors


def get_data(filters):
    account = filters.account
    levels = _as_list(filters.levels) or default_levels(account)
    kind_filters = _subconto_filters(filters.subconto_filters)
    organizations = _as_list(filters.organizations)
    currency = filters.currency or None
    with_quantity = bool(int(filters.get("with_quantity") or 0))
    with_currency = _with_currency(filters)
    by_currency = LEVEL_CURRENCY in levels
    by_corr = bool(int(filters.get("by_corr") or 0))
    subconto_levels = [level for level in levels if level not in (LEVEL_SUBACCOUNTS, LEVEL_CURRENCY)]
    n_levels = len(subconto_levels)
    begin, end = getdate(filters.date_from), add_days(getdate(filters.date_to), 1)
    # amounts of different currencies are not added: above the «Валюта» level the currency columns stay empty
    currency_depth = levels.index(LEVEL_CURRENCY) + 1 if by_currency and not currency else 0

    # cells: lowest-level key -> {"turnover": 6 sums, "opening": 3 nets, "closing": 3 nets, "balance": bool}
    cells = {}
    sources = {}  # lowest-level key -> {(account code, subconto values)} the key is read from (for the correspondence)

    def cell(key):
        return cells.setdefault(key, {"turnover": [0.0] * 6, "opening": [0.0] * 3, "closing": [0.0] * 3, "balance": False})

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
            key = key_of(code, values, cur)
            sources.setdefault(key, set()).add((code, tuple(values)))
            row = cell(key)["turnover"]
            for i in range(6):
                row[i] += vec[i]
        if slow:
            continue
        for at, part in ((add_days(begin, -1), "opening"), (getdate(filters.date_to), "closing")):
            for (code, values, cur), res in aq.acc_balance(REGISTER, at, [group], **args).items():
                row = cell(key_of(code, values, cur))
                for i, name in enumerate(("amount", "quantity", "currency_amount")):
                    row[part][i] += res[name]
                row["balance"] = True

    present = _presenter()
    kinds_of_levels = [None if level in (LEVEL_SUBACCOUNTS, LEVEL_CURRENCY) else level for level in levels]

    def shown(depth, value):
        return value if levels[depth] in (LEVEL_SUBACCOUNTS, LEVEL_CURRENCY) else present(kinds_of_levels[depth], value)

    # nodes: prefix -> {"sums": per measure [turnover dr, cr, opening dr, cr, closing dr, cr], "balance": bool}
    nodes = {}
    for key, item in cells.items():
        sums = []
        for m, (_suffix, precision) in enumerate(MEASURES):
            o_dr, o_cr = _split(item["opening"][m], precision)
            c_dr, c_cr = _split(item["closing"][m], precision)
            sums.append([item["turnover"][2 * m], item["turnover"][2 * m + 1], o_dr, o_cr, c_dr, c_cr])
        if not any(flt(v, MEASURES[m][1]) for m in range(3) for v in sums[m]):
            continue
        for depth in range(1, len(key) + 1):
            node = nodes.setdefault(key[:depth], {"sums": [[0.0] * 6 for _m in MEASURES], "balance": False})
            for m in range(3):
                for i, value in enumerate(sums[m]):
                    node["sums"][m][i] += value
            node["balance"] = node["balance"] or item["balance"]

    data = []

    def walk(prefix):
        children = sorted(
            (k for k in nodes if len(k) == len(prefix) + 1 and k[: len(prefix)] == prefix),
            key=lambda k: (shown(len(prefix), k[-1]) or "").lower() if levels[len(prefix)] != LEVEL_SUBACCOUNTS else k[-1],
        )
        for child in children:
            node = nodes[child]
            row = {"group_value": shown(len(child) - 1, child[-1]), "indent": len(child) - 1}
            for m, (suffix, precision) in enumerate(MEASURES):
                if (m == 1 and not with_quantity) or (m == 2 and (not with_currency or len(child) < currency_depth)):
                    continue
                t_dr, t_cr, o_dr, o_cr, c_dr, c_cr = node["sums"][m]
                blank = lambda v: flt(v, precision) if node["balance"] else None  # noqa: E731
                row.update(
                    {
                        f"opening{suffix}_dr": blank(o_dr),
                        f"opening{suffix}_cr": blank(o_cr),
                        f"turnover{suffix}_dr": flt(t_dr, precision),
                        f"turnover{suffix}_cr": flt(t_cr, precision),
                        f"closing{suffix}_dr": blank(c_dr),
                        f"closing{suffix}_cr": blank(c_cr),
                    }
                )
            data.append(row)
            if len(child) < len(levels):
                walk(child)
            elif by_corr:
                data.extend(corr_rows(child, len(child)))

    def corr_rows(key, indent):
        """Turnover of the group in the correspondence with other accounts: Dr of the account against the Cr of the corr., and back."""
        totals = {}
        cur = next((v for level, v in zip(levels, key) if level == LEVEL_CURRENCY), None)
        for code, values in sorted(sources.get(key, ())):
            kinds = [kind for kind, _only in _account_kinds(code)]
            slot_filters = [(kinds.index(kind), [value]) for kind, value in zip(subconto_levels, values)]
            slot_filters += [(kinds.index(kind), vals) for kind, vals in kind_filters.items()]
            group = aq.Group([code], filters=slot_filters)
            result = aq.acc_corr_turnover(
                REGISTER, begin, end, [group], organizations=organizations, currency=cur if by_currency else currency
            )
            for (_own, corr), vec in result.items():
                total = totals.setdefault(corr, [0.0, 0.0])
                total[0] += vec[0]
                total[1] += vec[1]
        rows = []
        for corr in sorted(totals):
            dr, cr = flt(totals[corr][0]), flt(totals[corr][1])
            if not dr and not cr:
                continue
            title = frappe.db.get_value("Ledger Account", corr, "account_name") if corr else None
            rows.append(
                {
                    "group_value": "",
                    "corr_account": f"{corr} {title}" if title else corr,
                    "corr_code": corr,
                    "turnover_dr": dr,
                    "turnover_cr": cr,
                    "indent": indent,
                }
            )
        return rows

    if levels:
        walk(())
    return data


@frappe.whitelist()
def drill_corr(filters, account, corr_account, side="dr"):
    """Filters of «Ledger Journal» for a correspondence row: ``side`` is the side of ``account`` (dr: Dr account / Cr corr.)."""
    check_access()
    filters = frappe._dict(json.loads(filters) if isinstance(filters, str) else filters)
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    own, other = (account, corr_account) if side == "dr" else (corr_account, account)
    return {
        "date_from": str(getdate(filters.date_from)),
        "date_to": str(getdate(filters.date_to)),
        "organizations": _as_list(filters.organizations),
        "account_dr": own,
        "account_cr": other,
    }
