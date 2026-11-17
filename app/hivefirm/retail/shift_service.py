# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Shift commands that call the fiscal provider (ROZ-053: opening, A1).

Single source of truth: docs/роздріб/зміна.md (Алгоритми › А1. Відкриття).
X-report and closing are ROZ-054, ROZ-055.
"""

import frappe
from frappe import _
from frappe.beeone.providers.fiscal import FiscalError, FiscalOffline
from frappe.utils import get_datetime, now_datetime

from hivefirm.retail.doctype.pos_shift.pos_shift_form import fill_from_register
from hivefirm.retail.fiscal.registry import resolve_device
from hivefirm.retail.fiscal.secrets import strip_secrets

DOCTYPE = "POS Shift"
OFFLINE = "Немає зв'язку з сервером ПРРО"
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
