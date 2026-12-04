"""GRO-316: Cash Flow Report — the four predefined variants and the drill-down.

A variant is the filter ``variant``; it presets the grouping flags read by `execute`. User variants are
saved by the platform `report_variants` under the report name and never change the predefined ones.
Drill-down: `drilldown(row_key, column, filters)`; `row_key` is the `row_key` of the rows `execute`
returns: {cash_account, cash_flow_activity, cash_flow_item, counterparty}, a dict or its JSON.
"""

import json
import re

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, get_last_day, getdate

REPORT = "Cash Flow Report"

BY_ITEMS = "За статтями"
BY_MONTHS = "За місяцями"
BY_COUNTERPARTIES = "За контрагентами"
BY_ACCOUNTS = "За касами та рахунками"
VARIANTS = (BY_ITEMS, BY_MONTHS, BY_COUNTERPARTIES, BY_ACCOUNTS)

# grouping flags of every variant (read by cash_flow_report._build_tree)
GROUPING = {
    BY_ITEMS: {"group_by_activity": 1, "group_by_counterparty": 0, "group_by_account": 0, "by_months": 0},
    BY_MONTHS: {"group_by_activity": 0, "group_by_counterparty": 0, "group_by_account": 0, "by_months": 1},
    BY_COUNTERPARTIES: {"group_by_activity": 0, "group_by_counterparty": 1, "group_by_account": 0, "by_months": 0},
    BY_ACCOUNTS: {"group_by_activity": 0, "group_by_counterparty": 0, "group_by_account": 1, "by_months": 0},
}
COLUMNS = ("receipt", "payment", "net")
MONTH_COLUMN = re.compile(r"^m_(\d{4})_(\d{2})$")


def list_variants():
    """Names of the predefined variants."""
    return list(VARIANTS)


def apply(filters):
    """Preset the grouping of `filters` (a frappe._dict) by the chosen variant; returns the same dict."""
    variant = filters.get("variant")
    if not variant:
        return filters
    if variant not in VARIANTS:
        frappe.throw(_("Невідомий варіант звіту: {0}").format(variant))
    filters.update(GROUPING[variant])
    return filters


def save_variant(title, settings, user=None, is_default=False, is_shared=False):
    """Save a user variant via the platform `report_variants`."""
    from frappe.beeone import report_variants

    return report_variants.save_variant(REPORT, title, settings, user=user, is_default=is_default, is_shared=is_shared)


def get_variant(title=None, name=None, user=None):
    from frappe.beeone import report_variants

    return report_variants.get_variant(REPORT, title=title, name=name, user=user)


def _parse_key(row_key):
    if isinstance(row_key, str):
        try:
            row_key = json.loads(row_key)
        except ValueError:
            row_key = {"cash_flow_item": row_key}
    from beeone_app.money.report.cash_flow_report.cash_flow_report import KEY_FIELDS

    return {k: v for k, v in (row_key or {}).items() if k in KEY_FIELDS and v not in (None, "")}


def _card(key):
    """{doctype, name} of what the row stands for: the item, else the cash box / bank account."""
    if key.get("cash_flow_item"):
        return {"doctype": "Cash Flow Item", "name": key["cash_flow_item"]}
    if key.get("cash_account"):
        doctype = frappe.db.get_value("Cash Balance", {"cash_account": key["cash_account"]}, "cash_account_type")
        return {"doctype": doctype or "Cash Box", "name": key["cash_account"]}
    if key.get("counterparty"):
        return {"doctype": "Counterparty", "name": key["counterparty"]}
    return None


def _period(filters, column):
    """Period of the drill-down: the report's, narrowed to the month of a month column."""
    start, end = getdate(filters.period_from), getdate(filters.period_to)
    match = MONTH_COLUMN.match(column or "")
    if match:
        month = getdate(f"{match.group(1)}-{match.group(2)}-01")
        start, end = max(start, get_first_day(month)), min(end, get_last_day(month))
    return start, end


def drilldown(row_key, column, filters=None):
    """What a double click opens: a card (on the label), or the documents behind the amount."""
    from beeone_app.money.report.cash_flow_report import cash_flow_report as report
    from beeone_app.money.report.cash_flow_report.cash_flow_report_form import validate_params

    report._check_access()
    filters = apply(frappe._dict(filters or {}))
    report.validate_filters(filters)
    validate_params(filters)

    key = _parse_key(row_key)
    if column in (None, "", "label", "cash_flow_item", "cash_account", "counterparty", "name"):
        return _card(key)
    if column not in COLUMNS and not MONTH_COLUMN.match(column):
        frappe.throw(_("Невідома колонка: {0}").format(column))

    # the row narrows the report's parameters; a group of items stands for its items
    scope = frappe._dict(filters)
    for field in ("cash_account", "counterparty", "cash_flow_activity"):
        if key.get(field):
            scope[field] = key[field]
    if key.get("cash_flow_item"):
        scope.cash_flow_item = key["cash_flow_item"]
        scope.cash_flow_items = None
    period_from, period_to = _period(filters, column)
    scope.period_from, scope.period_to = str(period_from), str(period_to)
    if key.get("cash_flow_item") or filters.get("cash_flow_item"):
        from beeone_app.money.report.cash_flow_report.cash_flow_report_form import get_item_set

        item_set = set(get_item_set(scope))
    else:
        item_set = None

    movements = report._movements(scope)
    rows = []
    for mv, _info in report.selected_movements(movements, scope, report.hidden_items_of(scope), item_set):
        amount = report._signed(mv)
        if column == "receipt" and amount <= 0:
            continue
        if column == "payment" and amount >= 0:
            continue
        rows.append((mv, amount))
    rows.sort(key=lambda r: (str(r[0].posting_date), str(r[0].posting_time or ""), r[0].registrar or "", r[0].line_no or 0))
    return [
        {
            "date": mv.posting_date,
            "document_type": mv.registrar_type,
            "document": mv.registrar,
            "cash_account": mv.cash_account,
            "counterparty": mv.counterparty,
            "cash_flow_item": mv.cash_flow_item,
            "amount": flt(-amount if column == "payment" else amount, 2),
        }
        for mv, amount in rows
    ]
