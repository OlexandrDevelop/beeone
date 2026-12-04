"""Profit And Loss reconciliation (FIN-367): the checks of «Перевірка правильності» with tolerance 0.01.

(а) Σ income − Σ expense = «Чистий результат»; (б) closed months agree with the register «Фінансовий результат»;
(в) Σ income = turnover of account 60 in the management Trial Balance (Cr for open months, Dr for closed ones —
the closing writes 60 off by Dr 60 – Cr 80); (г) gross profit = report «Валовий прибуток» with the same filters.
"""

import json

import frappe
from frappe import _
from frappe.utils import flt, get_last_day, getdate

TOLERANCE = 0.01
AMOUNT_PRECISION = 2
INCOME_ACCOUNT = "60"
CUTTING_FILTERS = ("business_line", "department", "income_expense_item")


def _check(name, label, left, right, **extra):
    diff = flt(left - right, AMOUNT_PRECISION)
    return {
        "name": name, "label": label, "left": flt(left, AMOUNT_PRECISION), "right": flt(right, AMOUNT_PRECISION),
        "diff": diff, "ok": abs(diff) <= TOLERANCE, "skipped": 0, **extra,
    }


def _skipped(name, label, reason):
    return {"name": name, "label": label, "left": None, "right": None, "diff": None, "ok": None, "skipped": 1, "reason": reason}


def _lines(filters):
    from beeone_app.finance.report.profit_and_loss.calc import calculate

    return calculate(filters)


def _sums(lines):
    """(income, cost of goods, expense, net) over all lines; expense is every item of the sign −1, cost included."""
    items = [i for line in lines.values() for i in line["items"]]
    income = flt(sum(i["amount"] for i in items if i["group"] == "income"), AMOUNT_PRECISION)
    cost = flt(sum(i["amount"] for i in items if i["group"] == "cost_of_goods"), AMOUNT_PRECISION)
    expense = flt(sum(i["amount"] for i in items if i["sign"] < 0), AMOUNT_PRECISION)
    net = flt(sum(i["sign"] * i["amount"] for i in items), AMOUNT_PRECISION)
    return income, cost, expense, net, flt(sum(i["amount"] for i in items if i["sign"] > 0), AMOUNT_PRECISION)


def check_net(filters):
    lines = _lines(filters)
    _income, _cost, expense, net, plus = _sums(lines)
    return _check("net_result", _("Σ доходів − Σ витрат = Чистий результат"), flt(plus - expense, AMOUNT_PRECISION), net)


def check_financial_result(filters):
    """Closed months of the period: the net result of the register «Доходи і витрати» against «Фінансовий результат»."""
    from beeone_app.finance.report.profit_and_loss.fin_result_source import compare_sources

    label = _("Збіг із регістром «Фінансовий результат»")
    differences = compare_sources(filters)
    from beeone_app.finance.choice import month_starts, report_organizations
    from beeone_app.finance.report.profit_and_loss.closed_months import is_closed

    closed = any(
        is_closed(organization, month)
        for month in month_starts(filters.period_from, filters.period_to)
        for organization in report_organizations(filters.get("organization"))
    )
    if not closed:
        return _skipped("financial_result", label, _("Немає закритих місяців"))
    diff = flt(sum(d["diff"] for d in differences), AMOUNT_PRECISION)
    return _check("financial_result", label, diff, 0.0, differences=differences)


def _segments(filters):
    """(organization, from, to, closed) for every organization and month of the period."""
    from beeone_app.finance.choice import month_starts, report_organizations
    from beeone_app.finance.report.profit_and_loss.closed_months import is_closed

    start, end = getdate(filters.period_from), getdate(filters.period_to)
    for organization in report_organizations(filters.get("organization")):
        for month in month_starts(start, end):
            yield organization, max(month, start), min(get_last_day(month), end), is_closed(organization, month)


def _turnover_60(organization, start, end, closed):
    from beeone_app.finance.report.trial_balance import calc
    from beeone_app.finance.report.trial_balance.trial_balance import SHOW_BOTH, validate_filters

    account = frappe.db.get_value("Management Account", {"code": INCOME_ACCOUNT}, "name") or INCOME_ACCOUNT
    tb_filters = validate_filters(
        {
            "period_from": str(start), "period_to": str(end), "organization": organization,
            "account": account, "subconto_levels": "0",
        }
    )
    tb_filters.show = SHOW_BOTH
    tb_filters.only_with_movement = 0
    rows = calc.calculate(tb_filters)
    row = next((r for r in rows if r.get("account") == account and not r.get("is_total")), None)
    if not row:
        return 0.0
    return flt(row.get("turnover_debit" if closed else "turnover_credit"))


def _register_income(filters, organization, start, end):
    from beeone_app.finance.report.profit_and_loss.calc import fetch_register_totals

    segment = frappe._dict(filters, organization=organization, period_from=str(start), period_to=str(end))
    return flt(sum(flt(r.income) for r in fetch_register_totals(segment) if r.item_kind == "income"), AMOUNT_PRECISION)


def check_trial_balance(filters):
    label = _("Σ доходів = обороти по 60 в ОСВ")
    if any(filters.get(f) for f in CUTTING_FILTERS):
        return _skipped("trial_balance_income", label, _("ОСВ не містить відборів за напрямом, підрозділом і статтею"))
    income = turnover = 0.0
    for organization, start, end, closed in _segments(filters):
        income += _register_income(filters, organization, start, end)
        turnover += _turnover_60(organization, start, end, closed)
    return _check("trial_balance_income", label, income, turnover)


def check_gross_profit(filters):
    from beeone_app.finance.report.profit_and_loss.drilldown import gross_profit_route
    from beeone_app.sales.report.gross_profit_report import gross_profit_report

    income, cost, _expense, _net, _plus = _sums(_lines(filters))
    gross = flt(income - cost, AMOUNT_PRECISION)
    report_filters = frappe._dict(gross_profit_route(filters, filters.period_from, filters.period_to)["filters"])
    _columns, rows = gross_profit_report.execute(report_filters)[:2]
    report_gross = flt(sum(flt(r.get("gross_profit")) for r in rows if not r.get("is_total")), AMOUNT_PRECISION)
    return _check("gross_profit", _("Валовий прибуток = звіт «Валовий прибуток»"), gross, report_gross)


@frappe.whitelist()
def reconcile(filters=None):
    """Results of the four checks: {"checks": [...], "ok": bool, <name>: check}; a skipped check has `skipped` = 1."""
    from beeone_app.finance.report.profit_and_loss.drilldown import _check_access
    from beeone_app.finance.report.profit_and_loss.profit_and_loss import default_period, validate_filters
    from beeone_app.finance.report.profit_and_loss.variants import apply

    _check_access()
    if isinstance(filters, str):
        filters = json.loads(filters)
    filters = frappe._dict(filters or {})
    if not (filters.get("period_from") and filters.get("period_to")):
        filters.period_from, filters.period_to = default_period()
    apply(filters)
    validate_filters(filters)

    checks = [check_net(filters)]
    checks += [check_financial_result(filters), check_trial_balance(filters), check_gross_profit(filters)]
    result = {c["name"]: c for c in checks}
    result["checks"] = checks
    result["ok"] = all(c["ok"] in (True, None) for c in checks)
    return result
