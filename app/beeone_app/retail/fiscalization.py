# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""POS Receipt fiscalization (ROZ-080, А4): payload, `sell` of the provider, status and posting.

Single source of truth: docs/роздріб/чек.md (Алгоритми › А4. Фіскалізація).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.beeone.providers.fiscal import FiscalError, FiscalOffline
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

from beeone_app.retail import receipt_states
from beeone_app.retail.fiscal.mapping import (
    local_fiscal_code,
    to_minor,
    to_thousandths,
    vat_group,
)
from beeone_app.retail.fiscal.mg_helpmicro import ClientTask
from beeone_app.retail.fiscal.registry import resolve_device
from beeone_app.retail.fiscal.secrets import strip_secrets

DOCTYPE = "POS Receipt"
FISCALIZABLE = ("draft", "awaiting_payment", "fiscal_error")
EMAIL_PROVIDERS = ("checkbox", "vchasno_kasa")
NOT_VAT_KINDS = ("exempt", "not_object")

NOT_FISCALIZABLE = "Фіскалізувати можна лише чернетку, чек в очікуванні оплати або з помилкою фіскалізації"
NO_DEVICE = "Для каси „{0}“ не вказано фіскальний пристрій"
OFFLINE = "Немає зв'язку з сервером ПРРО"
OFFLINE_TOO_LONG = "Офлайн-режим триває понад {0} год: з'єднайтеся з провайдером"
EMAIL_FAILED = "Чек фіскалізовано, але лист із чеком не надіслано: {0}"


def _vat_group(vat_rate) -> str:
    if not vat_rate:
        return vat_group(None)
    kind, rate = frappe.db.get_value("VAT Rate", vat_rate, ["vat_kind", "rate"])
    return vat_group(None) if kind in NOT_VAT_KINDS else vat_group(rate)


