# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Scheduled download of the NBU rates (KOM-054).

Source of truth: docs/компанія/завантаження-курсів-валют.md (Призначення, Поведінка при помилці).
The main run is at `schedule_time` (default 16:30) for tomorrow, the additional one is at 08:30 and fills the gaps.
"""

import datetime

import frappe
from frappe.utils import cint, get_time, getdate, now_datetime, today

DOCTYPE = "Currency Rate Import"
EVENING, MORNING = "evening", "morning"
MORNING_TIME = datetime.time(8, 30)
DEFAULT_TIME = datetime.time(16, 30)
SYSTEM_USER = "Administrator"


def _as_time(value):
    if not value:
        return DEFAULT_TIME
    value = get_time(value)
    return value.replace(second=0, microsecond=0)


def schedule_times(settings=None):
    """The two run times of the schedule as {kind: time}; empty when the schedule is disabled."""
    settings = settings or frappe.get_single(DOCTYPE)
    if not cint(settings.get("schedule_enabled")):
        return {}
    return {EVENING: _as_time(settings.get("schedule_time")), MORNING: MORNING_TIME}


def _log_failure(kind, exc):
    frappe.get_doc({
        "doctype": "Activity Log",
        "subject": frappe._("Завантаження курсів валют НБУ: початок"),
        "content": f"{kind}: {exc}",
        "status": "Failed",
        "user": frappe.session.user,
        "reference_doctype": DOCTYPE,
        "communication_date": now_datetime(),
    }).insert(ignore_permissions=True)


def run_scheduled(kind=EVENING):
    """Download of the rates by the schedule, as the system user; never raises on NBU failures.

    Returns the result of run_import() or None when the schedule is disabled or the run is impossible.
    """
    if kind not in (EVENING, MORNING):
        frappe.throw(frappe._("Невідомий вид запуску: {0}").format(kind))
    from beeone_app.company.doctype.currency_rate_import import currency_rate_import as module
    from beeone_app.company.doctype.currency_rate_import.currency_rate_import_form import (
        default_dates,
        nbu_currencies,
    )

    previous_user = frappe.session.user
    frappe.set_user(SYSTEM_USER)
    try:
        doc = frappe.get_doc(DOCTYPE)
        if not cint(doc.get("schedule_enabled")):
            return None
        dates = default_dates(kind)
        doc.date_from, doc.date_to = dates.date_from, dates.date_to
        if not [row for row in doc.get("currencies") if row.currency]:
            doc.set("currencies", [])
            for name in nbu_currencies():
                doc.append("currencies", {"currency": name})
        try:
            result = module.run_import(doc)
            frappe.db.commit()  # noqa: S608 - the run is a separate job, keep the register and the journal
            return result
        except frappe.ValidationError as exc:
            # e.g. no currency with the NBU method: the job does not fail, the reason goes to the journal
            frappe.db.rollback()
            _log_failure(kind, exc)
            frappe.db.commit()
            return None
    finally:
        frappe.set_user(previous_user)


def run_due():
    """Cron tick (every minute): starts the run whose time has come, once per day and kind."""
    now = now_datetime()
    current = now.time().replace(second=0, microsecond=0)
    for kind, at in schedule_times().items():
        if current != at:
            continue
        key = f"currency_rate_import:{kind}:{getdate(today())}"
        if frappe.cache().get_value(key):
            continue
        frappe.cache().set_value(key, 1, expires_in_sec=86400)
        run_scheduled(kind)
