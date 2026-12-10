# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Recurring Payment: a repeating payment or receipt without a document (docs/гроші/регулярний-платіж.md).

The forecast of the Payment Calendar Report reads it (beeone_app.money.cash_forecast.sources.recurring).
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, add_months, flt, getdate


class RecurringPayment(Document):
    def validate(self):
        if flt(self.amount) <= 0:
            frappe.throw(_("Сума має бути більшою за нуль"))
        if self.end_date and getdate(self.end_date) < getdate(self.start_date):
            frappe.throw(_("Дата «По» раніша за дату «З»"))


PERIOD_MONTHS = {"month": 1, "quarter": 3, "year": 12}


def occurrences(periodicity, start_date, end_date, date_from, date_to):
    """The payment dates of the periodicity from `start_date` that fall in [date_from, date_to] (and not after
    `end_date`). The day of the month is the day of `start_date`, cut to the last day of a shorter month."""
    start, date_from, date_to = getdate(start_date), getdate(date_from), getdate(date_to)
    if end_date:
        date_to = min(date_to, getdate(end_date))
    dates = []
    if periodicity == "week":
        day = start
        if day < date_from:
            day = add_days(day, ((date_from - day).days + 6) // 7 * 7)
        while day <= date_to:
            dates.append(day)
            day = add_days(day, 7)
        return dates
    step = PERIOD_MONTHS.get(periodicity)
    if not step:
        return dates
    index = 0
    while True:
        day = add_months(start.replace(day=1), index * step)
        day = day.replace(day=min(start.day, _last_day(day)))
        if day > date_to:
            return dates
        if day >= date_from:
            dates.append(day)
        index += 1


def _last_day(day):
    from frappe.utils import get_last_day

    return get_last_day(day).day
