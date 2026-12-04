# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Currency Rate Import: server checks of the parameters (KOM-052).

Source: docs/компанія/завантаження-курсів-валют.md, "Поведінка параметрів" (Дата з і Дата по, Валюти,
Запускати за розкладом › Обмеження вибору, Перевірки). Called on save (schedule) and before `run`.
"""

import datetime

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate, today

from beeone_app.company.doctype.currency_rate_import.currency_rate_import_form import (
    NBU,
    NO_NBU_CURRENCY,
    _accounting_currency,
    _get,
    nbu_currencies,
)

MAX_PERIOD_DAYS = 366


def _check_period(doc):
    date_from, date_to = _get(doc, "date_from"), _get(doc, "date_to")
    if not date_from or not date_to:
        return
    date_from, date_to = getdate(date_from), getdate(date_to)
    if date_from > date_to:
        frappe.throw(_("Початок періоду пізніший за кінець"))
    if date_to > add_days(getdate(today()), 1):
        frappe.throw(_("Кінець періоду не може бути пізніше завтрашнього дня"))
    if (date_to - date_from).days + 1 > MAX_PERIOD_DAYS:
        frappe.throw(_("Період не більше року"))


def _currency_code(name):
    return frappe.db.get_value("Currency", name, "currency_name") or name


def _check_currencies(doc):
    rows = [_get(row, "currency") for row in (_get(doc, "currencies", []) or [])]
    rows = [name for name in rows if name]
    if not rows:
        frappe.throw(_("Вкажіть хоча б одну валюту"))
    seen = set()
    for name in rows:
        if name in seen:
            frappe.throw(_("Валюта „{0}“ вказана повторно").format(_currency_code(name)))
        seen.add(name)
    allowed = set(nbu_currencies())
    accounting = _accounting_currency()
    for name in rows:
        if name not in allowed or name == accounting:
            frappe.throw(
                _("Валюта „{0}“ не завантажується з НБУ — змініть спосіб встановлення курсу").format(
                    _currency_code(name)
                )
            )


def _as_time(value):
    if isinstance(value, datetime.timedelta):
        return (datetime.datetime.min + value).time()
    if isinstance(value, datetime.time):
        return value
    if isinstance(value, str) and value.strip():
        return datetime.time.fromisoformat(value.strip())
    return None


def _check_schedule(doc):
    if not cint(_get(doc, "schedule_enabled", 0)):
        return
    if not nbu_currencies():
        frappe.throw(_(NO_NBU_CURRENCY))
    value = _get(doc, "schedule_time")
    if value in (None, ""):
        return
    try:
        _as_time(value)
    except ValueError:
        frappe.throw(_("Година запуску має бути в межах 00:00–23:59"))


def validate(doc, method=None):
    _check_period(doc)
    _check_currencies(doc)
    _check_schedule(doc)
