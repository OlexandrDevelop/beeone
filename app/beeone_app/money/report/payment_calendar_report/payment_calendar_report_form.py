# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Filter behaviour of the Payment Calendar Report form (GRO-318, FND-004, FND-005).

Source of truth: docs/гроші/звіт-платіжний-календар.md, "Параметри і відбори" (Поведінка).
The filters are a pseudo-document `Payment Calendar Report`. The server checks are in
payment_calendar_report.validate_filters (GRO-021); the calculation is GRO-319.
"""

import frappe
from frappe.utils import add_days, add_months, date_diff, get_first_day, getdate

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change

DOCTYPE = "Payment Calendar Report"
MAX_DAYS = 366
DEFAULT_DAYS = 30


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        setattr(doc, key, value)


def period_starts(period_from, period_to, periodicity="day"):
    """Start dates of the report columns: days, weeks from Monday or calendar months."""
    start, end = getdate(period_from), getdate(period_to)
    if periodicity == "week":
        start = add_days(start, -start.weekday())
    elif periodicity == "month":
        start = get_first_day(start)
    starts = []
    while start <= end:
        starts.append(start)
        if periodicity == "week":
            start = add_days(start, 7)
        elif periodicity == "month":
            start = add_months(start, 1)
        else:
            start = add_days(start, 1)
    return starts


@on_change(DOCTYPE, "periodicity")
def on_change_periodicity(doc, row=None):
    """Changes the report columns only (see period_starts); period_from / period_to stay."""


@on_change(DOCTYPE, "period_from")
def on_change_period_from(doc, row=None):
    """period_to before period_from becomes +30 days; a span over 366 days is cut to 366."""
    period_from, period_to = _get(doc, "period_from"), _get(doc, "period_to")
    if not period_from or not period_to:
        return
    period_from, period_to = getdate(period_from), getdate(period_to)
    if period_to < period_from:
        _set(doc, "period_to", str(add_days(period_from, DEFAULT_DAYS)))
    elif date_diff(period_to, period_from) > MAX_DAYS:
        _set(doc, "period_to", str(add_days(period_from, MAX_DAYS)))


@on_change(DOCTYPE, "direction")
def on_change_direction(doc, row=None):
    """Empty - both directions; receipt / payment - one direction. Other parameters stay."""


@on_change(DOCTYPE, "cash_flow_item")
def on_change_cash_flow_item(doc, row=None):
    """A chosen group stands for all its elements (expanded by the calculation, GRO-319)."""


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    """Elements only; nothing else changes."""


def field_state(doc, field):
    """Availability of a parameter for the form: {"read_only": bool, "hidden": bool}."""
    read_only = False
    if field == "currency":
        from beeone_app.company.settings import is_enabled

        read_only = not is_enabled("use_multi_currency")
    return {"read_only": read_only, "hidden": False}


def default_currency():
    """Accounting currency: the value of currency while use_multi_currency is off."""
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency")


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    """Without use_multi_currency the currency is the accounting currency and cannot differ."""
    if field_state(doc, "currency")["read_only"]:
        _set(doc, "currency", default_currency())


@choice(DOCTYPE, "currency", message="Валюта не існує або позначена на видалення")
def choice_currency(doc, row=None):
    """Existing currencies not marked for deletion."""
    return {"deletion_mark": 0}


@choice(DOCTYPE, "cash_flow_item", message="Стаття руху позначена на видалення", allow_groups=True)
def choice_cash_flow_item(doc, row=None):
    """Groups and elements of cash flow items, not marked for deletion."""
    return {"deletion_mark": 0}


@choice(DOCTYPE, "counterparty", message="Контрагент має бути елементом, а не групою")
def choice_counterparty(doc, row=None):
    """Counterparty elements only (groups are excluded by the shared choice filter)."""
    return {"is_group": 0}
