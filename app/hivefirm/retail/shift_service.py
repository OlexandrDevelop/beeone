# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Shift commands that call the fiscal provider (ROZ-053: opening, A1).

Single source of truth: docs/роздріб/зміна.md (Алгоритми › А1. Відкриття).
X-report (ROZ-054, А2) and closing (ROZ-055, А3) are here too.
"""

import frappe
from frappe import _
from frappe.beeone.providers.fiscal import COUNT_KEYS, MONEY_KEYS, Z_KEYS, FiscalError, FiscalOffline
from frappe.utils import flt, get_datetime, now_datetime, time_diff_in_hours

from hivefirm.retail import shift_states
from hivefirm.retail.doctype.pos_shift.pos_shift import _shift_max_hours
from hivefirm.retail.doctype.pos_shift.pos_shift_form import calculate_totals, fill_from_register
from hivefirm.retail.fiscal.mapping import from_minor
from hivefirm.retail.fiscal.registry import resolve_device
from hivefirm.retail.fiscal.secrets import strip_secrets

DOCTYPE = "POS Shift"
OFFLINE = "Немає зв'язку з сервером ПРРО"
NOT_OPEN = "Зміна не відкрита"
NO_DEVICE = "Для каси „{0}“ не вказано фіскальний пристрій"
UNSENT_RECEIPTS = "Відправте офлайн-чеки або скасуйте чернетки"
COUNTED_CASH_REQUIRED = "Введіть фактичний залишок готівки"
COUNTED_CASH_NEGATIVE = "Фактичний залишок готівки не може бути від'ємним"
Z_MISMATCH = "Розбіжність між Z-звітом і чеками: готівка {0}, картка {1}"
SHIFT_TOO_LONG = "Зміна триває понад 24 години: закрийте і відкрийте нову"
UNSENT_STATUSES = ["draft", "offline_pending", "fiscal_error"]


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


def create_retail_report(shift):
    """Create the Retail Sales Report of the closed shift (ROZ-155, other module; the report is not built yet)."""
    try:
        from hivefirm.retail.retail_report_service import create_retail_report as create
    except ImportError:
        return None
    return create(shift)


def _receipts_total(doctype, shift, kind):
    """Sum of the payments of the shift documents in `fiscalized` status for the payment kind."""
    parent, child = f"`tab{doctype}`", f"`tab{doctype} Payment`"
    rows = frappe.db.sql(
        f"select coalesce(sum(p.amount), 0) from {parent} d join {child} p on p.parent = d.name "
        "where d.shift = %s and d.receipt_status = 'fiscalized' and d.docstatus < 2 and p.payment_kind = %s",
        (shift, kind),
    )
    return flt(rows[0][0])


def _z_difference(doc):
    """Z-report minus the shift documents (sales minus returns), cash and card apart."""
    result = {}
    for kind in ("cash", "card"):
        in_system = _receipts_total("POS Receipt", doc.name, kind) - _receipts_total("POS Return", doc.name, kind)
        in_z = flt(doc.get(f"sell_{kind}")) - flt(doc.get(f"return_{kind}"))
        result[kind] = round(in_z - in_system, 2)
    return result


@frappe.whitelist()
def close_shift(shift, counted_cash=None):
    """Close the shift (А3): checks, Z-report of the device, totals, comparison with the receipts, retail report.

    «Закрити зміну» and «Повторити закриття» are this one method. A provider error leaves `close_error`,
    no connection leaves `closing` (a shift opened offline needs the connection to close); both are committed,
    then raised like in `x_report`. A difference between the Z-report and the receipts is only a warning.
    """
    doc = frappe.get_doc(DOCTYPE, shift)
    doc.check_permission("write")
    shift_states.check_close_right(doc)

    if frappe.db.exists("POS Receipt", {"shift": doc.name, "receipt_status": ["in", UNSENT_STATUSES]}) or (
        frappe.db.exists("POS Return", {"shift": doc.name, "receipt_status": ["in", UNSENT_STATUSES]})
    ):
        frappe.throw(_(UNSENT_RECEIPTS))
    if counted_cash is None or counted_cash == "":
        frappe.throw(_(COUNTED_CASH_REQUIRED))
    if flt(counted_cash) < 0:
        frappe.throw(_(COUNTED_CASH_NEGATIVE))

    device_name = frappe.db.get_value("POS Register", doc.pos_register, "fiscal_device")
    if not device_name:
        frappe.throw(_(NO_DEVICE).format(doc.pos_register))

    shift_states.set_state(doc, "closing")
    frappe.db.commit()

    device = resolve_device(device_name)
    try:
        answer = device.close_shift() or {}
    except FiscalOffline:
        _keep_message(doc, _(OFFLINE))
        frappe.throw(_(OFFLINE))
    except FiscalError as exc:
        message = strip_secrets(str(exc), device_name)
        doc.provider_message = message
        shift_states.set_state(doc, "close_error")
        frappe.db.commit()
        raise FiscalError(message) from None

    for key in MONEY_KEYS:
        doc.set(key, flt(from_minor(answer.get(key) or 0)))
    for key in COUNT_KEYS:
        doc.set(key, int(answer.get(key) or 0))
    doc.z_report_no = answer.get("z_report_no")
    doc.closed_at = now_datetime()
    doc.counted_cash = flt(counted_cash)
    doc.provider_message = None
    calculate_totals(doc)
    shift_states.set_state(doc, "closed")

    difference = _z_difference(doc)
    if difference["cash"] or difference["card"]:
        frappe.msgprint(
            _(Z_MISMATCH).format(f"{difference['cash']:.2f}", f"{difference['card']:.2f}"), indicator="orange"
        )
    create_retail_report(doc.name)
    return {
        "name": doc.name,
        "shift_state": doc.shift_state,
        "z_report_no": doc.z_report_no,
        "expected_cash": doc.expected_cash,
        "cash_difference": doc.cash_difference,
        "z_difference": difference,
    }


def _opened_at(shift):
    doc = shift if hasattr(shift, "get") else frappe.get_doc(DOCTYPE, shift)
    return get_datetime(f"{doc.get('posting_date')} {doc.get('posting_time') or '00:00:00'}")


def shift_age_hours(shift) -> float:
    """Hours since the shift was opened (posting date and time)."""
    return flt(time_diff_in_hours(now_datetime(), _opened_at(shift)))


def shift_too_long(shift) -> bool:
    """The shift lasts longer than `shift_max_hours` of the tax parameters register (24 by default)."""
    return shift_age_hours(shift) > _shift_max_hours()


def check_shift_age(shift):
    """Opening a receipt: a shift longer than `shift_max_hours` must be closed first (ROZ-079 calls this)."""
    if shift_too_long(shift):
        frappe.throw(_(SHIFT_TOO_LONG))
