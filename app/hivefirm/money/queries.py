# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Typical reads of the «Cash Balance» register: balance at a date, turnovers by the requisites, balance of an
organization (GRO-301).

Source: docs/гроші/регістр-грошові-кошти.md (Типові запити, Призначення). The reports, the manager monitor and the
cash/account selection in documents read the register here. All reads go through the platform queries and
`frappe.get_list`, so the row-level rights on organizations (RLS) are applied.
"""

from decimal import Decimal

import frappe

REGISTER = "Cash Balance"
DIMENSIONS = ("organization", "cash_kind", "cash_account", "currency")
ATTRIBUTES = ("cash_flow_item", "counterparty")
GROUPABLE = (*DIMENSIONS, *ATTRIBUTES)
RESOURCES = ("amount_currency", "amount")


def _d(value):
    return Decimal(str(value or 0))


def _filters(organization=None, cash_kind=None, cash_account=None, currency=None) -> dict:
    values = {
        "organization": organization,
        "cash_kind": cash_kind,
        "cash_account": cash_account,
        "currency": currency,
    }
    return {key: value for key, value in values.items() if value}


def cash_balance_at(organization, cash_account=None, currency=None, at=None, cash_kind=None) -> list[dict]:
    """Balance on the end of the day `at` (now when empty) by `amount_currency` and `amount`, one row per
    (`organization`, `cash_kind`, `cash_account`, `currency`)."""
    from frappe.beeone.registers import query

    rows = query.balance(
        REGISTER,
        at=at,
        filters=_filters(organization, cash_kind, cash_account, currency),
        group_by=list(DIMENSIONS),
        resources=list(RESOURCES),
    )
    return [{**row, **{f: _d(row.get(f)) for f in RESOURCES}} for row in rows]


def cash_turnovers(
    period_from,
    period_to,
    organization=None,
    cash_kind=None,
    cash_account=None,
    currency=None,
    group_by=("cash_account",),
) -> list[dict]:
    """Receipt and expense for the period, both days included, by `amount_currency` and `amount`.

    Grouped by `group_by` (dimensions and the requisites `cash_flow_item`, `counterparty`). Each row has
    `receipt_amount_currency`, `receipt_amount`, `expense_amount_currency`, `expense_amount`; the expense is
    positive (the register stores it with the minus). An empty requisite (an internal movement has no
    counterparty) is one group with the value `None`.
    """
    group_by = list(group_by or ())
    unknown = [f for f in group_by if f not in GROUPABLE]
    if unknown:
        frappe.throw(frappe._("{0} cannot be a grouping of register {1}").format(", ".join(unknown), REGISTER))
    start, end = frappe.utils.getdate(period_from), frappe.utils.getdate(period_to)
    if start > end:
        frappe.throw(frappe._("The start of the period is after its end"))
    frappe.has_permission(REGISTER, "read", throw=True)

    filters = [[REGISTER, "posting_date", "between", [start, end]]]
    for field, value in _filters(organization, cash_kind, cash_account, currency).items():
        filters.append([REGISTER, field, "=", value])

    fields = [*group_by, "direction", *[{"SUM": f, "as": f} for f in RESOURCES]]
    rows = frappe.get_list(
        REGISTER,
        filters=filters,
        fields=fields,
        group_by=", ".join([*group_by, "direction"]),
        limit_page_length=0,
    )

    result = {}
    for row in rows:
        key = tuple(row.get(f) or None for f in group_by)
        item = result.setdefault(
            key,
            {
                **dict(zip(group_by, key, strict=True)),
                "receipt_amount_currency": Decimal(0),
                "receipt_amount": Decimal(0),
                "expense_amount_currency": Decimal(0),
                "expense_amount": Decimal(0),
            },
        )
        sign = 1 if row.get("direction") == "receipt" else -1
        prefix = "receipt" if sign == 1 else "expense"
        for field in RESOURCES:
            item[f"{prefix}_{field}"] += sign * _d(row.get(field))
    return [result[key] for key in sorted(result, key=lambda k: tuple("" if v is None else str(v) for v in k))]


def cash_balance_by_organization(organization, at) -> Decimal:
    """The sum of the balances of all cash desks and accounts of the organization in the accounting currency
    (`amount`) on the end of the day `at`."""
    return sum((row["amount"] for row in cash_balance_at(organization, at=at)), Decimal(0))
