# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Commands of «Розсилка»: «Сформувати» (А1), «Запланувати», «Надіслати» (А2), «Скасувати» (docs/crm/розсилка.md)."""

import json

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from beeone_app.counterparties import contact_info as ci
from beeone_app.crm.doctype.mailing_opt_out.mailing_opt_out import normalize

DOCTYPE = "Campaign Mailing"
OPTED_OUT = "Адреса у відмовах від розсилок"
CONTACT_TYPE = {"email": "email", "sms": "phone", "viber": "phone"}
OWNER_TYPE = {"Counterparty": "counterparty", "Contact Person": "contact_person", "Lead": "lead"}


def _opted_out(channel):
    return set(frappe.get_all("Mailing Opt Out", filters={"channel": channel}, pluck="address"))


def skip_opted_out(doc):
    """А1 step 4: a queued row with an address of the opt-out register stays in the list as «Пропущено»."""
    rows = [r for r in doc.get("recipients") or [] if r.recipient_state in (None, "", "queued")]
    if not rows:
        return
    refused = _opted_out(doc.channel)
    for row in rows:
        row.address = normalize(doc.channel, row.address)
        if row.address in refused:
            row.recipient_state = "skipped"
            row.error = _(OPTED_OUT)


def _address(doc, owner_type, owner):
    wanted = CONTACT_TYPE[doc.channel]
    for row in ci.get_contact_info(owner_type, owner):
        if row.get("type") == wanted and row.get("presentation"):
            return normalize(doc.channel, row.get("presentation"))
    return ""


def _targets(doc):
    """(recipient_doctype, recipient, counterparty) by the kind of the audience."""
    if doc.audience_kind == "segment":
        from beeone_app.counterparties.segments import prepare_for_use

        for name in prepare_for_use(doc.segment):
            yield "Counterparty", name, name
            if doc.include_contacts:
                for person in frappe.get_all("Contact Person", filters={"counterparty": name}, pluck="name"):
                    yield "Contact Person", person, name
    elif doc.audience_kind == "leads":
        try:
            filters = json.loads(doc.lead_filter)
        except (TypeError, ValueError):
            filters = {}
        filters = {k: v for k, v in (filters if isinstance(filters, dict) else {}).items() if k in ("stage", "source", "responsible", "status")}
        for lead in frappe.get_all("Lead", filters=filters, pluck="name"):
            yield "Lead", lead, None


def build_recipients(doc):
    """А1: segment / leads → rows with an address of the channel, without duplicates; «manual» keeps the rows."""
    if doc.audience_kind != "manual":
        rows, seen = [], set()
        for kind, name, counterparty in _targets(doc):
            address = _address(doc, OWNER_TYPE[kind], name)
            if not address or address in seen:
                continue
            seen.add(address)
            rows.append({"recipient_doctype": kind, "recipient": name, "counterparty": counterparty, "address": address, "recipient_state": "queued"})
        doc.set("recipients", rows)
    skip_opted_out(doc)


def _load(mailing, *states):
    doc = frappe.get_doc(DOCTYPE, mailing)
    doc.check_permission("write")
    if doc.state not in states:
        frappe.throw(_("Команда недоступна у стані розсилки"))
    return doc


@frappe.whitelist()
def build(mailing):
    doc = _load(mailing, "draft")
    build_recipients(doc)
    doc.save()
    return {"total": doc.total_count, "skipped": doc.skipped_count}


def _check_ready(doc):
    if not [r for r in doc.get("recipients") or [] if r.recipient_state == "queued"]:
        frappe.throw(_("У розсилці немає адресатів"))


@frappe.whitelist()
def schedule(mailing):
    doc = _load(mailing, "draft")
    if not doc.send_at:
        frappe.throw(_("Вкажіть час відправки"))
    _check_ready(doc)
    doc.state = "scheduled"
    doc.save()
    return doc.state


@frappe.whitelist()
def cancel(mailing):
    doc = _load(mailing, "draft", "scheduled", "sending")
    doc.state = "draft" if doc.state == "scheduled" else "cancelled"
    doc.save()
    return doc.state


def _deliver(doc, row, setting):
    """One message: e-mail through the platform mail queue, a gateway channel only in the test mode."""
    if doc.channel == "email":
        frappe.sendmail(recipients=[row.address], subject=doc.subject, message=doc.body_html)
        return "sent", None
    if setting.test_mode:
        return "sent", None
    raise RuntimeError(_("Шлюз каналу не підключено"))


@frappe.whitelist()
def send(mailing):
    """А2: row results are written to the table; a gateway error marks the row and the rest goes on."""
    doc = _load(mailing, "draft", "scheduled")
    _check_ready(doc)
    setting = frappe.get_doc("Mailing Channel Setting", doc.channel_setting)
    doc.state = "sending"
    for row in doc.recipients:
        if row.recipient_state != "queued":
            continue
        try:
            row.recipient_state, row.error = _deliver(doc, row, setting)
            row.sent_at = now_datetime()
        except Exception as exc:  # a failed row does not stop the others
            row.recipient_state, row.error = "failed", str(exc)[:500]
    failed = any(r.recipient_state == "failed" for r in doc.recipients)
    doc.state = "partial" if failed else "sent"
    doc.flags.sending = True
    doc.save()
    return doc.state
