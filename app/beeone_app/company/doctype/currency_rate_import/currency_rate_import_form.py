# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Parameter behaviour of the Currency Rate Import form (KOM-051, FND-004/005).

Source of truth: docs/компанія/завантаження-курсів-валют.md, "Поведінка параметрів".
Server checks are KOM-052, the algorithm is KOM-053, the schedule is KOM-054.
"""

import datetime

import frappe
from frappe.utils import add_days, cint, getdate, today

from beeone_app.company.settings import ADMIN_ROLE
from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_create

DOCTYPE = "Currency Rate Import"
NBU = "nbu_download"
DEFAULT_TIME = datetime.time(16, 30)
SCHEDULE_FIELDS = ("schedule_enabled", "schedule_time")
PARAMETER_FIELDS = ("date_from", "date_to", "currencies", "overwrite_manual")
NO_NBU_CURRENCY = "Немає валют зі способом „Завантаження з НБУ“"


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _accounting_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency")


def _nbu_filters():
    """Currencies loaded from NBU: not the accounting one, not marked for deletion."""
    filters = {"rate_method": NBU, "deletion_mark": 0}
    accounting = _accounting_currency()
    if accounting:
        filters["name"] = ["!=", accounting]
    return filters


def nbu_currencies():
    return frappe.get_all("Currency", filters=_nbu_filters(), pluck="name", order_by="name")


def next_gap_start(currency=None):
    """The day after the last loaded date, not later than today; today when nothing was loaded."""
    from beeone_app.company.currency_rates import last_loaded_date

    current = getdate(today())
    if currency:
        last = last_loaded_date(currency)
    else:
        dates = [last_loaded_date(name) for name in nbu_currencies()]
        dates = [value for value in dates if value]
        last = max(dates) if dates else None
    if not last:
        return current
    return min(add_days(last, 1), current)


def default_dates(run="evening"):
    """Dates of the scheduled job: from the first gap; to tomorrow (main run) or today (morning run)."""
    current = getdate(today())
    date_to = current if run == "morning" else add_days(current, 1)
    return frappe._dict(date_from=next_gap_start(), date_to=date_to)


@on_create(DOCTYPE)
def on_create_currency_rate_import(doc):
    current = getdate(today())
    doc.date_from = current
    doc.date_to = current
    doc.set("currencies", [])
    for name in nbu_currencies():
        doc.append("currencies", {"currency": name})
    doc.overwrite_manual = 0
    doc.schedule_enabled = 1
    doc.schedule_time = DEFAULT_TIME


def requests_count(doc):
    """One request per day of the period returns all currencies."""
    date_from, date_to = _get(doc, "date_from"), _get(doc, "date_to")
    if not (date_from and date_to):
        return 0
    return max((getdate(date_to) - getdate(date_from)).days + 1, 0)


def _hint(doc, row=None):
    # a hint only: the dates are not changed
    count = requests_count(doc)
    doc.requests_count = count
    return count


on_change(DOCTYPE, "date_from")(_hint)
on_change(DOCTYPE, "date_to")(_hint)


@choice(DOCTYPE, "currencies.currency", message="Валюту „{значення}“ не можна обрати для завантаження з НБУ")
def currencies_choice(doc, row=None):
    """NBU method only, not the accounting currency, not marked for deletion, without repeats."""
    filters = _nbu_filters()
    taken = {
        _get(item, "currency")
        for item in (_get(doc, "currencies", []) or [])
        if _get(item, "currency") and item is not row
    }
    excluded = set(taken)
    if "name" in filters:
        excluded.add(filters["name"][1])
    filters["name"] = ["not in", sorted(excluded)] if excluded else ["is", "set"]
    return filters


@on_change(DOCTYPE, "schedule_enabled")
def on_change_schedule_enabled(doc, row=None):
    # disabled: schedule_time is hidden (see visible_fields)
    if not cint(_get(doc, "schedule_enabled", 0)):
        return
    if not nbu_currencies():
        doc.schedule_enabled = 0
        frappe.throw(frappe._(NO_NBU_CURRENCY))


def _is_admin(roles=None):
    if roles is None:
        if frappe.session.user == "Administrator":
            return True
        roles = frappe.get_roles()
    return ADMIN_ROLE in roles


def visible_fields(doc, roles=None):
    """Parameters are always shown; the schedule only to the administrator, the time only while enabled."""
    shown = set(PARAMETER_FIELDS)
    if _is_admin(roles):
        shown.add("schedule_enabled")
        if cint(_get(doc, "schedule_enabled", 0)):
            shown.add("schedule_time")
    return shown


def field_limits(doc=None, fieldname=None):
    limits = {"schedule_time": {"min_time": "00:00", "max_time": "23:59"}}
    return limits.get(fieldname, {}) if fieldname else limits
