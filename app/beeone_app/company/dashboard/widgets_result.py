# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Widgets «Запаси», «Дохід-витрати», «Касові розриви» of the Manager Dashboard
(docs/компанія/монітор-керівника.md, "Віджети", "Колонки"): `stock_cost` and the share of the goods without movement,
income / expense / profit of the period, the days when the payment plan exceeds the cash.

Each `compute(params)` returns the widget card (`title`, `value`, `caption`, `indicators`, `rows`...) or
`{"empty": ...}` when the source has no data; `None` when the widget is not shown: its display condition is not met
or the user may not read its source. The amounts are in the accounting currency (the display currency is KOM-181).
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.company.dashboard import params as dashboard_params
from beeone_app.company.settings import WAREHOUSE_TYPES, get_setting, is_enabled

STOCK_REGISTER = "Stock"
MANAGEMENT_REGISTER = "Management Entry"
CALENDAR_REGISTER = "Payment Calendar"
NO_MOVE_DAYS = 90
INCOME_ACCOUNT = "60"
EXPENSE_ACCOUNT = "70"
NEGATIVE_COLOR = "red"


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _round(value: Decimal, exp: str = "0.01") -> Decimal:
    return value.quantize(Decimal(exp), rounding=ROUND_HALF_UP)


def _empty() -> dict:
    return {"empty": _("Немає даних за період")}


def _can_read(register: str) -> bool:
    return bool(frappe.has_permission(register, "read"))


def _caption(start: date, end: date) -> str:
    return _("за період {0} — {1}").format(frappe.utils.formatdate(start), frappe.utils.formatdate(end))


def _row_rights(register: str, alias: str) -> str:
    """Row rights of the user (RLS by organization etc.) as a SQL condition on the table alias."""
    from frappe.beeone.registers.rights import query_conditions

    rights = query_conditions(register)
    return rights.replace(f"`tab{register}`.", f"{alias}.") if rights else ""


def _organizations_condition(organizations: list[str], alias: str, values: dict) -> str:
    values["organizations"] = tuple(organizations or [""])
    return f"{alias}.`organization` in %(organizations)s"


def warehouses_exist() -> bool:
    """Condition of «Запаси»: `default_warehouse` is set or a warehouse / retail store exists."""
    if get_setting("default_warehouse"):
        return True
    return bool(
        frappe.db.exists("Business Unit", {"unit_type": ["in", list(WAREHOUSE_TYPES)], "deletion_mark": 0})
    )


def finance_enabled() -> bool:
    """The subsystem «фінанси» is on when at least one organization keeps the ledger."""
    from beeone_app.ledger.policy import organizations_with_ledger

    try:
        return bool(organizations_with_ledger())
    except Exception:
        return False


# ------------------------------------------------------------------ stock


def _stock_positions(organizations: list[str], on_date: date) -> list[dict]:
    """Cost, quantity and the date of the last movement of every position (warehouse, item, variant, batch) at the end of
    `on_date`; the register keeps `amount` signed (an expense is negative), so the balance is the plain sum."""
    values: dict = {"on_date": on_date}
    conditions = ["s.`posting_date` <= %(on_date)s", _organizations_condition(organizations, "s", values)]
    rights = _row_rights(STOCK_REGISTER, "s")
    if rights:
        conditions.append(rights)
    sql = f"""
        select s.`warehouse`, s.`item`, s.`item_variant`, s.`batch`,
            coalesce(sum(s.`amount`), 0) as cost,
            coalesce(sum(s.`qty`), 0) as qty,
            max(s.`posting_date`) as last_move
        from `tabStock` s
        where {" and ".join(conditions)}
        group by s.`warehouse`, s.`item`, s.`item_variant`, s.`batch`
    """  # noqa: S608
    return frappe.db.sql(sql, values, as_dict=True)


