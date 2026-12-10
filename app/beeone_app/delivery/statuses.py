# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The statuses of the waybills: polling by the schedule, the map of the codes, the transitions (docs/доставка/експрес-накладна.md,
А5 and «Відповідність статусів НП»). The state is decided by the CODE of the status, never by its text; an unknown code
changes nothing, is written to the chronology and reported once."""

import frappe
from frappe import _
from frappe.utils import add_days, flt, get_datetime, getdate, now_datetime, nowdate

from beeone_app.delivery import constants as k
from beeone_app.delivery.providers import ERR_KEY, ProviderError, get_provider
from beeone_app.delivery.notify import notify, notify_admins
from beeone_app.delivery.waybill import add_event, _save


def _polled(names=None, setting=None):
    filters = {"state": ["in", list(k.POLLED)], "docstatus": ["<", 2], "number": ["is", "set"]}
    if names is not None:
        filters["name"] = ["in", list(names)]
    if setting:
        filters["setting"] = setting
    rows = frappe.get_all(k.WAYBILL, filters=filters, fields=["name", "setting", "state", "last_status_at", "creation", "arrived_at"], limit_page_length=0)
    horizon = add_days(nowdate(), -k.FINAL_POLL_DAYS)
    return [r for r in rows if r.state in (k.CREATED, k.IN_TRANSIT, k.ARRIVED) or getdate(r.last_status_at or r.creation) >= getdate(horizon)]


def refresh(names=None, setting=None, only_arrived_stuck=False):
    """А5: asks the service for the statuses (up to 100 numbers a request). Returns {"ok", "checked", "changed", "message"}."""
    rows = _polled(names, setting)
    if only_arrived_stuck:
        limit = add_days(nowdate(), -k.LIMITS["recheck_arrived_days"])
        rows = [r for r in rows if r.state == k.ARRIVED and r.arrived_at and getdate(r.arrived_at) <= getdate(limit)]
    by_setting = {}
    for row in rows:
        by_setting.setdefault(row.setting, []).append(row.name)
    checked = changed = 0
    message = None
    for name, waybills in by_setting.items():
        setting_doc = frappe.get_doc(k.SETTING, name)
        if setting_doc.disabled:
            continue
        try:
            provider = get_provider(setting_doc)
        except ProviderError as exc:
            message = exc.text
            continue
        for start in range(0, len(waybills), k.LIMITS["statuses_batch"]):
            batch = [frappe.get_doc(k.WAYBILL, n) for n in waybills[start:start + k.LIMITS["statuses_batch"]]]
            try:
                answers = provider.statuses([{"number": w.number, "phone": setting_doc.sender_phone} for w in batch])
            except ProviderError as exc:
                message = exc.text
                if exc.text == ERR_KEY:
                    # an authorisation error stops the polling of this setting and tells the administrators
                    frappe.db.set_value(k.SETTING, name, "poll_statuses", 0, update_modified=False)
                    notify_admins(_("Служба доставки: опитування статусів зупинено"), exc.text)
                break
            by_number = {a["number"]: a for a in answers}
            for waybill in batch:
                answer = by_number.get(waybill.number)
                if not answer:
                    continue
                checked += 1
                changed += 1 if apply_status(waybill, answer) else 0
        frappe.db.set_value(k.SETTING, name, "statuses_synced_at", now_datetime(), update_modified=False)
    return {"ok": message is None, "checked": checked, "changed": changed, "message": message}


def _unknown_once(code, text):
    known = (frappe.db.get_value(k.PROVIDER, k.PROVIDER_NP, "unknown_codes") or "").split()
    if code not in known:
        frappe.db.set_value(k.PROVIDER, k.PROVIDER_NP, "unknown_codes", " ".join([*known, code]), update_modified=False)
        notify_admins(_("Служба доставки: невідомий статус {0}").format(code), text)


def apply_status(doc, answer):
    """Applies one answer of the service to a waybill. Returns True when the state or the status changed."""
    code = str(answer.get("code"))
    text = (answer.get("text") or "")[:250]
    if code not in k.STATUS_MAP:
        add_event(doc, "status", _("Невідомий статус НП {0}: {1}").format(code, text), code)
        _save(doc)
        _unknown_once(code, text)
        return False
    same = doc.provider_status_code == code and doc.provider_status_text == text
    doc.provider_status_code, doc.provider_status_text, doc.last_status_at = code, text, now_datetime()
    if answer.get("document_cost"):
        doc.actual_cost = flt(answer["document_cost"])
    if answer.get("scheduled_delivery_date") and (code == "112" or not doc.scheduled_delivery_date):
        doc.scheduled_delivery_date = answer["scheduled_delivery_date"]
    if code == "3":
        add_event(doc, "error", _("НП не знаходить ЕН {0}").format(doc.number), code)
        _save(doc)
        return False
    if code == "111":
        doc.delivery_attempt_failed = 1
    target = k.STATUS_MAP[code]
    previous = doc.state
    if target and target != doc.state:
        if target not in k.TRANSITIONS.get(doc.state, ()):
            add_event(doc, "status", _("Проігноровано застарілий статус {0}").format(code), code)
            _save(doc)
            return False
        _move(doc, target, answer)
    elif not same:
        add_event(doc, "status", text, code)
    _save(doc)
    if doc.state != previous:
        _after_change(doc, previous, code)
        return True
    return not same


def _move(doc, target, answer):
    doc.state = target
    now = now_datetime()
    if target == k.ARRIVED:
        doc.arrived_at = now
    elif target == k.RECEIVED:
        doc.received_at = get_datetime(answer.get("recipient_datetime")) if answer.get("recipient_datetime") else now
    add_event(doc, "status", f"{answer.get('text') or ''}"[:250], doc.provider_status_code)


def _after_change(doc, previous, code):
    from beeone_app.delivery import orders, registry

    orders.refresh_for_waybill(doc, previous)
    if doc.state == k.IN_TRANSIT and code in ("4", "41"):
        registry.after_in_transit(doc)
    if doc.state == k.CANCELLED and doc.registry:
        frappe.db.set_value(k.WAYBILL, doc.name, "registry", None, update_modified=False)
        registry.recount(doc.registry)
    if doc.state in (k.REFUSED, k.RETURNED):
        users = [u for u in (_responsible_user(doc),) if u]
        notify(users or _fallback_users(), _("ЕН {0}: {1}").format(doc.number, _("відмова одержувача") if doc.state == k.REFUSED else _("повернення")),
               _("Створіть повернення від покупця на основі ЕН"), k.WAYBILL, doc.name)
    if doc.state == k.RECEIVED:
        from beeone_app.delivery import settlement

        settlement.post_received(doc)


def _responsible_user(doc):
    if not doc.responsible:
        return None
    return frappe.db.get_value("Employee", doc.responsible, "user") if frappe.get_meta("Employee").has_field("user") else None


def _fallback_users():
    from beeone_app.delivery.notify import ADMIN_ROLES, _users_with

    return _users_with(ADMIN_ROLES)


# ---------------------------------------------------------------- the schedule
def poll_all():
    """Every 30 minutes 07:00–22:00 and every 2 hours at night (the cron of the platform runs it every 30 minutes; at night
    only the even hours run)."""
    hour = now_datetime().hour
    if not (7 <= hour < 22) and (hour % 2 or now_datetime().minute >= 30):
        return
    for name in frappe.get_all(k.SETTING, filters={"disabled": 0, "poll_statuses": 1}, pluck="name"):
        try:
            refresh(setting=name)
        except Exception:
            frappe.log_error(title="Delivery statuses polling: " + name)


@frappe.whitelist()
def refresh_selected(names=None, setting=None):
    names = frappe.parse_json(names) if isinstance(names, str) else names
    for name in names or []:
        frappe.has_permission(k.WAYBILL, "read", name, throw=True)
    return refresh(names or None, setting)
