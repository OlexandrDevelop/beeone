# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Scheduled jobs of the retail module (ROZ-056: automatic closing of shifts).

Single source of truth: docs/роздріб/зміна.md, docs/роздріб/фіскальні-пристрої.md (Автозакриття зміни о).
"""

import frappe
from frappe import _
from frappe.utils import get_datetime, get_time, getdate, now_datetime

from beeone_app.retail.shift_service import DOCTYPE, close_shift

AUTO_CLOSE_SUCCESS = "Автозакриття зміни {0}"
AUTO_CLOSE_FAILED = "Автозакриття зміни {0} не виконано: {1}"
AUTO_CLOSE_POSTPONED = "Автозакриття відкладено: є офлайн-чеки"
OFFLINE_SEND_FAILED = "Відправлення офлайн-чеків каси {0} не виконано"


def _log(subject, status, shift):
    frappe.get_doc(
        {
            "doctype": "Activity Log",
            "subject": subject,
            "status": status,
            "reference_doctype": DOCTYPE,
            "reference_name": shift,
            "user": frappe.session.user,
        }
    ).insert(ignore_permissions=True)


def _has_offline_receipts(shift):
    return any(
        frappe.db.exists(doctype, {"shift": shift, "receipt_status": "offline_pending"})
        for doctype in ("POS Receipt", "POS Return")
    )


def _due(shift, auto_close_time, now):
    """The device time of the day has come and the shift was opened before that moment of today."""
    limit = get_datetime(f"{getdate(now)} {get_time(auto_close_time)}")
    opened_at = get_datetime(f"{shift.posting_date} {shift.posting_time or '00:00:00'}")
    return limit <= now and opened_at <= limit


def auto_close_shifts():
    """Every minute: close the open shifts whose device `auto_close_time` has come, on behalf of the system.

    A failure of one shift does not stop the others; success and failure go to the Activity Log.
    """
    now = now_datetime()
    shifts = frappe.get_all(
        DOCTYPE,
        filters={"shift_state": "open"},
        fields=["name", "pos_register", "posting_date", "posting_time"],
        order_by="posting_date, posting_time",
    )
    previous_user = frappe.session.user
    frappe.set_user("Administrator")
    try:
        for shift in shifts:
            device = frappe.db.get_value("POS Register", shift.pos_register, "fiscal_device")
            auto_close_time = device and frappe.db.get_value("Fiscal Device Setting", device, "auto_close_time")
            if not auto_close_time or not _due(shift, auto_close_time, now):
                continue
            try:
                if _has_offline_receipts(shift.name):
                    _log(_(AUTO_CLOSE_POSTPONED), "Success", shift.name)
                    continue
                expected_cash = frappe.db.get_value(DOCTYPE, shift.name, "expected_cash")
                close_shift(shift.name, counted_cash=expected_cash)
                _log(_(AUTO_CLOSE_SUCCESS).format(shift.name), "Success", shift.name)
            except Exception as exc:
                frappe.db.rollback()
                _log(_(AUTO_CLOSE_FAILED).format(shift.name, exc), "Error", shift.name)
            frappe.db.commit()
    finally:
        frappe.set_user(previous_user)


def send_all_offline_receipts():
    """Every 5 minutes (ROZ-081, А5): send the `offline_pending` receipts of every register, on behalf of the system.

    A failure of one register does not stop the others.
    """
    from beeone_app.retail.fiscalization import send_offline_receipts

    registers = frappe.get_all(
        "POS Receipt",
        filters={"receipt_status": "offline_pending", "docstatus": 1},
        pluck="pos_register",
        distinct=True,
    )
    previous_user = frappe.session.user
    frappe.set_user("Administrator")
    try:
        for register in registers:
            try:
                send_offline_receipts(register)
            except Exception:
                frappe.db.rollback()
                frappe.log_error(title=_(OFFLINE_SEND_FAILED).format(register))
            frappe.db.commit()
    finally:
        frappe.set_user(previous_user)
