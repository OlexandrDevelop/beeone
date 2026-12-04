# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for DocType Campaign Mailing (CRM-010): the HiveFirm document «Розсилка».

Structure and write-time checks only; recipients building (А1) and sending (А2) are separate tasks.
"""

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime, now_datetime

LIMITS = {"sms": 670, "viber": 1000}
GATEWAY_CHANNELS = ("sms", "viber")
LOCKED_STATES = ("sending", "sent", "partial", "cancelled")
UNSUBSCRIBE = "{{ unsubscribe_url }}"
SCRIPT_RE = re.compile(r"<script\b.*?</script\s*>", re.I | re.S)


class CampaignMailing(Document):
    def autoname(self):
        from frappe.model.naming import make_autoname

        self.name = make_autoname("РЗ-.YYYY.-.#####")

    def before_insert(self):
        self.state = "draft"
        self.posting_date = frappe.utils.nowdate()
        self.posting_time = frappe.utils.nowtime()

    def validate(self):
        self.validate_not_sent()
        self.validate_title()
        self.validate_channel_setting()
        self.validate_audience()
        self.validate_message()
        if not self.flags.sending:
            self.validate_send_at()
        if self.state == "draft":
            from beeone_app.crm.mailing_service import skip_opted_out

            skip_opted_out(self)
        self.recount()

    def validate_not_sent(self):
        before = self.get_doc_before_save()
        if before and before.state in ("sent", "partial", "cancelled"):
            frappe.throw(_("Розсилка надіслана: зміни заборонені"))

    def validate_title(self):
        self.title = (self.title or "").strip()
        if not self.title:
            frappe.throw(_("Не заповнено поле „Назва розсилки“"))

    def validate_channel_setting(self):
        row = frappe.db.get_value(
            "Mailing Channel Setting",
            self.channel_setting,
            ["channel", "organization", "disabled"],
            as_dict=True,
        )
        if not row or row.channel != self.channel:
            frappe.throw(_("Канал „{0}“ не налаштовано").format(self.channel))
        if row.disabled:
            frappe.throw(_("Налаштування каналу відключено"))
        if row.organization != self.organization:
            frappe.throw(_("Організація не збігається з налаштуванням каналу"))

    def validate_audience(self):
        if self.audience_kind == "segment" and not self.segment:
            frappe.throw(_("Вкажіть сегмент"))
        if self.audience_kind == "leads" and not (self.lead_filter or "").strip():
            frappe.throw(_("Вкажіть відбір лідів"))

    def validate_message(self):
        if self.channel == "email":
            if not (self.subject or "").strip():
                frappe.throw(_("Вкажіть тему листа"))
            self.body_html = SCRIPT_RE.sub("", self.body_html or "")
            if not self.body_html.strip():
                frappe.throw(_("Вкажіть текст"))
            if UNSUBSCRIBE.replace(" ", "") not in self.body_html.replace(" ", ""):
                frappe.throw(_("Додайте посилання на відписку"))
            return
        if not (self.body_text or "").strip():
            frappe.throw(_("Вкажіть текст"))
        if not (self.sender_name or "").strip():
            frappe.throw(_("Не заповнено поле „Відправник“"))
        limit = LIMITS[self.channel]
        if len(self.body_text) > limit:
            frappe.throw(_("Текст перевищує ліміт {0}").format(limit))

    def validate_send_at(self):
        if not self.send_at:
            return
        if get_datetime(self.send_at) <= now_datetime():
            frappe.throw(_("Час відправки має бути в майбутньому"))
        if self.channel in GATEWAY_CHANNELS:
            window = frappe.db.get_value(
                "Mailing Channel Setting", self.channel_setting, ["window_from", "window_to"], as_dict=True
            )
            at = str(get_datetime(self.send_at).time())
            if window and window.window_from and window.window_to:
                if not (str(window.window_from) <= at <= str(window.window_to)):
                    frappe.throw(_("Надсилання поза дозволеним часом"))

    def recount(self):
        rows = self.get("recipients") or []
        self.total_count = len(rows)
        for key in ("sent", "delivered", "failed", "skipped"):
            self.set(f"{key}_count", sum(1 for r in rows if r.recipient_state == key))
