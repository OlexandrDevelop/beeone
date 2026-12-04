# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Shift commands that call the fiscal provider (ROZ-053: opening, A1).

Single source of truth: docs/роздріб/зміна.md (Алгоритми › А1. Відкриття).
X-report (ROZ-054, А2) and closing (ROZ-055, А3) are here too.
«Апаратний РРО MG» answers with a ClientTask (ROZ-307): the page runs it in the cash program and the result comes to
`confirm_open_shift` / `confirm_x_report` / `confirm_close_shift`; the shift and the reports are written only then.
"""

import re


import frappe
from frappe import _
from frappe.beeone.providers.fiscal import COUNT_KEYS, MONEY_KEYS, Z_KEYS, FiscalError, FiscalOffline
from frappe.utils import flt, get_datetime, now_datetime, time_diff_in_hours

from beeone_app.retail import shift_states
from beeone_app.retail.doctype.pos_shift.pos_shift import _shift_max_hours
from beeone_app.retail.doctype.pos_shift.pos_shift_form import calculate_totals, fill_from_register
from beeone_app.retail.fiscal.mapping import from_minor
from beeone_app.retail.fiscal.mg_helpmicro import (
    ClientTask,
    checksum,
    parse_service_result,
    read_record,
    task_payload,
    write_record,
)
from beeone_app.retail.fiscal.registry import resolve_device
from beeone_app.retail.fiscal.secrets import strip_secrets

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
NOT_CLOSING = "Зміна не закривається: спершу виконайте «Закрити зміну»"
INVALID_TASK = "Некоректна відповідь апарата MG"
OTHER_RESPONSE = "Завдання апарата вже підтверджено іншою відповіддю"
SOLD_STATUSES = ("fiscalized", "returned")


def _provider_time(answer):
    """The opening moment from the provider answer, the server time when it has none."""
    opened_at = (answer or {}).get("opened_at")
    try:
        return get_datetime(opened_at) if opened_at else now_datetime()
    except Exception:
        return now_datetime()


def _new_shift(pos_register):
    """The register and the new (not saved) shift after the checks of ROZ-051, before any provider call."""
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

    shift.check_cashier()
    shift.check_header_matches_register()
    shift.check_single_open_shift()
    shift.check_previous_shift()
    shift.check_opening_cash()
    return register, shift


@frappe.whitelist()
def open_shift(pos_register):
    """Open a shift on the register: checks, `open_shift` of the provider, then the document.

    The document exists only after the provider answered (or was offline and the device allows it).
    «Апаратний РРО MG» gives `{"task": …}` instead: the document comes with `confirm_open_shift`.
    """
    register, shift = _new_shift(pos_register)
    device_name = register.fiscal_device
    device = resolve_device(device_name)
    try:
        answer = device.open_shift()
    except FiscalOffline:
        if not frappe.db.get_value("Fiscal Device Setting", device_name, "allow_offline"):
            frappe.throw(_(OFFLINE))
        shift.fiscal_mode = "offline"
        shift.shift_id = None
    except FiscalError as exc:
        # no document: provider_message is not stored; the text goes to the cashier without secrets
        raise FiscalError(strip_secrets(str(exc), device_name)) from None
    else:
        if isinstance(answer, ClientTask):
            return {"task": _issue(answer, device_name, _ref("POS Register", pos_register), pos_register=pos_register)}
        answer = answer or {}
        shift.shift_id = answer.get("shift_id")
        opened_at = _provider_time(answer)
        shift.posting_date = opened_at.date()
        shift.posting_time = opened_at.time().replace(microsecond=0)

    shift.insert()
    return {"name": shift.name, "shift_id": shift.shift_id}


# ---------------------------------------------------------------- «Апаратний РРО MG»: the task and its confirmation


def _ref(doctype, name):
    return frappe._dict(doctype=doctype, name=name)


def _record(operation, task_id, kind):
    return f"beeone-mg-{operation}-{task_id}-{kind}.json"


def _issue(task, setting, owner, **extra):
    """The task for the cash program, kept (signed) at its document: only the issued task can be confirmed."""
    payload = task_payload(task, setting, **extra)
    write_record(owner, _record(payload["operation"], payload["task_id"], "task"), payload)
    return payload


def _response(response):
    response = frappe.parse_json(response) if isinstance(response, str) else response
    task_id = response.get("task_id") if isinstance(response, dict) else None
    if not isinstance(task_id, str) or not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", task_id):
        raise FiscalError(_(INVALID_TASK))
    return frappe._dict(response)


def _accepted(operation, response, doctype, name=None):
    """The answer already given to this task (a repeated confirmation), None when it is not confirmed yet."""
    filename = _record(operation, response.task_id, "result")
    filters = {"file_name": filename, "attached_to_doctype": doctype, "is_private": 1}
    if name:
        filters["attached_to_name"] = name
    owner = frappe.db.get_value("File", filters, "attached_to_name")
    if not owner:
        return None
    stored = read_record(_ref(doctype, owner), filename)
    if stored["response"] != checksum(response):
        raise FiscalError(_(OTHER_RESPONSE))
    return {**stored["answer"], "repeated": True}


def _task_of(owner, operation, response, setting):
    """The issued task of the response, the last one of the operation (a retry replaces it), for the device now."""
    filename = _record(operation, response.task_id, "task")
    last = frappe.db.sql(
        "select file_name from `tabFile` where attached_to_doctype = %s and attached_to_name = %s and is_private = 1 "
        "and file_name like %s order by creation desc limit 1",
        (owner.doctype, owner.name, _record(operation, "%", "task")),
    )
    task = read_record(owner, filename) if last and last[0][0] == filename else None
    if not task or task.get("operation") != operation or task.get("setting") != setting:
        raise FiscalError(_(INVALID_TASK))
    return task


def _check(task, response, setting):
    try:
        return parse_service_result(task, response)
    except FiscalError as exc:
        raise FiscalError(strip_secrets(str(exc), setting)) from None


def _store(doc, operation, response, answer):
    write_record(doc, _record(operation, response.task_id, "result"), {"response": checksum(response), "answer": answer})


def _register_device(pos_register):
    device_name = frappe.db.get_value("POS Register", pos_register, "fiscal_device")
    if not device_name:
        frappe.throw(_(NO_DEVICE).format(pos_register))
    return device_name


@frappe.whitelist()
def confirm_open_shift(pos_register, response):
    """The result of `open_shift` of MG from the cash program: the shift document is created now.

    A repeated confirmation with the same result returns the same shift; another result for it is refused.
    """
    response = _response(response)
    frappe.db.get_value("POS Register", pos_register, "name", for_update=True)
    done = _accepted("open_shift", response, DOCTYPE)
    if done:
        if frappe.db.get_value(DOCTYPE, done["name"], "pos_register") != pos_register:
            raise FiscalError(_(INVALID_TASK))
        return done
    register, shift = _new_shift(pos_register)
    task = _task_of(_ref("POS Register", pos_register), "open_shift", response, register.fiscal_device)
    body = _check(task, response, register.fiscal_device)
    shift.shift_id = str(body["currZ"]) if body.get("currZ") not in (None, "") else None
    shift.insert()
    answer = {"name": shift.name, "shift_id": shift.shift_id}
    _store(shift, "open_shift", response, answer)
    return answer


def _document_totals(shift):
    """The totals of the shift from its fiscalized documents: the MG device prints its reports and returns no totals."""
    values = {}
    for kind in ("cash", "card"):
        values[f"sell_{kind}"] = _receipts_total("POS Receipt", shift, kind, SOLD_STATUSES)
        values[f"return_{kind}"] = _receipts_total("POS Return", shift, kind)
    for key in ("service_in", "service_out"):
        rows = frappe.db.sql(
            "select coalesce(sum(amount), 0) from `tabPOS Cash Movement` "
            "where shift = %s and operation_kind = %s and receipt_status = 'fiscalized' and docstatus = 1",
            (shift, key),
        )
        values[key] = flt(rows[0][0])
    values["receipts_count"] = frappe.db.count(
        "POS Receipt", {"shift": shift, "docstatus": 1, "receipt_status": ["in", SOLD_STATUSES]}
    )
    values["returns_count"] = frappe.db.count("POS Return", {"shift": shift, "docstatus": 1, "receipt_status": "fiscalized"})
    return values


def _keep_message(shift, message):
    """Store the provider message only; the totals stay as they were. Committed: the caller raises next."""
    frappe.db.set_value(DOCTYPE, shift.name, "provider_message", message, update_modified=False)
    frappe.db.commit()


def _write_snapshot(doc, values):
    """The X-report snapshot (hryvnias, counts) straight to the database: it is the provider answer, not a user edit."""
    for key in Z_KEYS:
        doc.set(key, values[key])
    calculate_totals(doc)
    values["expected_cash"] = doc.expected_cash
    values["cash_difference"] = doc.cash_difference
    values["provider_message"] = None
    frappe.db.set_value(DOCTYPE, doc.name, {k: flt(v) if k in MONEY_KEYS else v for k, v in values.items()})
    return {key: values[key] for key in (*Z_KEYS, "expected_cash")}


@frappe.whitelist()
def x_report(shift):
    """X-report (А2): refresh the totals snapshot of an open shift from the device, the shift stays open.

    «Апаратний РРО MG» gives `{"task": …}`: the snapshot comes with `confirm_x_report`.
    """
    doc = frappe.get_doc(DOCTYPE, shift)
    doc.check_permission("write")
    if doc.shift_state != "open":
        frappe.throw(_(NOT_OPEN))

    device_name = _register_device(doc.pos_register)
    device = resolve_device(device_name)
    try:
        answer = device.x_report()
    except FiscalOffline:
        _keep_message(doc, _(OFFLINE))
        frappe.throw(_(OFFLINE))
    except FiscalError as exc:
        message = strip_secrets(str(exc), device_name)
        _keep_message(doc, message)
        raise FiscalError(message) from None
    if isinstance(answer, ClientTask):
        return {"task": _issue(answer, device_name, doc, shift=doc.name)}

    answer = answer or {}
    values = {key: from_minor(answer.get(key) or 0) for key in MONEY_KEYS}
    values.update({key: int(answer.get(key) or 0) for key in COUNT_KEYS})
    return _write_snapshot(doc, values)


@frappe.whitelist()
def confirm_x_report(shift, response):
    """The result of `x_report` of MG: the device printed the X-report, the snapshot is the documents of the shift."""
    response = _response(response)
    doc = frappe.get_doc(DOCTYPE, shift)
    doc.check_permission("write")
    frappe.db.get_value(DOCTYPE, doc.name, "name", for_update=True)
    done = _accepted("x_report", response, DOCTYPE, doc.name)
    if done:
        return done
    if doc.shift_state != "open":
        frappe.throw(_(NOT_OPEN))
    device_name = _register_device(doc.pos_register)
    task = _task_of(doc, "x_report", response, device_name)
    try:
        _check(task, response, device_name)
    except FiscalError as exc:
        _keep_message(doc, str(exc))
        raise
    answer = _write_snapshot(doc, _document_totals(doc.name))
    _store(doc, "x_report", response, answer)
    return answer


def create_retail_report(shift):
    """Create and post the Retail Sales Report of the closed shift (ROZ-155)."""
    from beeone_app.retail.retail_report_service import create_retail_report as create

    return create(shift)


def _receipts_total(doctype, shift, kind, statuses=("fiscalized",)):
    """Sum of the payments of the shift documents in the statuses (`fiscalized`) for the payment kind."""
    parent, child = f"`tab{doctype}`", f"`tab{doctype} Payment`"
    rows = frappe.db.sql(
        f"select coalesce(sum(p.amount), 0) from {parent} d join {child} p on p.parent = d.name "
        "where d.shift = %s and d.receipt_status in %s and d.docstatus < 2 and p.payment_kind = %s",
        (shift, tuple(statuses), kind),
    )
    return flt(rows[0][0])


def _z_difference(doc):
    """Z-report minus the shift documents (sales minus returns), cash and card apart.

    A receipt returned in full gets «Повернено» (`returned`): its sale is still in the Z-report
    (docs/роздріб/зміна.md «Продано готівкою … Кількість повернень», Перевірки).
    """
    result = {}
    for kind in ("cash", "card"):
        in_system = _receipts_total("POS Receipt", doc.name, kind, SOLD_STATUSES) - _receipts_total("POS Return", doc.name, kind)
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
        answer = device.close_shift()
    except FiscalOffline:
        _keep_message(doc, _(OFFLINE))
        frappe.throw(_(OFFLINE))
    except FiscalError as exc:
        _close_error(doc, strip_secrets(str(exc), device_name))
    if isinstance(answer, ClientTask):
        # the shift stays `closing` (as without connection) until the cash program confirms the Z-report
        task = _issue(answer, device_name, doc, shift=doc.name, counted_cash=flt(counted_cash))
        return {"name": doc.name, "shift_state": doc.shift_state, "task": task}

    answer = answer or {}
    for key in MONEY_KEYS:
        doc.set(key, flt(from_minor(answer.get(key) or 0)))
    for key in COUNT_KEYS:
        doc.set(key, int(answer.get(key) or 0))
    return _finish_close(doc, answer.get("z_report_no"), counted_cash)


def _close_error(doc, message):
    doc.provider_message = message
    shift_states.set_state(doc, "close_error")
    frappe.db.commit()
    raise FiscalError(message) from None


def _finish_close(doc, z_report_no, counted_cash):
    """The Z totals are in the document: closed, compared with the receipts, the retail report."""
    doc.z_report_no = z_report_no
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


@frappe.whitelist()
def confirm_close_shift(shift, response):
    """The result of `close_shift` of MG: the Z-report is printed, the shift is closed with the totals of its documents.

    The number of the Z-report: the program reads `currZ` of the device after it, the next daily report (`z` − 1).
    A refusal of the device leaves `close_error` like a provider error. A repeated confirmation changes nothing.
    """
    response = _response(response)
    doc = frappe.get_doc(DOCTYPE, shift)
    doc.check_permission("write")
    frappe.db.get_value(DOCTYPE, doc.name, "name", for_update=True)
    done = _accepted("close_shift", response, DOCTYPE, doc.name)
    if done:
        return done
    shift_states.check_close_right(doc)
    if doc.shift_state != "closing":
        frappe.throw(_(NOT_CLOSING))
    device_name = _register_device(doc.pos_register)
    task = _task_of(doc, "close_shift", response, device_name)
    try:
        _check(task, response, device_name)
    except FiscalError as exc:
        _close_error(doc, str(exc))
    for key, value in _document_totals(doc.name).items():
        doc.set(key, value)
    z = response.get("z")
    z_report_no = str(z - 1) if isinstance(z, int) and not isinstance(z, bool) and z > 1 else None
    answer = _finish_close(doc, z_report_no, task["counted_cash"])
    _store(doc, "close_shift", response, answer)
    return answer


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
