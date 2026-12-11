# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Drill-down and control equalities of the Manager Dashboard (docs/компанія/монітор-керівника.md, "Розшифровка",
"Перевірка правильності").

`drilldown(widget_id, params)` gives the report (or the list) with the filters already set; `consistency_check(params)`
compares the dashboard indicators with the reports over the same filters and returns the list of discrepancies.
"""

from __future__ import annotations

from decimal import Decimal

import frappe
from frappe.utils import flt

from beeone_app.company.dashboard import params as dashboard_params
from beeone_app.company.dashboard import registry, widgets_money, widgets_result, widgets_sales

TOLERANCE = Decimal("0.005")

CASH_REPORT = "Cash Balance Report"
CUSTOMER_REPORT = "Customer Settlements Report"
SUPPLIER_REPORT = "Supplier Settlements Report"
SALES_REPORT = "Sales Report"
STOCK_REPORT = "Stock Balance Report"
INCOME_EXPENSE_REPORT = "Income Expense Cash Report"
CALENDAR_REPORT = "Payment Calendar Report"
ORDER = "Customer Order"

# widget -> report; income_expense and cash_gaps are not named in the doc: the nearest report of the subsystem
REPORTS = {
    "cash": CASH_REPORT,
    "receivables": CUSTOMER_REPORT,
    "payables": SUPPLIER_REPORT,
    "sales": SALES_REPORT,
    "sales_trend": SALES_REPORT,
    "stock": STOCK_REPORT,
    "income_expense": INCOME_EXPENSE_REPORT,
    "cash_gaps": CALENDAR_REPORT,
}

# the reports whose organization parameter is a multiple choice
MULTI_ORGANIZATION = {SALES_REPORT, STOCK_REPORT}
# the reports that can show the amounts in the display currency
DISPLAY_CURRENCY = {SALES_REPORT, STOCK_REPORT}
# the Select values of the stock variant used by the dashboard: cost in the accounting currency
STOCK_VARIANT = "Вартість запасів"


def _params(params) -> dict:
    if isinstance(params, str):
        params = frappe.parse_json(params)
    return dict(params or {})


def _filters(report: str, params: dict, start, end) -> dict:
    """Organization, period and display currency of the dashboard; an empty parameter is not passed."""
    filters: dict = {}
    if report in (SALES_REPORT, STOCK_REPORT):
        filters.update(date_from=start, date_to=end)
    else:
        filters.update(period_from=start, period_to=end)
    organization = params.get("organization")
    if organization:
        filters["organization"] = [organization] if report in MULTI_ORGANIZATION else organization
    currency = params.get("display_currency")
    if currency and report in DISPLAY_CURRENCY:
        filters["display_currency"] = currency
    return filters


def _can_open(report: str) -> bool:
    return bool(frappe.has_permission("Report", "read", report) and frappe.has_permission(_ref_doctype(report), "read"))


def _ref_doctype(report: str) -> str:
    return frappe.db.get_value("Report", report, "ref_doctype") or "Report"


def _report_link(widget_id: str, params: dict) -> dict:
    report = REPORTS[widget_id]
    today = dashboard_params.current_date()
    start, end = dashboard_params.period_range(params.get("period") or "month", today)
    if widget_id in ("cash", "stock"):
        start = end = today  # the balance at the end of today
    elif widget_id in ("receivables", "payables"):
        end = today
    elif widget_id == "cash_gaps":
        start, end = today, widgets_result.forecast_end(params.get("period") or "month", today)
    filters = _filters(report, params, start, end)
    if widget_id in ("sales", "sales_trend"):
        filters["show_vat"] = 0  # the revenue of the widget is without VAT
    elif widget_id == "stock":
        filters["show_cost"] = 1
        filters["variant"] = STOCK_VARIANT
    elif widget_id == "cash":
        filters["amount_in"] = "base_currency"
    elif widget_id == "cash_gaps":
        filters["variant"] = "Касові розриви"  # T-2789: the list of the gaps with the first date and the depth
    return {"report": report, "filters": filters}


def _orders_link(params: dict) -> dict:
    """The list of customer orders with the quick filter «Відкриті»: the state group «Відкрите», posted orders."""
    states = frappe.get_all("Customer Order State", filters={"state_group": widgets_sales.OPEN_GROUP}, pluck="name")
    filters: dict = {"docstatus": 1, "order_state": ["in", states or [""]]}
    if params.get("organization"):
        filters["organization"] = params["organization"]
    return {"doctype": ORDER, "filters": filters}


def drilldown(widget_id: str, params=None) -> dict | None:
    """`{report | doctype, filters}` of the widget, or None when the widget has no drill-down or the user may not open
    the report (the widget is shown without the link)."""
    params = _params(params)
    if widget_id not in registry.WIDGETS:
        frappe.throw(frappe._("Невідомий віджет «{0}»").format(widget_id))
    if widget_id == "orders":
        return _orders_link(params) if frappe.has_permission(ORDER, "read") else None
    if widget_id not in REPORTS or not _can_open(REPORTS[widget_id]):
        return None
    return _report_link(widget_id, params)


@frappe.whitelist()
def get_drilldowns(params=None) -> dict:
    """The links «Докладніше» of all widgets for the page: widget id -> drilldown (only the widgets that have one)."""
    params = _params(params)
    result = {}
    for widget_id in registry.WIDGETS:
        link = drilldown(widget_id, params)
        if link:
            result[widget_id] = link
    return result


# ------------------------------------------------------------------ control equalities


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _difference(check: str, message: str, indicator, report) -> dict | None:
    indicator, report = _d(indicator), _d(report)
    if abs(indicator - report) <= TOLERANCE:
        return None
    return {"check": check, "message": frappe._(message), "indicator": indicator, "report": report}


def _indicator(card: dict | None, name: str) -> Decimal:
    return _d(((card or {}).get("indicators") or {}).get(name))


def _total_row(data: list[dict]) -> dict:
    return next((row for row in data if row.get("is_total") or row.get("kind") == "total"), {})


def _cash_report_total(params: dict, today) -> Decimal:
    from beeone_app.money.report.cash_balance_report import cash_balance_report as report

    filters = _filters(CASH_REPORT, params, today, today) | {"amount_in": "base_currency"}
    _columns, data = report.execute(report._prepared(filters))
    return _d(_total_row(data).get("closing"))


def _sales_report_total(params: dict, start, end) -> Decimal:
    from beeone_app.sales.report.sales_report import sales_report as report

    filters = _filters(SALES_REPORT, params, start, end) | {"show_vat": 0, "include_returns": 1}
    _columns, data = report.execute(filters)
    return _d(_total_row(data).get("amount"))


def _stock_report_total(params: dict, today) -> Decimal:
    from beeone_app.inventory.report.stock_balance_report import stock_balance_report as report

    filters = _filters(STOCK_REPORT, params, today, today) | {"show_cost": 1, "variant": STOCK_VARIANT}
    filters.pop("display_currency", None)  # the widgets are compared in the accounting currency
    _columns, data, *_message = report.execute(filters)
    return sum((_d(row.get("closing_cost")) for row in data if not row.get("indent")), Decimal(0))


def _customer_saldo(organizations: list[str], on_date) -> Decimal:
    """Balance of «Розрахунки з покупцями» at the end of the date (the report «Розрахунки з покупцями» closing balance
    over the same filters: the report is the register by counterparty / contract)."""
    rows = frappe.get_list(
        widgets_money.CUSTOMER_REGISTER,
        filters=[
            [widgets_money.CUSTOMER_REGISTER, "organization", "in", organizations or [""]],
            [widgets_money.CUSTOMER_REGISTER, "posting_date", "<=", on_date],
        ],
        fields=["organization", {"SUM": "amount", "as": "amount"}],
        group_by="organization",
        limit_page_length=0,
    )
    return sum((_d(row.get("amount")) for row in rows), Decimal(0))


def consistency_check(params=None) -> list[dict]:
    """Differences between the indicators and the reports over the same filters; an empty list is the norm.

    `cash_balance` = the closing balance of «Грошові кошти»; `receivable_balance` + advances = the balance of
    «Розрахунки з покупцями» (the advances are the negative part); `revenue` = the turnover of «Продажі» without VAT;
    Σ `stock_cost` by warehouses = the total of «Залишки запасів» at cost."""
    params = _params(params)
    today = dashboard_params.current_date()
    start, end = dashboard_params.period_range(params.get("period") or "month", today)
    organizations = dashboard_params.resolve_organizations(params)
    found = []

    cash = widgets_money.compute_cash(params)
    if cash is not None:
        found.append(
            _difference("cash_balance", "Залишок грошей не дорівнює залишку у звіті «Грошові кошти»", _indicator(cash, "cash_balance"), _cash_report_total(params, today))
        )

    receivables = widgets_money.compute_receivables(params)
    if receivables is not None:
        debt = _indicator(receivables, "receivable_balance")
        advance = _d(receivables.get("advance"))
        found.append(
            _difference("receivable_balance", "Борг покупців з авансами не дорівнює сальдо «Розрахунки з покупцями»", debt - advance, _customer_saldo(organizations, today))
        )

    sales = widgets_sales.compute_sales(params)
    if sales is not None:
        found.append(
            _difference("revenue", "Виручка не дорівнює обороту звіту «Продажі» без ПДВ", _indicator(sales, "revenue"), _sales_report_total(params, start, end))
        )

    stock = widgets_result.compute_stock(params)
    if stock is not None:
        by_warehouse = sum((_d(row["stock_cost"]) for row in stock.get("rows") or []), Decimal(0))
        found.append(
            _difference("stock_cost", "Σ запасів по складах не дорівнює підсумку звіту «Залишки запасів»", by_warehouse, _stock_report_total(params, today))
        )
    return [item for item in found if item]


@frappe.whitelist()
def check_consistency(params=None) -> list[dict]:
    """Diagnostics for «Адміністрування»; only the administrator."""
    if frappe.session.user != "Administrator" and "Адміністратор" not in frappe.get_roles():
        frappe.throw(frappe._("Недостатньо прав"), frappe.PermissionError)
    return [{k: flt(v) if isinstance(v, Decimal) else v for k, v in item.items()} for item in consistency_check(params)]
