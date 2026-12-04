"""Trial Balance drill-down (FIN-344): turnover -> entries or correspondence, balance -> next subconto,
registrar -> document.

A row is addressed by ``row_key``: ``{"account": name, "path": [presentation of subconto 1, 2, …], "currency": code}``
(the keys of the row in the report: the account of the nearest account row and the presentations of the
subconto rows above it).
"""

import json

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, flt, getdate

from beeone_app.finance.report.trial_balance import calc
from beeone_app.finance.report.trial_balance.trial_balance import _leaf_accounts, validate_filters

LIMIT = 1000
MODE_ENTRIES = "entries"
MODE_CORR = "corr"
ENTRY_FIELDS = [
    "name", "posting_date", "organization", "debit_account", "credit_account", "amount",
    "registrar_type", "registrar", "content",
] + [f"subconto_{side}_{i}" for side in ("debit", "credit") for i in (1, 2, 3)]


def _loads(value):
    return frappe._dict(json.loads(value)) if isinstance(value, str) else frappe._dict(value or {})


def _resolve(doctype, presentation):
    """Value (name) of a subconto row by its presentation: the title field of the DocType, else the name."""
    if not presentation or presentation == calc.UNSPECIFIED:
        return ""
    if frappe.db.exists(doctype, presentation):
        return presentation
    field = frappe.get_meta(doctype).title_field
    if field and field != "name":
        found = frappe.get_all(doctype, filters={field: presentation}, pluck="name", limit=1)
        if found:
            return found[0]
    return presentation


def _accounts_and_path(row_key, types_by_account=None):
    account = row_key.get("account")
    if not account:
        frappe.throw(_("Вкажіть рахунок рядка"))
    accounts = _leaf_accounts(account)
    path = []
    if row_key.get("path"):
        types = calc._subconto_types(accounts)
        shared = types.get(accounts[0], []) if accounts else []
        if not accounts or any(types.get(a, []) != shared for a in accounts) or len(row_key["path"]) > len(shared):
            frappe.throw(_("Субконто рядка недоступне для рахунку {0}").format(account))
        path = [_resolve(shared[i], p) for i, p in enumerate(row_key["path"])]
    return accounts, path


def _group(accounts, path):
    """Accounts with the path of subconto values as slot filters; empty values are checked after the read."""
    return aq.Group(accounts, level_slots=[], filters=[(i, [v]) for i, v in enumerate(path) if v])


def _side(column):
    for side in ("debit", "credit"):
        if side in column:
            return side
    frappe.throw(_("Колонка {0} не підтримує розшифровку").format(column))


def _entries(accounts, path, side, start, end, organizations, currency):
    rows, truncated = aq.acc_entries(
        calc.REGISTER, start, add_days(end, 1), [_group(accounts, path)], ENTRY_FIELDS, LIMIT, organizations, currency
    )
    out = []
    for r in rows:
        if r[f"{side}_account"] not in accounts:
            continue
        if any(not v and r.get(f"subconto_{side}_{i + 1}") for i, v in enumerate(path)):
            continue
        if any(v and r.get(f"subconto_{side}_{i + 1}") != v for i, v in enumerate(path)):
            continue
        out.append(r)
    return out, truncated


def _correspondence(accounts, path, side, start, end, organizations, currency):
    result = aq.acc_corr_turnover(calc.REGISTER, start, add_days(end, 1), [_group(accounts, path)], organizations, currency)
    index = 0 if side == "debit" else 1
    return [
        {"account": account, "corr_account": corr, "debit": flt(vec[0], 2), "credit": flt(vec[1], 2)}
        for (account, corr), vec in sorted(result.items())
        if account in accounts and vec[index]
    ]


def _expand(row_key, accounts, path, filters):
    """Rows of the next subconto level under the row; empty when the account has no next subconto."""
    types = calc._subconto_types(accounts)
    shared = types.get(accounts[0], []) if accounts else []
    level = len(path)
    if level >= len(shared):
        return []
    f = frappe._dict(filters)
    for key in ("variant", "subconto_1", "subconto_2", "subconto_3", "accounts", "preset_accounts"):
        f.pop(key, None)
    f.account = row_key["account"]
    f.show = calc.SHOW_BOTH
    f.subconto_levels = str(level + 1)
    for i, value in enumerate(path):
        f[f"subconto_{i + 1}"] = value
    f = validate_filters(f)
    rows = calc.calculate(f)
    base = next((r.get("indent", 0) for r in rows if r.get("account") == row_key["account"]), None)
    if base is None:  # a single leaf account: its own row is the first one
        base = next((r.get("indent", 0) for r in rows if r.get("account")), 0)
    return [r for r in rows if r.get("subconto_type") == shared[level] and r.get("indent") == base + 1 + level]


@frappe.whitelist()
def drilldown(row_key, column, filters, mode=MODE_ENTRIES):
    """Drill-down of a cell.

    column ``turnover_debit/credit`` (also with ``quantity_`` / ``currency_amount_``): entries of the period
    (mode ``entries``) or the correspondence of accounts (mode ``corr``); ``opening_*`` / ``closing_*``: rows of the
    next subconto level; ``registrar``: the document of the entry (``registrar_type`` + ``registrar`` in row_key).
    Returns ``{"kind": "entries" | "corr" | "balance" | "document", ...}``.
    """
    row_key, filters = _loads(row_key), _loads(filters)
    if column == "registrar":
        doctype, name = row_key.get("registrar_type"), row_key.get("registrar")
        if not doctype or not name or not frappe.db.exists(doctype, name):
            frappe.throw(_("Документ-реєстратор не знайдено"))
        frappe.has_permission(doctype, "read", doc=name, throw=True)
        return {"kind": "document", "doctype": doctype, "name": name}

    frappe.has_permission("Management Entry", "read", throw=True)
    filters = validate_filters(filters)  # period, organization access
    start, end = getdate(filters.period_from), getdate(filters.period_to)
    accounts, path = _accounts_and_path(row_key)
    base = column.removeprefix(calc.QUANTITY).removeprefix(calc.CURRENCY_AMOUNT)
    currency = row_key.get("currency") or filters.get("currency") or None

    if base.startswith(("opening_", "closing_")):
        return {"kind": "balance", "rows": _expand(row_key, accounts, path, _loads(filters))}
    if not base.startswith("turnover_"):
        frappe.throw(_("Колонка {0} не підтримує розшифровку").format(column))
    side = _side(base)
    organizations = calc._organizations(filters)
    if mode == MODE_CORR:
        return {"kind": "corr", "rows": _correspondence(accounts, path, side, start, end, organizations, currency)}
    rows, truncated = _entries(accounts, path, side, start, end, organizations, currency)
    return {"kind": "entries", "rows": rows, "truncated": truncated}