def compute_stock(params: dict) -> dict | None:
    """`stock_cost` = Σ «Собівартість» of «Запаси на складах» at the end of today, by warehouses;
    `no_move_share` = cost of the positions without movement for 90 days or more / `stock_cost` × 100."""
    if not warehouses_exist() or not _can_read(STOCK_REGISTER):
        return None
    on_date = dashboard_params.current_date()
    positions = _stock_positions(dashboard_params.resolve_organizations(params), on_date)
    by_warehouse: dict[str, Decimal] = defaultdict(Decimal)
    total = no_move = Decimal(0)
    border = on_date - timedelta(days=NO_MOVE_DAYS)
    for row in positions:
        cost = _d(row["cost"])
        if not cost and not _d(row["qty"]):
            continue
        by_warehouse[row["warehouse"]] += cost
        total += cost
        if cost > 0 and row.get("last_move") and getdate(row["last_move"]) <= border:
            no_move += cost
    if not by_warehouse:
        return _empty()
    share = _round(no_move / total * 100, "0.1") if total > 0 else Decimal(0)
    return {
        "id": "stock",
        "title": _("Запаси"),
        "value": total,
        "caption": _("станом на {0}").format(frappe.utils.formatdate(on_date)),
        "indicators": {"stock_cost": total},
        "stock_cost": total,
        "no_move_share": share,
        "no_move_cost": no_move,
        "no_move_days": NO_MOVE_DAYS,
        "rows": [
            {"warehouse": warehouse, "stock_cost": cost} for warehouse, cost in sorted(by_warehouse.items())
        ],
    }


# ------------------------------------------------------------------ income and expense


def _account_condition(column: str, code: str) -> str:
    """Account of the group `code` (the account itself or a subaccount «code.x»)."""
    return f"(e.`{column}` = '{code}' or e.`{column}` like '{code}.%%')"


def _result_totals(organizations: list[str], start: date, end: date) -> tuple[Decimal, Decimal, int]:
    """(income, expense, entries) of the period by the results accounts of the management ledger: income = credit −
    debit of the accounts 60, expense = debit − credit of the accounts 70 (a reversal is a negative amount)."""
    values: dict = {"start": start, "end": end + timedelta(days=1)}
    conditions = ["e.`posting_date` >= %(start)s and e.`posting_date` < %(end)s", _organizations_condition(organizations, "e", values)]
    # the entries УП-ЗМ-5…7 of the month closing move 60/70 into 80/50.2: they are not income and expense
    conditions.append(
        "not (e.`registrar_type` = 'Month Closing' and (e.`content` like 'УП-ЗМ-5%%' or e.`content` like 'УП-ЗМ-6%%'"
        " or e.`content` like 'УП-ЗМ-7%%'))"
    )
    rights = _row_rights(MANAGEMENT_REGISTER, "e")
    if rights:
        conditions.append(rights)
    inc_dr, inc_cr = _account_condition("debit_account", INCOME_ACCOUNT), _account_condition("credit_account", INCOME_ACCOUNT)
    exp_dr, exp_cr = _account_condition("debit_account", EXPENSE_ACCOUNT), _account_condition("credit_account", EXPENSE_ACCOUNT)
    sql = f"""
        select
            coalesce(sum(case when {inc_cr} then e.`amount` else 0 end) - sum(case when {inc_dr} then e.`amount` else 0 end), 0) as income,
            coalesce(sum(case when {exp_dr} then e.`amount` else 0 end) - sum(case when {exp_cr} then e.`amount` else 0 end), 0) as expense,
            count(*) as entries
        from `tabManagement Entry` e
        where {" and ".join(conditions)} and ({inc_dr} or {inc_cr} or {exp_dr} or {exp_cr})
    """  # noqa: S608
    row = frappe.db.sql(sql, values, as_dict=True)[0]
    return _d(row["income"]), _d(row["expense"]), int(row["entries"] or 0)


def compute_income_expense(params: dict) -> dict | None:
    """Income, expense and profit (= income − expense) of the period; a negative profit is red."""
    if not (is_enabled("use_cash_basis_reporting") or finance_enabled()) or not _can_read(MANAGEMENT_REGISTER):
        return None
    start, end = dashboard_params.period_range((params or {}).get("period") or "month", dashboard_params.current_date())
    income, expense, entries = _result_totals(dashboard_params.resolve_organizations(params), start, end)
    if not entries:
        return _empty()
    profit = income - expense
    return {
        "id": "income_expense",
        "title": _("Дохід-витрати"),
        "value": profit,
        "caption": _caption(start, end),
        "indicators": {"income": income, "expense": expense, "profit": profit},
        "income": income,
        "expense": expense,
        "profit": profit,
        "profit_color": NEGATIVE_COLOR if profit < 0 else None,
    }