def _half_up(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def build_payload(doc) -> dict:
    """The `receipt` payload of `sell`: money in kopecks, quantity in thousandths.

    Invariant per row: round(price × quantity / 1000) − discount == amount (kopecks); when the stored
    discount does not satisfy it (a price with a fraction of a kopeck), the discount is taken from the invariant.
    """
    goods = []
    for row in doc.get("inventory") or []:
        item_code, item_name = frappe.db.get_value(
            "Item", row.item, ["item_code", "item_name"]
        ) or (row.item, row.item)
        quantity = to_thousandths(row.qty)
        price = to_minor(row.price)
        discount = to_minor(row.discount_amount)
        amount = to_minor(row.amount)
        gross = _half_up(Decimal(price) * quantity / 1000)
        if gross - discount != amount:
            discount = gross - amount
        goods.append(
            {
                "code": item_code,
                "name": item_name,
                "quantity": quantity,
                "price": price,
                "discount": discount,
                "vat_group": _vat_group(row.vat_rate),
            }
        )
    paid = {"cash": 0, "card": 0}
    for row in doc.get("payments") or []:
        if row.payment_kind in paid:
            paid[row.payment_kind] += to_minor(row.amount)
    return {
        "id": doc.receipt_uid,
        "goods": goods,
        "payments": paid,
        "total": to_minor(doc.document_amount),
        "created_at": now_datetime().isoformat(),
    }


def _device_setting(doc):
    device = frappe.db.get_value("POS Register", doc.pos_register, "fiscal_device")
    if not device:
        frappe.throw(_(NO_DEVICE).format(doc.pos_register))
    return device


def _next_offline_number(doc, shift) -> int:
    return (
        cint(
            frappe.db.count(
                DOCTYPE,
                {"shift": shift, "fiscal_mode": "offline", "name": ["!=", doc.name]},
            )
        )
        + 1
    )


def _set_status(doc, status):
    doc.receipt_status = status
    doc.flags.receipt_status_command = True


def _apply_fiscal_answer(doc, code, moment, qr, mode, status):
    doc.fiscal_code = code
    doc.fiscal_datetime = moment
    doc.fiscal_qr = qr
    doc.fiscal_mode = mode
    doc.provider_message = None
    doc.posting_date = moment.date()
    doc.posting_time = moment.time().replace(microsecond=0)
    receipt_states.check_transition(doc, status)
    _set_status(doc, status)
    doc.save()
    doc.submit()


def _fail(doc, message):
    """`fiscal_error`: the message goes to the document (not posted) and to the cashier."""
    receipt_states.check_transition(doc, "fiscal_error")
    _set_status(doc, "fiscal_error")
    doc.provider_message = message
    doc.save()
    frappe.msgprint(message, indicator="red")
    return _result(doc)


def _log(doc, event, setting=None, level="info", message=None, started=None, session_id=None, **data):
    """An event of the groups «Фіскалізація» / «Документи» of the cash journal (ROZ-304), with its duration."""
    from math import ceil
    from time import monotonic

    from beeone_app.retail.pos_log import log_event

    log_event(
        event,
        level=level,
        message=message,
        data={"receipt_uid": doc.receipt_uid, **data},
        duration_ms=ceil((monotonic() - started) * 1000) if started else None,
        session_id=session_id,
        pos_register=doc.pos_register,
        shift=doc.shift,
        document_type=doc.doctype,
        document=doc.name,
        fiscal_device=setting,
    )


def _log_outcome(doc, setting, started, session_id, operation="sell"):
    """`fiscal.response` + `doc.post`, or `fiscal.error` with the text shown to the cashier."""
    if doc.receipt_status == "fiscal_error":
        _log(doc, "fiscal.error", setting, "error", doc.provider_message, started, session_id,
             operation=operation, shown=doc.provider_message)
        return
    _log(doc, "fiscal.response", setting, started=started, session_id=session_id, operation=operation,
         fiscal_code=doc.fiscal_code, fiscal_mode=doc.fiscal_mode, pending=doc.receipt_status == "offline_pending")
    _log(doc, "doc.post", setting, session_id=session_id, fiscal_code=doc.fiscal_code)


def _result(doc) -> dict:
    return {
        "name": doc.name,
        "receipt_status": doc.receipt_status,
        "fiscal_code": doc.fiscal_code,
        "fiscal_mode": doc.fiscal_mode,
        "provider_message": doc.provider_message,
    }


def _check_offline_limit(doc, setting):
    limit = frappe.db.get_value("Fiscal Device Setting", setting, "offline_limit_hours")
    started = doc._offline_started_at()
    if limit and started and now_datetime() > add_to_date(started, hours=limit):
        frappe.throw(_(OFFLINE_TOO_LONG).format(limit))


def _send_email(doc, device, setting):
    provider = frappe.db.get_value("Fiscal Device Setting", setting, "provider")
    if (
        not doc.receipt_email
        or provider not in EMAIL_PROVIDERS
        or not hasattr(device, "send_receipt_email")
    ):
        return
    try:
        device.send_receipt_email(doc.receipt_uid, doc.receipt_email)
    except (FiscalError, FiscalOffline) as exc:
        # the receipt is fiscalized already: a failed letter does not undo it
        frappe.msgprint(
            _(EMAIL_FAILED).format(strip_secrets(str(exc), setting)), indicator="orange"
        )


@frappe.whitelist()
def fiscalize(receipt, tax=None, pay=None, session_id=None):
    """«Фіскалізувати» / «Повторити» (А4): one method; a retry sends the same `receipt_uid`.

    A provider error or a missing connection is stored on the document (status `fiscal_error`) and returned,
    not raised, so that the state is kept; other documents are not touched.
    """
    from time import monotonic

    # a row lock serializes concurrent fiscalizations; a file lock (`doc.lock()`) would reject the saves below
    frappe.db.get_value(DOCTYPE, receipt, "name", for_update=True)
    doc = frappe.get_doc(DOCTYPE, receipt)
    doc.check_permission("write")
    if doc.docstatus != 0 or doc.receipt_status not in FISCALIZABLE:
        frappe.throw(_(NOT_FISCALIZABLE))
    setting = _device_setting(doc)
    retry = doc.receipt_status == "fiscal_error"

    # the checks of ROZ-078/079 run in the save; then the full payment and the posting checks before the provider call
    if doc.receipt_status != "awaiting_payment":
        receipt_states.set_status(doc, "awaiting_payment")
    else:
        doc.save()
    if not doc.get("inventory"):
        frappe.throw(_("Додайте товари до чека"))
    doc.check_payment_sum()
    doc.check_serials()
    doc.check_balances()

    device = resolve_device(setting)
    started = monotonic()
    try:
        payload = build_payload(doc)
        if device.name == "mg_helpmicro":
            # the device is behind the cash program: the same task on a retry (prepare logs it)
            return prepare(doc.name, tax=tax, pay=pay, session_id=session_id)
        if retry:
            _log(doc, "fiscal.retry", setting, session_id=session_id, operation="sell")
        _log(doc, "fiscal.request", setting, session_id=session_id, operation="sell", total=payload["total"],
             rows=len(payload["goods"]), provider=device.name)
        answer = device.sell(payload) or {}
        if isinstance(answer, ClientTask):
            return {**_result(doc), "task": answer.as_dict()}
    except FiscalOffline:
        _log(doc, "fiscal.offline", setting, "warning", started=started, session_id=session_id, operation="sell")
        result = _offline(doc, setting)
        _log_outcome(doc, setting, started, session_id)
        return result
    except FiscalError as exc:
        result = _fail(doc, strip_secrets(str(exc), setting))
        _log_outcome(doc, setting, started, session_id)
        return result

    moment = (
        get_datetime(answer.get("fiscal_datetime"))
        if answer.get("fiscal_datetime")
        else now_datetime()
    )
    # a provider with its own offline mode (the DPS offline session) gives the offline fiscal number at once
    offline = answer.get("fiscal_mode") == "offline"
    _apply_fiscal_answer(
        doc, answer.get("fiscal_code"), moment, answer.get("qr"),
        "offline" if offline else "online", "offline_pending" if offline else "fiscalized",
    )
    _log_outcome(doc, setting, started, session_id)
    if not offline:
        _send_email(doc, device, setting)
    return _result(doc)


def _offline(doc, setting):
    values = frappe.db.get_value(
        "Fiscal Device Setting", setting, ["allow_offline"], as_dict=True
    )
    if not values or not values.allow_offline:
        return _fail(doc, _(OFFLINE))
    _check_offline_limit(doc, setting)
    register_code = frappe.db.get_value("POS Register", doc.pos_register, "code")
    shift = doc.shift or frappe.db.get_value(
        "POS Shift", {"pos_register": doc.pos_register, "shift_state": "open"}, "name"
    )
    code = local_fiscal_code(register_code, shift, _next_offline_number(doc, shift))
    _apply_fiscal_answer(doc, code, now_datetime(), None, "offline", "offline_pending")
    return _result(doc)


def _send_offline_receipt(name, device, setting):
    """Repeat `sell` of one `offline_pending` receipt with the same `id` and `created_at`; the movements stay as posted."""
    doc = frappe.get_doc(DOCTYPE, name)
    doc.check_permission("write")
    payload = build_payload(doc)
    if doc.fiscal_datetime:
        payload["created_at"] = get_datetime(doc.fiscal_datetime).isoformat()
    try:
        answer = device.sell(payload) or {}
        if isinstance(answer, ClientTask):
            # MG is never sent through the server-side offline retry worker.
            return "failed"
    except FiscalError as exc:
        doc.provider_message = strip_secrets(str(exc), setting)
        doc.flags.ignore_validate_update_after_submit = True
        doc.save()
        return "failed"
    # the status goes through the command check; the receipt is submitted already, so only the fiscal fields are updated
    receipt_states.check_transition(doc, "fiscalized")
    _set_status(doc, "fiscalized")
    doc.fiscal_code = answer.get("fiscal_code")
    doc.fiscal_datetime = (
        get_datetime(answer.get("fiscal_datetime"))
        if answer.get("fiscal_datetime")
        else now_datetime()
    )
    doc.fiscal_qr = answer.get("qr")
    doc.provider_message = None
    doc.flags.ignore_validate_update_after_submit = True
    doc.save()
    return "sent"


@frappe.whitelist()
def send_offline_receipts(pos_register):
    """«Відправити офлайн-чеки» (А5): receipts `offline_pending` of the register, oldest first.

    `FiscalOffline` stops the pass (no connection; the rest stays); `FiscalError` on a receipt keeps it
    `offline_pending` with `provider_message` and the pass goes on. `fiscal_mode` stays `offline`.
    """
    setting = frappe.db.get_value("POS Register", pos_register, "fiscal_device")
    if not setting:
        frappe.throw(_(NO_DEVICE).format(pos_register))
    names = frappe.get_all(
        DOCTYPE,
        filters={
            "pos_register": pos_register,
            "receipt_status": "offline_pending",
            "docstatus": 1,
        },
        order_by="posting_date asc, posting_time asc, creation asc",
        pluck="name",
    )
    result = {"sent": 0, "failed": 0, "remaining": len(names)}
    if not names:
        return result
    device = resolve_device(setting)
    for name in names:
        try:
            outcome = _send_offline_receipt(name, device, setting)
        except FiscalOffline:
            break
        if outcome == "sent":
            result["sent"] += 1
            result["remaining"] -= 1
        else:
            result["failed"] += 1
    return result


def _mg_doc(receipt):
    frappe.db.get_value(DOCTYPE, receipt, "name", for_update=True)
    doc = frappe.get_doc(DOCTYPE, receipt)
    doc.check_permission("write")
    from beeone_app.retail.pos_log import _check_register

    _check_register(frappe.session.user, doc.pos_register, None)
    setting = _device_setting(doc)
    if (
        frappe.db.get_value("Fiscal Device Setting", setting, "provider")
        != "mg_helpmicro"
    ):
        frappe.throw(_("Для цього чека не налаштовано апарат MG"))
    return doc, setting


def _mg_payload(doc, tax, pay):
    payload = build_payload(doc)
    payload.pop("created_at", None)
    payload.update(
        {
            "document_number": doc.name,
            "cashier": doc.cashier,
            "Tax": tax,
            "Pay": pay,
            "organization": doc.organization,
            "pos_register": doc.pos_register,
            "shift": doc.shift,
            "payment_rows": [
                {
                    "payment_kind": p.payment_kind,
                    "amount_minor": to_minor(p.amount),
                    "rrn": p.rrn,
                    "auth_code": p.auth_code,
                    "card_mask": p.card_mask,
                }
                for p in doc.payments
            ],
        }
    )
    for item, row in zip(payload["goods"], doc.inventory, strict=True):
        item["barcode"] = row.barcode
        # Freeze the posting identity as well as the printed price/code: two
        # variants/batches can share a fiscal code but have different stock.
        item["posting"] = {
            field: row.get(field)
            for field in (
                "item",
                "item_variant",
                "batch",
                "uom",
                "conversion_factor",
                "vat_rate",
                "amount",
                "vat_amount",
                "total",
            )
        }
    payload["posting"] = {
        field: doc.get(field)
        for field in (
            "store",
            "warehouse",
            "currency",
            "counterparty",
            "contract",
            "price_type",
            "vat_taxation",
            "amount_includes_vat",
            "business_line",
            "acquiring_contract",
            "discount_card",
        )
    }
    payload["serial_numbers"] = [
        {field: row.get(field) for field in ("inventory_row", "serial_number")}
        for row in doc.serial_numbers
    ]
    return payload


def _mg_file(doc, suffix):
    return f"beeone-mg-{doc.receipt_uid}-{suffix}.json"


def _mg_safe_response(value, setting):
    from beeone_app.retail.pos_log import mask

    if isinstance(value, str):
        return strip_secrets(value, setting)
    if isinstance(value, dict):
        return mask(
            {
                strip_secrets(str(k), setting): _mg_safe_response(v, setting)
                for k, v in value.items()
            }
        )
    if isinstance(value, list):
        return [_mg_safe_response(v, setting) for v in value]
    return value


def _mg_read(doc, suffix):
    from beeone_app.retail.fiscal.mg_helpmicro import read_record

    return read_record(doc, _mg_file(doc, suffix))


def _mg_write(doc, suffix, value):
    from beeone_app.retail.fiscal.mg_helpmicro import write_record

    write_record(doc, _mg_file(doc, suffix), value)


@frappe.whitelist(methods=["POST"])
def prepare(receipt, tax=None, pay=None, session_id=None):
    """Prepare an immutable MG sale; never submit a receipt or contact the device.

    The browser supplies Tax/Pay snapshots read by its paired localhost agent.
    The server maps those tables, freezes the document and returns the complete
    task. Retrying prepare returns the same task; changed content is rejected.
    """
    from uuid import uuid4

    from beeone_app.retail.fiscal.mg_helpmicro import INVALID, checksum

    doc, setting = _mg_doc(receipt)
    if doc.docstatus or doc.receipt_status not in FISCALIZABLE:
        frappe.throw(_(NOT_FISCALIZABLE))
    tax = frappe.parse_json(tax) if isinstance(tax, str) else tax
    pay = frappe.parse_json(pay) if isinstance(pay, str) else pay
    previous = _mg_read(doc, "task")
    tax = previous["Tax"] if tax is None and previous else tax
    pay = previous["Pay"] if pay is None and previous else pay
    if (
        not isinstance(tax, list)
        or not isinstance(pay, list)
        or not all(isinstance(r, dict) for r in tax + pay)
    ):
        frappe.throw(_("Передайте таблиці Tax і Pay апарата MG"))
    if doc.receipt_status != "awaiting_payment":
        receipt_states.set_status(doc, "awaiting_payment")
    else:
        doc.save()
    if not doc.inventory:
        frappe.throw(_("Додайте товари до чека"))
    doc.check_payment_sum()
    doc.check_serials()
    doc.check_balances()
    payload = _mg_payload(doc, tax, pay)
    fingerprint = checksum(payload)
    if previous:
        if previous["fingerprint"] != fingerprint or previous["setting"] != setting:
            frappe.throw(
                _(
                    "Чек MG змінено після підготовки: спершу перевірте останній чек апарата"
                )
            )
        # the same task again: the cash program checks the last receipt of the device before sending it
        _log(doc, "fiscal.retry", setting, session_id=session_id, operation="sell", task_id=previous["task_id"])
        return {**_result(doc), "task": previous}
    device = resolve_device(setting)
    task = device.sell(payload)
    if not isinstance(task, ClientTask):
        frappe.throw(_(INVALID))
    task = task.as_dict()
    target = frappe.db.get_value(
        "Fiscal Device Setting",
        setting,
        [
            "fiscal_number",
            "serial_number",
            "device_address",
            "device_operator",
            "agent_id",
        ],
        as_dict=True,
    )
    task.update(
        {
            "task_id": str(uuid4()),
            "receipt": doc.name,
            "setting": setting,
            **target,
            "fingerprint": fingerprint,
            "Tax": tax,
            "Pay": pay,
            "payment_rows": payload["payment_rows"],
            "total": payload["total"],
            "document_number": doc.name,
            "cashier": doc.cashier,
        }
    )
    task["checksum"] = checksum(task)
    _mg_write(doc, "task", task)
    _log(doc, "fiscal.request", setting, session_id=session_id, operation="sell", total=task["total"],
         rows=len(payload["goods"]), provider="mg_helpmicro", task_id=task["task_id"])
    return {**_result(doc), "task": task}


@frappe.whitelist(methods=["POST"])
def accept(receipt, response, session_id=None):
    """Accept a completed MG sale under a row lock; repeat acceptance is a no-op.

    Authentication is the cashier's browser session, never the restricted agent
    key. Signed private attachments retain the task and accepted Tax/Pay/tape.
    """
    from beeone_app.retail.fiscal.mg_helpmicro import INVALID, checksum, parse_result
    from beeone_app.retail.pos_log import log_event

    doc, setting = _mg_doc(receipt)
    response = frappe.parse_json(response) if isinstance(response, str) else response
    task = _mg_read(doc, "task")
    if (
        not task
        or task["setting"] != setting
        or task["fiscal_number"]
        != frappe.db.get_value("Fiscal Device Setting", setting, "fiscal_number")
    ):
        frappe.throw(_(INVALID))
    accepted = _mg_read(doc, "result")
    digest = checksum(response)
    if accepted:
        if (
            accepted["response_checksum"] != digest
            or doc.docstatus != 1
            or doc.fiscal_code != accepted["fiscal_code"]
        ):
            frappe.throw(_(INVALID))
        return _result(doc)
    if doc.docstatus or doc.receipt_status not in FISCALIZABLE:
        frappe.throw(_(NOT_FISCALIZABLE))
    if checksum(_mg_payload(doc, task["Tax"], task["Pay"])) != task["fingerprint"]:
        frappe.throw(
            _("Чек MG змінено після підготовки: спершу перевірте останній чек апарата")
        )
    if doc.receipt_status == "fiscal_error":
        receipt_states.set_status(doc, "awaiting_payment")
    try:
        answer = parse_result(task, response)
    except FiscalError as exc:
        message = strip_secrets(str(exc), setting)
        log_event(
            "fiscal.error",
            level="error",
            message=message,
            data={
                "task_id": task["task_id"],
                "response": _mg_safe_response(response, setting),
            },
            pos_register=doc.pos_register,
            document_type=doc.doctype,
            document=doc.name,
            fiscal_device=setting,
            session_id=session_id,
        )
        return _fail(doc, message)
    # This attachment and submission commit atomically with the receipt.
    _mg_write(
        doc,
        "result",
        {
            "response_checksum": digest,
            "fiscal_code": answer["fiscal_code"],
            "task_id": task["task_id"],
            "response": _mg_safe_response(response, setting),
        },
    )
    _apply_fiscal_answer(
        doc,
        answer["fiscal_code"],
        answer["fiscal_datetime"],
        answer["qr"],
        "online",
        "fiscalized",
    )
    if answer["warning"]:
        doc.db_set("provider_message", answer["warning"])
        frappe.msgprint(answer["warning"], indicator="orange")
    _log_outcome(doc, setting, None, session_id)
    return _result(doc)
