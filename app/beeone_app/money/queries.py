# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Typical reads of the «Cash Balance» register: balance at a date, turnovers by the requisites, balance of an
organization (GRO-301); of the «Advance Holder Settlements» and «Acquiring Settlements» registers: the balance of an
advance holder, debtors by the age of the issue, money in transit, the acquiring turnovers (GRO-303).

Source: docs/гроші/регістр-грошові-кошти.md, регістр-розрахунки-з-підзвітними.md, регістр-розрахунки-з-еквайрерами.md
(Типові запити, Призначення). The reports, the manager monitor and the cash/account selection in documents read the
registers here. All reads go through the platform queries and `frappe.get_list`, so the row-level rights on
organizations (RLS) are applied.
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


ADVANCE_REGISTER = "Advance Holder Settlements"
ACQUIRING_REGISTER = "Acquiring Settlements"


def _sum_rows(doctype, filters, group_by, resources, extra=()) -> list[dict]:
    """Rows of `doctype` grouped by `group_by` with the sums of `resources` (and `extra` aggregate fields)."""
    frappe.has_permission(doctype, "read", throw=True)
    rows = frappe.get_list(
        doctype,
        filters=filters,
        fields=[*group_by, *[{"SUM": f, "as": f} for f in resources], *extra],
        group_by=", ".join(group_by),
        order_by=", ".join(f"{f} asc" for f in group_by),
        limit_page_length=0,
    )
    return [{**row, **{f: _d(row.get(f)) for f in resources}} for row in rows]


def _check_period(period_from, period_to):
    start, end = frappe.utils.getdate(period_from), frappe.utils.getdate(period_to)
    if start > end:
        frappe.throw(frappe._("The start of the period is after its end"))
    return start, end


def advance_holder_balance(organization, employee, currency=None, at=None, by_settlement_document=False) -> list[dict]:
    """Balance of the advance holder on the end of the day `at` (today when empty) by `amount_currency` and
    `amount`, one row per `currency` (and per `settlement_document` when `by_settlement_document`).

    A balance > 0 is the debt of the advance holder, < 0 is an overspend.
    """
    group_by = ["currency", *(["settlement_document"] if by_settlement_document else [])]
    filters = [
        [ADVANCE_REGISTER, "organization", "=", organization],
        [ADVANCE_REGISTER, "employee", "=", employee],
        [ADVANCE_REGISTER, "posting_date", "<=", frappe.utils.getdate(at)],
    ]
    if currency:
        filters.append([ADVANCE_REGISTER, "currency", "=", currency])
    return _sum_rows(ADVANCE_REGISTER, filters, group_by, RESOURCES)


def advance_debtors(organization, at=None) -> list[dict]:
    """Advance holders with a positive balance on the end of the day `at`, the oldest issue first.

    Each row: `employee`, `currency`, `balance` (`amount_currency`), `balance_amount` (`amount`),
    `oldest_issue_date` (the date of the oldest `settlement_document` with a positive remainder) and
    `age_days` (`at` − `oldest_issue_date`). Sorted by `age_days` descending.
    """
    at = frappe.utils.getdate(at)
    filters = [
        [ADVANCE_REGISTER, "organization", "=", organization],
        [ADVANCE_REGISTER, "posting_date", "<=", at],
    ]
    rows = _sum_rows(
        ADVANCE_REGISTER,
        filters,
        ["employee", "currency", "settlement_document", "direction"],
        RESOURCES,
        extra=[{"MIN": "posting_date", "as": "first_date"}],
    )

    documents = {}
    for row in rows:
        item = documents.setdefault(
            (row["employee"], row["currency"], row["settlement_document"]),
            {"amount_currency": Decimal(0), "amount": Decimal(0), "issue_date": None},
        )
        for field in RESOURCES:
            item[field] += row[field]
        if row.get("direction") == "receipt":
            first = frappe.utils.getdate(row["first_date"])
            item["issue_date"] = first if item["issue_date"] is None else min(item["issue_date"], first)

    holders = {}
    for (employee, currency, _document), item in documents.items():
        holder = holders.setdefault(
            (employee, currency),
            {"balance": Decimal(0), "balance_amount": Decimal(0), "oldest_issue_date": None},
        )
        holder["balance"] += item["amount_currency"]
        holder["balance_amount"] += item["amount"]
        if item["amount_currency"] > 0 and item["issue_date"]:
            oldest = holder["oldest_issue_date"]
            holder["oldest_issue_date"] = item["issue_date"] if oldest is None else min(oldest, item["issue_date"])

    result = []
    for (employee, currency), holder in holders.items():
        if holder["balance"] <= 0:
            continue
        oldest = holder["oldest_issue_date"]
        result.append(
            {
                "employee": employee,
                "currency": currency,
                **holder,
                "age_days": (at - oldest).days if oldest else 0,
            }
        )
    return sorted(result, key=lambda r: (-r["age_days"], r["employee"], r["currency"]))


def acquiring_balance(organization, acquiring_terminal=None, currency=None, at=None) -> list[dict]:
    """Money in transit: the balance on the end of the day `at` (today when empty) by `amount_currency` and
    `amount`, one row per acquiring agreement and currency, with `commission_currency` — the turnover of the
    commission for all time up to `at`."""
    filters = [
        [ACQUIRING_REGISTER, "organization", "=", organization],
        [ACQUIRING_REGISTER, "posting_date", "<=", frappe.utils.getdate(at)],
    ]
    if acquiring_terminal:
        filters.append([ACQUIRING_REGISTER, "acquiring_terminal", "=", acquiring_terminal])
    if currency:
        filters.append([ACQUIRING_REGISTER, "currency", "=", currency])
    return _sum_rows(
        ACQUIRING_REGISTER, filters, ["acquiring_terminal", "currency"], (*RESOURCES, "commission_currency")
    )


def acquiring_turnovers(period_from, period_to, organization=None, acquiring_terminal=None) -> list[dict]:
    """Receipt, expense and commission for the period, both days included, one row per acquiring agreement and
    currency, to compare with the bank statement. The expense is positive (the register stores it with the minus);
    `commission_currency` is the sum of the commission of the period."""
    start, end = _check_period(period_from, period_to)
    filters = [[ACQUIRING_REGISTER, "posting_date", "between", [start, end]]]
    if organization:
        filters.append([ACQUIRING_REGISTER, "organization", "=", organization])
    if acquiring_terminal:
        filters.append([ACQUIRING_REGISTER, "acquiring_terminal", "=", acquiring_terminal])
    rows = _sum_rows(
        ACQUIRING_REGISTER,
        filters,
        ["acquiring_terminal", "currency", "direction"],
        (*RESOURCES, "commission_currency"),
    )

    result = {}
    for row in rows:
        item = result.setdefault(
            (row["acquiring_terminal"], row["currency"]),
            {
                "acquiring_terminal": row["acquiring_terminal"],
                "currency": row["currency"],
                "receipt_amount_currency": Decimal(0),
                "receipt_amount": Decimal(0),
                "expense_amount_currency": Decimal(0),
                "expense_amount": Decimal(0),
                "commission_currency": Decimal(0),
            },
        )
        prefix = "receipt" if row.get("direction") == "receipt" else "expense"
        sign = 1 if prefix == "receipt" else -1
        for field in RESOURCES:
            item[f"{prefix}_{field}"] += sign * row[field]
        item["commission_currency"] += row["commission_currency"]
    return [result[key] for key in sorted(result, key=lambda k: tuple(str(v) for v in k))]