# ------------------------------------------------------------------ cash gaps


def period_end(period: str, on_date: date) -> date:
    """Last day of the period that contains `on_date`."""
    dashboard_params.period_range(period, on_date)  # validates the period
    if period == "day":
        return on_date
    if period == "week":
        return on_date + timedelta(days=6 - on_date.weekday())
    if period == "month":
        return on_date.replace(day=calendar.monthrange(on_date.year, on_date.month)[1])
    if period == "quarter":
        month = 3 * ((on_date.month - 1) // 3) + 3
        return date(on_date.year, month, calendar.monthrange(on_date.year, month)[1])
    return date(on_date.year, 12, 31)


# T-2801: the cash gap forecast looks at least this many days ahead, whatever the period of the dashboard
FORECAST_MIN_DAYS = 30


def forecast_end(period: str, on_date: date) -> date:
    """End of the cash gap forecast: the end of the dashboard period, but not earlier than `on_date` + 30 days (the
    default horizon of the report «Платіжний календар»)."""
    return max(period_end(period, on_date), on_date + timedelta(days=FORECAST_MIN_DAYS))


def _cash_balance(organizations: list[str], on_date: date) -> Decimal:
    from beeone_app.company.dashboard import widgets_money

    return sum((row["amount"] for row in widgets_money._cash_rows(organizations, on_date)), Decimal(0))


def _planned_by_date(organizations: list[str], on_date: date, end: date) -> dict[date, Decimal]:
    """Balance of the payment calendar by payment date up to `end` (receipts plus, payments minus); the plan overdue
    before today falls on today."""
    values: dict = {"end": end}
    conditions = ["c.`payment_date` <= %(end)s", _organizations_condition(organizations, "c", values)]
    rights = _row_rights(CALENDAR_REGISTER, "c")
    if rights:
        conditions.append(rights)
    sql = f"""
        select c.`payment_date`, c.`direction`,
            coalesce(sum(c.`amount`), 0) as amount
        from `tabPayment Calendar` c
        where {" and ".join(conditions)}
        group by c.`payment_date`, c.`direction`
    """  # noqa: S608
    planned: dict[date, Decimal] = defaultdict(Decimal)
    for row in frappe.db.sql(sql, values, as_dict=True):
        amount = _d(row["amount"])
        day = max(getdate(row["payment_date"]), on_date)
        planned[day] += amount if row["direction"] == "receipt" else -amount
    return planned


def compute_cash_gaps(params: dict) -> dict | None:
    """The gaps of the forecast up to the end of the period: the register plan plus the automatic sources (salary, taxes,
    loans, rent, recurring payments) — the same layer as the report «Платіжний календар». A gap is an unbroken run of days
    with a negative balance; `first_gap_date` is the first of them. Red."""
    # T-2801: the forecast does not need «Планувати оплату в замовленнях» — salary, taxes, recurring payments and the
    # debts are planned without it (the report «Платіжний календар» is always in the menu)
    if not _can_read(CALENDAR_REGISTER):
        return None
    from beeone_app.money.cash_forecast import summary

    today = dashboard_params.current_date()
    end = forecast_end((params or {}).get("period") or "month", today)
    organizations = dashboard_params.resolve_organizations(params)
    result = summary.analysis(organizations, today, end)
    if not result["has_flows"]:
        return _empty()
    gaps = [
        {"date": g["from"], "date_to": g["to"], "balance": _d(g["min_balance"]), "gap": _d(g["shortfall"])}
        for g in result["gaps"]
    ]
    first = result["first_gap"]
    return {
        "id": "cash_gaps",
        "title": _("Касові розриви"),
        "value": len(gaps),
        "caption": _caption(today, end)
        + (_(" · перший розрив {0}").format(frappe.utils.formatdate(first["from"])) if first else ""),
        "indicators": {},
        "gaps": len(gaps),
        "max_gap": max((g["gap"] for g in gaps), default=Decimal(0)),
        "first_gap_date": first["from"] if first else None,
        "color": NEGATIVE_COLOR if gaps else None,
        "rows": gaps,
    }
