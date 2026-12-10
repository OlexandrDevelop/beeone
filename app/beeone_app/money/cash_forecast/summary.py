"""The first cash gap of the forecast for the widgets, the manager monitor and the daily check: the same layer as the
report «Платіжний календар» (register plan + automatic sources, overdue on the first day), in the accounting currency."""

import frappe
from frappe.utils import add_days, getdate, nowdate


def _report():
    from beeone_app.money.report.payment_calendar_report import payment_calendar_report

    return payment_calendar_report


def analysis(organizations, date_from=None, date_to=None, days=30):
    """`engine.analyze` of the organizations (a list/set; None — all) from `date_from` to `date_to` (default today +
    `days`)."""
    report = _report()
    date_from = getdate(date_from or nowdate())
    date_to = getdate(date_to or add_days(date_from, days))
    filters = frappe._dict(
        period_from=str(date_from), period_to=str(date_to), periodicity="day", include_overdue=1, organization=None
    )
    organizations = set(organizations) if organizations is not None else None
    plan = report._plan_rows(filters, organizations)
    opening = report._opening_balance(filters, organizations)
    return report._gap_analysis(filters, plan, opening, lambda value: value)


def first_gap(organizations, date_from=None, date_to=None, days=30):
    """{"date", "shortfall", "min_balance", "min_date", "gaps"} of the first gap or None."""
    result = analysis(organizations, date_from, date_to, days)
    first = result["first_gap"]
    if not first:
        return None
    return {
        "date": first["from"],
        "shortfall": result["shortfall"],
        "min_balance": result["deepest"]["min_balance"],
        "min_date": result["deepest"]["min_date"],
        "gaps": len(result["gaps"]),
    }
