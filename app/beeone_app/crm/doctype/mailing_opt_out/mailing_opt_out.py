# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for DocType Mailing Opt Out (CRM-005)."""

import re

try:
    import frappe
    from frappe import _
    from frappe.model.document import Document
    from frappe.utils import get_datetime, now_datetime
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg
    get_datetime = lambda v: v
    now_datetime = lambda: None

    class Document:
        def __init__(self, d=None):
            if isinstance(d, dict):
                for k, v in d.items():
                    setattr(self, k, v)

        def get(self, key, default=None):
            return getattr(self, key, default)


ALLOWED_CHANNELS = ("email", "sms", "viber")
ALLOWED_SOURCES = ("unsubscribe_link", "stop_reply", "manual")


def normalize_phone(value):
    """`+380…` for a Ukrainian number typed as 0501234567, 380501234567 or +38 (050) 123-45-67; others keep `+` and digits."""
    text = str(value or "").strip()
    digits = re.sub(r"\D", "", text)
    if not digits:
        return text
    if len(digits) == 10 and digits.startswith("0"):
        digits = "38" + digits
    elif len(digits) == 9:
        digits = "380" + digits
    return "+" + digits


def normalize(channel, address):
    """Normalized address of the register: e-mail in lower case, phone as `+380…`."""
    addr = str(address or "").strip()
    return addr.lower() if channel == "email" else normalize_phone(addr)


class MailingOptOut(Document):
    """DocType Mailing Opt Out — регістр відмови від розсилок."""

    def autoname(self):
        if self.channel and self.address:
            self.normalize_address()
            self.name = f"{self.channel}-{self.address}"

    def before_insert(self):
        self.normalize_address()
        if not self.name and self.channel and self.address:
            self.name = f"{self.channel}-{self.address}"

    def validate(self):
        if hasattr(super(), "validate"):
            super().validate()
        self.validate_mandatory_fields()
        self.normalize_address()
        self.validate_channel()
        self.validate_source()
        self.validate_opted_out_at()
        self.validate_unique_entry()

    def validate_mandatory_fields(self):
        # Support legacy field channel_value / channel_type if present
        if not self.get("address") and self.get("channel_value"):
            self.address = self.get("channel_value")
        if not self.get("channel") and self.get("channel_type"):
            self.channel = self.get("channel_type")
        if not self.get("opted_out_at") and self.get("opt_out_date"):
            self.opted_out_at = self.get("opt_out_date")

        if not self.get("channel"):
            msg = _("Канал є обов'язковим")
            if frappe:
                frappe.throw(msg, title=_("Mailing Opt Out"))
            raise ValueError(msg)

        if not self.get("address"):
            msg = _("Адреса / номер є обов'язковими")
            if frappe:
                frappe.throw(msg, title=_("Mailing Opt Out"))
            raise ValueError(msg)

        if not self.get("opted_out_at") and frappe:
            self.opted_out_at = now_datetime()

        if not self.get("source"):
            self.source = "manual"

    def normalize_address(self):
        if not self.address:
            return
        addr = str(self.address).strip()
        if self.channel == "email":
            self.address = addr.lower()
        elif self.channel in ("sms", "viber"):
            self.address = normalize_phone(addr)

    def validate_channel(self):
        if self.channel not in ALLOWED_CHANNELS:
            msg = _("Неприпустимий канал: {0}").format(self.channel)
            if frappe:
                frappe.throw(msg, title=_("Mailing Opt Out"))
            raise ValueError(msg)

    def validate_source(self):
        if self.source not in ALLOWED_SOURCES:
            msg = _("Неприпустиме джерело відмови: {0}").format(self.source)
            if frappe:
                frappe.throw(msg, title=_("Mailing Opt Out"))
            raise ValueError(msg)

    def validate_opted_out_at(self):
        if self.opted_out_at and frappe:
            opted_dt = get_datetime(self.opted_out_at)
            now_dt = now_datetime()
            if opted_dt and now_dt and opted_dt > now_dt:
                msg = _("Дата не може бути в майбутньому")
                frappe.throw(msg, frappe.ValidationError, title=_("Mailing Opt Out"))

    def validate_unique_entry(self):
        if not frappe or not self.channel or not self.address:
            return
        is_new = self.is_new() if hasattr(self, "is_new") else not getattr(self, "__islocal", False)
        filters = {
            "channel": self.channel,
            "address": self.address,
        }
        if not is_new and self.name:
            filters["name"] = ["!=", self.name]
        existing = frappe.db.exists("Mailing Opt Out", filters)
        if existing:
            msg = _("Адресу {0} уже внесено до відмов").format(self.address)
            frappe.throw(msg, frappe.ValidationError, title=_("Mailing Opt Out"))

    def on_trash(self):
        if hasattr(super(), "on_trash"):
            super().on_trash()
        if not frappe:
            return
        roles = frappe.get_roles()
        if "Administrator" not in roles and "Адміністратор" not in roles and "Керівник" not in roles and "System Manager" not in roles:
            msg = _("Видалення запису дозволено лише з роллю «Керівник» або «Адміністратор»")
            frappe.throw(msg, frappe.PermissionError, title=_("Mailing Opt Out"))
