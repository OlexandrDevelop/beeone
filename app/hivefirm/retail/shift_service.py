# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Shift commands that call the fiscal provider (ROZ-053: opening, A1).

Single source of truth: docs/роздріб/зміна.md (Алгоритми › А1. Відкриття).
X-report (ROZ-054, А2) is here too; closing is ROZ-055.
"""

import frappe
from frappe import _
from frappe.beeone.providers.fiscal import COUNT_KEYS, MONEY_KEYS, Z_KEYS, FiscalError, FiscalOffline
from frappe.utils import flt, get_datetime, now_datetime

from hivefirm.retail.doctype.pos_shift.pos_shift_form import calculate_totals, fill_from_register
from hivefirm.retail.fiscal.mapping import from_minor
from hivefirm.retail.fiscal.registry import resolve_device
from hivefirm.retail.fiscal.secrets import strip_secrets

DOCTYPE = "POS Shift"
OFFLINE = "Немає зв'язку з сервером ПРРО"
NOT_OPEN = "Зміна не відкрита"
NO_DEVICE = "Для каси „{0}“ не вказано фіскальний пристрій"


def _provider_time(answer):
    """The opening moment from the provider answer, the server time when it has none."""
    opened_at = (answer or {}).get("opened_at")
    try:
        return get_datetime(opened_at) if opened_at else now_datetime()
    except Exception:
        return now_datetime()


@frappe.whitelist()
def open_shift(pos_register):
    """Open a shift on the register: checks, `open_shift` of the provider, then the document.

    The document exists only after the provider answered (or was offline and the device allows it).
    """
    register = frappe.db.get_value("POS Register", pos_register, ["name", "fiscal_device"], as_dict=True)
    if not register:
        frappe.throw(_("Касу РРО {0} не знайдено").format(pos_register), frappe.DoesNotExistError)
    if not register.fiscal_device:
        frappe.throw(_(NO_DEVICE).format(pos_register))

    now = now_datetime()
    shift = frappe.new_doc(DOCTYPE)
    shift.pos_register = pos_register
    shift.cashier = frappe.session.user
    shift.posting_date = now.date()
    shift.posting_time = now.time().replace(microsecond=0)
    shift.shift_state = "open"
    shift.fiscal_mode = "online"
    fill_from_register(shift)

    # checks of ROZ-051 before any provider call
    shift.check_cashier()
    shift.check_header_matches_register()
    shift.check_single_open_shift()
    shift.check_previous_shift()
    shift.check_opening_cash()

    device_name = register.fiscal_device
    device = resolve_device(device_name)
    try:
        answer = device.open_shift() or {}
    except FiscalOffline:
        if not frappe.db.get_value("Fiscal Device Setting", device_name, "allow_offline"):
            frappe.throw(_(OFFLINE))
        shift.fiscal_mode = "offline"
        shift.shift_id = None
    except FiscalError as exc:
        # no document: provider_message is not stored; the text goes to the cashier without secrets
        raise FiscalError(strip_secrets(str(exc), device_name)) from None
    else:
        shift.shift_id = answer.get("shift_id")
        opened_at = _provider_time(answer)
        shift.posting_date = opened_at.date()
        shift.posting_time = opened_at.time().replace(microsecond=0)

    shift.insert()
    return {"name": shift.name, "shift_id": shift.shift_id}


def _keep_message(shift, message):
    """Store the provider message only; the totals stay as they were. Committed: the caller raises next."""
    frappe.db.set_value(DOCTYPE, shift.name, "provider_message", message, update_modified=False)
    frappe.db.commit()


@frappe.whitelist()
def x_report(shift):
    """X-report (А2): refresh the totals snapshot of an open shift from the device, the shift stays open.

    The snapshot is written straight to the database: it is the provider answer, not a user edit.
    """
    doc = frappe.get_doc(DOCTYPE, shift)
    doc.check_permission("write")
    if doc.shift_state != "open":
        frappe.throw(_(NOT_OPEN))

    device_name = frappe.db.get_value("POS Register", doc.pos_register, "fiscal_device")
    if not device_name:
        frappe.throw(_(NO_DEVICE).format(doc.pos_register))
    device = resolve_device(device_name)
    try:
        answer = device.x_report() or {}
    except FiscalOffline:
        _keep_message(doc, _(OFFLINE))
        frappe.throw(_(OFFLINE))
    except FiscalError as exc:
        message = strip_secrets(str(exc), device_name)
        _keep_message(doc, message)
        raise FiscalError(message) from None

    values = {key: from_minor(answer.get(key) or 0) for key in MONEY_KEYS}
    values.update({key: int(answer.get(key) or 0) for key in COUNT_KEYS})
    for key in Z_KEYS:
        doc.set(key, values[key])
    calculate_totals(doc)
    values["expected_cash"] = doc.expected_cash
    values["cash_difference"] = doc.cash_difference
    values["provider_message"] = None
    frappe.db.set_value(DOCTYPE, doc.name, {k: flt(v) if k in MONEY_KEYS else v for k, v in values.items()})
    return {key: values[key] for key in (*Z_KEYS, "expected_cash")}
