# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-110: Ledger Period Closing header behaviour — defaults, organization/period handlers, choices, visibility.

Source: docs/бухоблік/закриття-періоду.md (Поведінка полів › Шапка).
The checks at saving are BUH-118; the execution of the steps is BUH-111…117.
"""

import frappe
from frappe.utils import add_months, get_first_day, get_last_day, getdate, today

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_create

DOCTYPE = "Ledger Period Closing"
END_OF_DAY = "23:59:59"
# К0…К5 in the order of the document
STEPS = ("check", "cost_adjustment", "fx_revaluation", "production_costs", "close_income_expense", "close_result")
STEP5 = "close_result"
QUARTER_END_MONTHS = (3, 6, 9, 12)
YEAR_END_MONTHS = (12,)
STATE_COLORS = {"done": "green", "warning": "orange", "error": "red", "pending": "gray", "skipped": "gray"}
READONLY_AFTER_SUBMIT = ("organization", "period")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        doc.set(key, value)


def _context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _month_start(value=None):
    return get_first_day(getdate(value) if value else getdate(today()))


def _user_organization():
    """The main organization of the user (User Default), the constant default_organization is the fallback."""
    from beeone_app.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def _current_employee():
    return frappe.db.get_value("Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name")


def _is_closed(organization, month):
    """The month of the organization has a posted closing document."""
    return bool(
        frappe.db.exists(DOCTYPE, {"organization": organization, "period": _month_start(month), "docstatus": 1})
    )


def default_period(organization=None):
    """The previous month; if it is already closed — the first not closed month after it."""
    month = add_months(_month_start(), -1)
    if organization:
        while _is_closed(organization, month):
            month = add_months(month, 1)
    return month


def step5_needed(policy, period) -> bool:
    """К5 is needed by the periodicity of the result closing: month — always, quarter — Mar/Jun/Sep/Dec, year — Dec."""
    if isinstance(policy, dict):
        policy = policy.get("result_closing_period")
    elif policy is not None and not isinstance(policy, str):
        policy = getattr(policy, "result_closing_period", None)
    month = getdate(period).month
    if policy == "quarter":
        return month in QUARTER_END_MONTHS
    if policy == "year":
        return month in YEAR_END_MONTHS
    return True


def state_color(state) -> str:
    """Colour of the closing state: done — green, warning — orange (yellow), error — red, the rest — gray."""
    return STATE_COLORS.get(state, "gray")


def _result_closing_period(organization, period):
    from beeone_app.ledger.policy import policy_on

    policy = policy_on(organization, get_last_day(getdate(period))) if organization else None
    return _get(policy, "result_closing_period") if policy else "month"


def fill_steps(doc):
    """All six steps in order, «Не виконано»; К5 «Не потрібен» when the month is not the end of the closing period."""
    period = _get(doc, "period")
    needed = True
    if period:
        needed = step5_needed(_result_closing_period(_get(doc, "organization"), period), period)
    rows = [
        {"step": step, "state": "skipped" if step == STEP5 and not needed else "pending"} for step in STEPS
    ]
    if isinstance(doc, dict):
        doc["steps"] = rows
    else:
        doc.set("steps", [])
        for row in rows:
            doc.append("steps", row)
    _set(doc, "closing_state", None)


def _set_posting_moment(doc):
    period = _get(doc, "period")
    if period:
        _set(doc, "posting_date", get_last_day(getdate(period)))
        _set(doc, "posting_time", END_OF_DAY)


@on_create(DOCTYPE)
def on_create_closing(doc):
    # the list filter the form is opened from, else the user's main organization
    organization = _context(doc).get("organization") or _user_organization()
    _set(doc, "organization", organization or None)
    _set(doc, "period", default_period(organization))
    _set_posting_moment(doc)
    _set(doc, "responsible", _current_employee())
    _set(doc, "owner", frappe.session.user)
    fill_steps(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    fill_steps(doc)


@on_change(DOCTYPE, "period")
def on_change_period(doc, row=None):
    period = _get(doc, "period")
    if not period:
        return
    _set(doc, "period", _month_start(period))
    _set_posting_moment(doc)
    fill_steps(doc)


# ---------------------------------------------------------------- choices


def start_period(organization):
    """The first month the organization keeps the ledger: the earliest Ledger Policy with ledger_enabled; None if none."""
    if not organization:
        return None
    from beeone_app.ledger.doctype.ledger_policy.ledger_policy import ensure_register

    ensure_register()
    rows = frappe.get_all(
        "Ledger Policy",
        filters={"organization": organization, "ledger_enabled": 1},
        pluck="period",
        order_by="period asc",
        limit=1,
        ignore_permissions=True,
    )
    return getdate(rows[0]) if rows else None


def period_allowed(organization, period) -> bool:
    """The month is not earlier than the month the organization started the ledger."""
    start = start_period(organization)
    return bool(start) and _month_start(period) >= _month_start(start)


@frappe.whitelist()
def min_period(organization=None):
    """The lower bound of the month choice for the organization (first day of its start month), or None."""
    start = start_period(organization)
    return str(_month_start(start)) if start else None


def _allowed_organizations():
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


@choice(DOCTYPE, "organization", message="Організація «{значення}» недоступна для вибору")
def organization_choice(doc, row=None):
    from beeone_app.ledger.policy import organizations_with_ledger

    period = _get(doc, "period")
    on_date = get_last_day(getdate(period)) if period else today()
    names = list(organizations_with_ledger(on_date))
    allowed = _allowed_organizations()
    if allowed is not None:
        names = [name for name in names if name in allowed]
    return {"name": ["in", names or [""]]}


@choice(DOCTYPE, "responsible", message="Співробітник «{значення}» не підходить для вибору")
def responsible_choice(doc, row=None):
    filters = {"state": ["!=", "dismissed"], "deletion_mark": 0}
    if _get(doc, "organization"):
        filters["organization"] = _get(doc, "organization")
    return filters


# ---------------------------------------------------------------- visibility


def readonly_fields(doc) -> tuple:
    """organization and period are read-only after posting."""
    return READONLY_AFTER_SUBMIT if int(_get(doc, "docstatus", 0) or 0) == 1 else ()


def organization_visible() -> bool:
    return frappe.db.count("Organization", {"deletion_mark": 0}) > 1


# ---------------------------------------------------------------- steps (BUH-111)

from beeone_app.core.forms import totals  # noqa: E402


@totals(DOCTYPE)
def validate_closing_steps(doc):
    """The composition of the steps is fixed (К0–К5, in order); closing_state follows the steps."""
    from beeone_app.ledger import closing

    closing.validate_steps(doc)
    closing.recalculate_closing_state(doc)


@frappe.whitelist()
def journal_filters(name, step):
    """The filters for «Журнал проводок» on a double click on a step."""
    from beeone_app.ledger.closing import step_journal_filters

    return step_journal_filters({"name": name}, step)
