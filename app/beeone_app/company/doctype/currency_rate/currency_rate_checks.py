# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Currency Rate: server checks on save (KOM-047).

Source of truth: docs/компанія/курси-валют.md (Перевірки полів, Контроль, Права).
Field behaviour of the form is KOM-046; the slice of the last rates is KOM-048.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from beeone_app.company.doctype.currency_rate.currency_rate_form import (
    DOCTYPE,
    MAX_RATE,
    _accounting_currency,
    _setting,
    max_date,
    min_date,
)

DEFAULT_DEVIATION_PERCENT = 50
NBU = "nbu"


def _date_text(value):
    return getdate(value).strftime("%d.%m.%Y")


def _blank(value):
    return value is None or value == ""


class _LockSubject:
    """Stand-in for the period lock: a rate record has no posting date, its day is rate_date."""

    def __init__(self, day):
        self.day = getdate(day)
        self.doctype = DOCTYPE
        self.organization = None

    def get(self, key, default=None):
        return getattr(self, key, default)

    def get_movement_moment(self):
        return self.day, None


def _lock_date(day):
    """The latest lock date covering the day (Period Lock without organization, or the application hook)."""
    dates = [
        getdate(row.lock_date)
        for row in frappe.get_all("Period Lock", fields=["lock_date"], filters=[["organization", "is", "not set"]])
        if row.lock_date and day <= getdate(row.lock_date)
    ]
    subject = _LockSubject(day)
    for hook_method in frappe.get_hooks("beeone_lock_date") or []:
        value = frappe.call(hook_method, doc=subject)
        if value and day <= getdate(value):
            dates.append(getdate(value))
    return max(dates) if dates else None


def _check_period(day):
    from frappe.beeone.registers.posting import period_locked

    if period_locked(_LockSubject(day)):
        lock = _lock_date(getdate(day))
        frappe.throw(_("Дата курсу у закритому періоді (до {0})").format(_date_text(lock) if lock else ""))


def _check_date(doc):
    if _blank(doc.rate_date):
        frappe.throw(_("Не заповнено поле „Дата курсу“"))
    day = getdate(doc.rate_date)
    if day < min_date() or day > max_date():
        frappe.throw(_("Дата курсу виходить за допустимі межі"))
    _check_period(day)
    before = doc.get_doc_before_save() if not doc.is_new() else None
    if before and before.rate_date and getdate(before.rate_date) != day:
        # moving a record out of a closed period is a change of that period too
        _check_period(before.rate_date)


def _check_currency(doc):
    if _blank(doc.currency):
        frappe.throw(_("Не заповнено поле „Валюта“"))
    if doc.currency == _accounting_currency():
        frappe.throw(_("Для валюти обліку курс не встановлюється (завжди 1)"))
    if cint(frappe.db.get_value("Currency", doc.currency, "deletion_mark")):
        frappe.throw(_("Валюта „{0}“ позначена на видалення").format(doc.currency))


def _check_unique(doc):
    filters = {"currency": doc.currency, "rate_date": getdate(doc.rate_date)}
    if not doc.is_new():
        filters["name"] = ["!=", doc.name]
    if frappe.db.exists(DOCTYPE, filters):
        frappe.throw(_("На {0} для валюти „{1}“ курс уже встановлено").format(_date_text(doc.rate_date), doc.currency))


def _check_rate(doc):
    if _blank(doc.rate) or flt(doc.rate) <= 0:
        frappe.throw(_("Курс має бути більшим за нуль"))
    if flt(doc.rate) > MAX_RATE:
        frappe.throw(_("Курс не може перевищувати 9 999 999,9999"))


def _check_multiplicity(doc):
    value = doc.multiplicity
    if _blank(value) or flt(value) != cint(value) or cint(value) < 1:
        frappe.throw(_("Кратність має бути цілим числом, не меншим за 1"))


def _warn_deviation(doc):
    if doc.source == NBU:
        return
    filters = {"currency": doc.currency, "rate_date": ["<", getdate(doc.rate_date)]}
    if not doc.is_new():
        filters["name"] = ["!=", doc.name]
    rows = frappe.get_all(
        DOCTYPE, filters=filters, fields=["rate", "multiplicity"], order_by="rate_date desc", limit=1
    )
    if not rows:
        return
    previous = flt(rows[0].rate) / (cint(rows[0].multiplicity) or 1)
    if previous <= 0:
        return
    current = flt(doc.rate) / cint(doc.multiplicity)
    threshold = flt(_setting("rate_deviation_percent", DEFAULT_DEVIATION_PERCENT))
    if abs(current - previous) / previous * 100 > threshold:
        frappe.msgprint(
            _("Курс відрізняється від попереднього більш ніж на {0} %. Перевірте значення").format(
                f"{threshold:g}"
            ),
            indicator="orange",
        )


def validate(doc, method=None):
    _check_date(doc)
    _check_currency(doc)
    _check_unique(doc)
    _check_rate(doc)
    _check_multiplicity(doc)
    _warn_deviation(doc)
