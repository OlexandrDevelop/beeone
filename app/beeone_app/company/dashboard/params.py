# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Parameters of the Manager Dashboard (docs/компанія/монітор-керівника.md, "Параметри і відбори")."""

from __future__ import annotations

import calendar
from datetime import date, timedelta

import frappe
from frappe.utils import getdate, today

from beeone_app.company import enums
from beeone_app.company.settings import get_setting, is_enabled

PERIODS = ("day", "week", "month", "quarter", "year")


def allowed_organizations(user: str | None = None) -> list[str]:
    """Not deleted organizations the user may use (RLS by User Permission)."""
    user = user or frappe.session.user
    names = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name")
    if user == "Administrator":
        return names
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    if not entries:
        return names
    permitted = {entry.get("doc") for entry in entries}
    return [name for name in names if name in permitted]


def default_params(user: str | None = None) -> dict:
    organizations = allowed_organizations(user)
    return {
        "organization": organizations[0] if len(organizations) == 1 else None,
        "period": "month",
        "display_currency": get_setting("accounting_currency"),
        "compare_previous": 1,
    }


def resolve_organizations(params: dict, user: str | None = None) -> list[str]:
    """Organizations the widgets read; enforced on the server regardless of the client."""
    allowed = allowed_organizations(user)
    selected = (params or {}).get("organization")
    if not selected:
        return allowed
    if selected not in allowed:
        frappe.throw(frappe._("Організація «{0}» недоступна користувачу").format(selected), frappe.PermissionError)
    return [selected]


def _check_period(period: str) -> None:
    if period not in PERIODS:
        frappe.throw(frappe._("Невідомий період «{0}»").format(period))


def period_range(period: str, on_date) -> tuple[date, date]:
    """Start and end (inclusive) of the period that contains `on_date`, ending on it."""
    _check_period(period)
    end = getdate(on_date)
    if period == "day":
        start = end
    elif period == "week":
        start = end - timedelta(days=end.weekday())
    elif period == "month":
        start = end.replace(day=1)
    elif period == "quarter":
        start = end.replace(month=3 * ((end.month - 1) // 3) + 1, day=1)
    else:
        start = end.replace(month=1, day=1)
    return start, end


def previous_range(period: str, on_date) -> tuple[date, date]:
    """The previous period of the same length; month/quarter/year end on the same day or the last day of a shorter month."""
    start, end = period_range(period, on_date)
    if period in ("day", "week"):
        length = timedelta(days=1 if period == "day" else 7)
        return start - length, end - length
    months = {"month": 1, "quarter": 3, "year": 12}[period]
    index = start.year * 12 + start.month - 1 - months
    year, month = divmod(index, 12)
    month += 1
    prev_start = date(year, month, 1)
    # the offset of `end` inside the period, counted in months and days, is kept
    end_index = end.year * 12 + end.month - 1 - months
    end_year, end_month = divmod(end_index, 12)
    end_month += 1
    last_day = calendar.monthrange(end_year, end_month)[1]
    return prev_start, date(end_year, end_month, min(end.day, last_day))


def currency_filters() -> dict:
    return {"deletion_mark": 0}


def visibility() -> dict[str, bool]:
    return {
        "organization": is_enabled("use_multiple_organizations"),
        "period": True,
        "display_currency": is_enabled("use_multi_currency"),
        "compare_previous": True,
    }


def period_options() -> list[str]:
    return enums.options("periodicity").split("\n")


def current_date() -> date:
    return getdate(today())


@frappe.whitelist()
def get_param_state() -> dict:
    """Initial values, visibility and choice filters of the page parameters for the session user."""
    return {
        "defaults": default_params(),
        "visibility": visibility(),
        "filters": {"organization": {"deletion_mark": 0, "name": ["in", allowed_organizations() or [""]]},
                    "display_currency": currency_filters()},
    }
