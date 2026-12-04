# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Readers of the register «Ledger Entry» (BUH-052): thin wrappers over ``frappe.beeone.accounting_query``.

Dates are inclusive days (``str`` or ``date``); the platform takes the end of a period as exclusive, so one day is added.
``levels`` are 1-based subconto slots (at most 3).
"""

import frappe
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, getdate

REGISTER = "Ledger Entry"
MAX_LEVELS = 3


def _end(date_to):
    return add_days(getdate(date_to), 1)


def _groups(accounts, levels):
    levels = tuple(levels)
    if len(levels) > MAX_LEVELS or any(level not in (1, 2, 3) for level in levels):
        frappe.throw(f"levels must be subconto slots 1..{MAX_LEVELS}: {levels}")
    return [aq.Group(accounts, level_slots=[level - 1 for level in levels])], len(levels)


def turnover(organization, accounts, date_from, date_to, levels=(), currency=False):
    groups, n_levels = _groups(accounts, levels)
    result = aq.acc_turnover(
        REGISTER, getdate(date_from), _end(date_to), groups,
        organizations=[organization], by_currency=bool(currency), n_levels=n_levels,
    )
    return [
        {
            "account": account, "levels": tuple(lvl), "currency": cur,
            "debit": vec[0], "credit": vec[1], "qty_debit": vec[2], "qty_credit": vec[3],
            "currency_debit": vec[4], "currency_credit": vec[5],
        }
        for (account, lvl, cur), vec in result.items()
    ]


def balance(organization, accounts, on_date, levels=()):
    groups, n_levels = _groups(accounts, levels)
    result = aq.acc_balance(REGISTER, on_date, groups, organizations=[organization], n_levels=n_levels)
    return [
        {"account": account, "levels": tuple(lvl), "currency": cur, **values}
        for (account, lvl, cur), values in result.items()
    ]


def entries(organization, account, date_from, date_to, limit):
    fields = ["name"] + [f.fieldname for f in frappe.get_meta(REGISTER).fields if f.fieldtype not in frappe.model.no_value_fields]
    rows, _truncated = aq.acc_entries(
        REGISTER, getdate(date_from), _end(date_to), [aq.Group([account])], fields, limit,
        organizations=[organization],
    )
    return rows


def corr_turnover(organization, account, date_from, date_to):
    result = aq.acc_corr_turnover(
        REGISTER, getdate(date_from), _end(date_to), [aq.Group([account])], organizations=[organization]
    )
    return [
        {"account": acc, "corr_account": corr, "debit": vec[0], "credit": vec[1]}
        for (acc, corr), vec in result.items()
    ]


def entry_balances(organization, accounts, on_date):
    type_fields = {
        "debit": [f"subconto_dr_kind_{i}" for i in (1, 2, 3)],
        "credit": [f"subconto_cr_kind_{i}" for i in (1, 2, 3)],
    }
    rows = aq.acc_entry_balances(REGISTER, organization, on_date, accounts, type_fields)
    for row in rows:
        row["debit"] = max(row["amount"], 0)
        row["credit"] = max(-row["amount"], 0)
    return rows
