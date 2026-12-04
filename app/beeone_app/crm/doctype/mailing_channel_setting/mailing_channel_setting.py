# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for DocType Mailing Channel Setting (CRM-009)."""

import ipaddress
import re
from urllib.parse import urlparse

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

from beeone_app.core.catalog import HiveFirmCatalog

CHANNELS = ("email", "sms", "viber")
GATEWAY_CHANNELS = ("sms", "viber")
SMS_SENDER_RE = re.compile(r"^[A-Za-z0-9 ._-]{1,11}$")


def _fail(msg):
    if frappe:
        frappe.throw(msg, frappe.ValidationError, title=_("Mailing Channel Setting"))
    raise ValueError(msg)


class MailingChannelSetting(HiveFirmCatalog):
    """DocType Mailing Channel Setting — канали розсилок (e-mail, SMS, Viber)."""

    def autoname(self):
        self.assign_code()
        self.name = self.code

    def before_insert(self):
        self.assign_code()

    def validate(self):
        super().validate()
        self.assign_code()
        self.fill_title()
        self.clear_foreign_fields()
        self.validate_unique_title()
        self.validate_channel_credentials()
        self.validate_email_account()
        self.validate_api_url()
        self.validate_default_sender()
        self.validate_batch()
        self.validate_window()
        self.validate_unit_cost()
        self.validate_immutable_when_used()

    def assign_code(self):
        if self.code:
            return
        if not frappe:
            self.code = "000000001"
            return
        rows = frappe.get_all(
            "Mailing Channel Setting",
            filters={"code": ["is", "set"]},
            fields=["code"],
            order_by="code desc",
            limit_page_length=50,
        )
        max_num = max((int(r.code) for r in rows if str(r.code).isdigit()), default=0)
        self.code = f"{max_num + 1:09d}"

    def fill_title(self):
        if not (self.get("title") or "").strip() and self.get("channel") and self.get("organization"):
            self.title = f"{self.channel} {self.organization}"[:100]

    def clear_foreign_fields(self):
        """Fields of the other channel kind are cleared (docs: «чужі значення очищуються»)."""
        if self.channel == "email":
            for fn in ("gateway_provider", "api_key", "api_url", "default_sender", "window_from", "window_to"):
                self.set(fn, None)
        elif self.channel in GATEWAY_CHANNELS:
            self.email_account = None

    def validate_unique_title(self):
        title = (self.get("title") or "").strip()
        if not title:
            _fail(_("Не заповнено поле „Найменування“"))
        self.title = title
        if not frappe:
            return
        existing = frappe.db.exists(
            "Mailing Channel Setting",
            {
                "title": title,
                "organization": self.organization,
                "name": ["!=", self.name or ""],
                "deletion_mark": 0,
            },
        )
        if existing and not self.deletion_mark:
            _fail(_("Налаштування „{0}“ уже існує").format(title))

    def validate_channel_credentials(self):
        if self.channel not in CHANNELS:
            _fail(_("Неприпустимий канал: {0}").format(self.channel))
        if self.channel in GATEWAY_CHANNELS:
            if not (self.get("gateway_provider") or "").strip():
                _fail(_("Не заповнено поле „Постачальник шлюзу“"))
            if not self.get("default_sender"):
                _fail(_("Не заповнено поле „Відправник за замовчуванням“"))
            if not self.has_api_key():
                _fail(_("Не заповнено поле „Ключ / токен API“"))

    def has_api_key(self):
        if self.get("api_key"):
            return True
        if not frappe or self.is_new():
            return False
        try:
            return bool(self.get_password("api_key", raise_exception=False))
        except Exception:
            return False

    def validate_email_account(self):
        if self.channel != "email":
            return
        if not self.get("email_account"):
            _fail(_("Не заповнено поле „Поштовий акаунт платформи“"))
        if not frappe:
            return
        row = frappe.db.get_value(
            "Email Account", self.email_account, ["enable_outgoing", "awaiting_password"], as_dict=True
        )
        if not row or not row.enable_outgoing:
            _fail(_("Поштовий акаунт не налаштований на надсилання"))

    def validate_api_url(self):
        url = (self.get("api_url") or "").strip()
        if not url:
            return
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname:
            _fail(_("Адреса API має використовувати https"))
        host = parsed.hostname.lower()
        if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
            _fail(_("Адреса API не може вказувати на приватну мережу"))
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            return
        if not ip.is_global:
            _fail(_("Адреса API не може вказувати на приватну мережу"))

    def validate_default_sender(self):
        sender = (self.get("default_sender") or "").strip()
        if self.channel == "sms" and sender and not SMS_SENDER_RE.match(sender):
            _fail(_("Відправник SMS — не більше 11 латинських символів"))

    def validate_batch(self):
        size, pause = self.get("batch_size"), self.get("batch_pause")
        if size is None or not 1 <= int(size) <= 1000:
            _fail(_("Розмір пакета має бути від 1 до 1000"))
        if pause is None or not 0 <= int(pause) <= 3600:
            _fail(_("Пауза між пакетами має бути від 0 до 3600 с"))

    def validate_window(self):
        a, b = self.get("window_from"), self.get("window_to")
        if a and b and str(a) >= str(b):
            _fail(_("Початок дозволеного часу має бути раніше за кінець"))

    def validate_unit_cost(self):
        if self.get("unit_cost") is not None and float(self.unit_cost) < 0:
            _fail(_("Тариф не може бути від'ємним"))

    def _mailing_usage_filters(self):
        """Mailing documents referencing this setting; None while Mailing has no such link yet."""
        if not frappe or not frappe.db.table_exists("Mailing"):
            return None
        if not frappe.get_meta("Mailing").has_field("channel_setting"):
            return None
        return {"channel_setting": self.name}

    def validate_immutable_when_used(self):
        if not frappe or self.is_new():
            return
        filters = self._mailing_usage_filters()
        if not filters or not frappe.db.exists("Mailing", filters):
            return
        before = self.get_doc_before_save()
        if not before:
            return
        if before.organization != self.organization:
            _fail(_("Організацію не можна змінити: є розсилки з цим налаштуванням"))
        if before.channel != self.channel:
            _fail(_("Канал не можна змінити: є розсилки з цим налаштуванням"))
        if self.disabled and not before.disabled:
            planned = frappe.db.exists("Mailing", {**filters, "state": ["in", ["planned", "scheduled"]]}) \
                if frappe.get_meta("Mailing").has_field("state") else None
            if planned:
                _fail(_("Не можна відключити: є заплановані розсилки з цим налаштуванням"))

    def on_trash(self):
        if hasattr(super(), "on_trash"):
            super().on_trash()
        filters = self._mailing_usage_filters()
        if filters and frappe.db.exists("Mailing", filters):
            _fail(_("Налаштування „{0}“ використовується").format(self.title))
