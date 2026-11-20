# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Receipt fiscalization (ROZ-080, А4): payload, `sell` of the provider, status and posting.

Single source of truth: docs/роздріб/чек.md (Алгоритми › А4. Фіскалізація).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.beeone.providers.fiscal import FiscalError, FiscalOffline
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

from hivefirm.retail import receipt_states
from hivefirm.retail.fiscal.mapping import local_fiscal_code, to_minor, to_thousandths, vat_group
from hivefirm.retail.fiscal.registry import resolve_device
from hivefirm.retail.fiscal.secrets import strip_secrets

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
        item_code, item_name = frappe.db.get_value("Item", row.item, ["item_code", "item_name"]) or (row.item, row.item)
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
    return cint(frappe.db.count(DOCTYPE, {"shift": shift, "fiscal_mode": "offline", "name": ["!=", doc.name]})) + 1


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
    if not doc.receipt_email or provider not in EMAIL_PROVIDERS or not hasattr(device, "send_receipt_email"):
        return
    try:
        device.send_receipt_email(doc.receipt_uid, doc.receipt_email)
    except (FiscalError, FiscalOffline) as exc:
        # the receipt is fiscalized already: a failed letter does not undo it
        frappe.msgprint(_(EMAIL_FAILED).format(strip_secrets(str(exc), setting)), indicator="orange")


@frappe.whitelist()
def fiscalize(receipt):
    """«Фіскалізувати» / «Повторити» (А4): one method; a retry sends the same `receipt_uid`.

    A provider error or a missing connection is stored on the document (status `fiscal_error`) and returned,
    not raised, so that the state is kept; other documents are not touched.
    """
    # a row lock serializes concurrent fiscalizations; a file lock (`doc.lock()`) would reject the saves below
    frappe.db.get_value(DOCTYPE, receipt, "name", for_update=True)
    doc = frappe.get_doc(DOCTYPE, receipt)
    doc.check_permission("write")
    if doc.docstatus != 0 or doc.receipt_status not in FISCALIZABLE:
        frappe.throw(_(NOT_FISCALIZABLE))
    setting = _device_setting(doc)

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
    try:
        payload = build_payload(doc)
        answer = device.sell(payload) or {}
    except FiscalOffline:
        return _offline(doc, setting)
    except FiscalError as exc:
        return _fail(doc, strip_secrets(str(exc), setting))

    moment = get_datetime(answer.get("fiscal_datetime")) if answer.get("fiscal_datetime") else now_datetime()
    _apply_fiscal_answer(doc, answer.get("fiscal_code"), moment, answer.get("qr"), "online", "fiscalized")
    _send_email(doc, device, setting)
    return _result(doc)


def _offline(doc, setting):
    values = frappe.db.get_value("Fiscal Device Setting", setting, ["allow_offline"], as_dict=True)
    if not values or not values.allow_offline:
        return _fail(doc, _(OFFLINE))
    _check_offline_limit(doc, setting)
    register_code = frappe.db.get_value("POS Register", doc.pos_register, "code")
    shift = doc.shift or frappe.db.get_value("POS Shift", {"pos_register": doc.pos_register, "shift_state": "open"}, "name")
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
    except FiscalError as exc:
        doc.provider_message = strip_secrets(str(exc), setting)
        doc.flags.ignore_validate_update_after_submit = True
        doc.save()
        return "failed"
    # the status goes through the command check; the receipt is submitted already, so only the fiscal fields are updated
    receipt_states.check_transition(doc, "fiscalized")
    _set_status(doc, "fiscalized")
    doc.fiscal_code = answer.get("fiscal_code")
    doc.fiscal_datetime = get_datetime(answer.get("fiscal_datetime")) if answer.get("fiscal_datetime") else now_datetime()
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
        filters={"pos_register": pos_register, "receipt_status": "offline_pending", "docstatus": 1},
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
