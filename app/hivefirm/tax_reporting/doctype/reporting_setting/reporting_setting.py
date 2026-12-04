# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for Reporting Setting: electronic signature and DPS submission setup per organization (ZVT-003).

Single source of truth: docs/звітність/налаштування-подання.md.
Key upload / check commands, certificate-code matching and the test-base restrictions
(test provider, offline mode, sandbox) belong to later tasks.
"""

import re
from urllib.parse import urlparse

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import validate_email_address


class ReportingSetting(Document):
    def __setup__(self):
        # frappe.get_doc does not check rights by itself; the setting holds secrets, so reading is checked here
        if (
            self.name
            and not self.flags.ignore_permissions
            and not getattr(self, "_in_setup", False)
            and frappe.session.user != "Administrator"
        ):
            self._in_setup = True
            try:
                if not frappe.has_permission(self.doctype, "read", doc=self):
                    frappe.throw(_("No permission to read {0}").format(self.name), frappe.PermissionError)
            finally:
                self._in_setup = False

    def autoname(self):
        self.name = frappe.model.naming.make_autoname("ZP-.#####")
        self.code = self.name[:9]

    def validate(self):
        self.validate_organization()
        self.set_title()
        self.validate_tax_office_code()
        self.validate_sign_level()
        self.validate_api_url()
        self.validate_encryption()
        self.validate_contact_email()
        self.validate_signers()

    def validate_organization(self):
        if not self.organization:
            return
        if not self.is_new() and self.has_value_changed("organization"):
            frappe.throw(_("Організацію після першого запису змінити не можна"), frappe.ValidationError)
        existing = frappe.db.get_value(
            self.doctype, {"organization": self.organization, "name": ["!=", self.name or ""]}, "name"
        )
        if existing:
            title = frappe.db.get_value("Organization", self.organization, "title") or self.organization
            frappe.throw(
                _("Для організації „{0}“ налаштування подання вже існує").format(title), frappe.ValidationError
            )

    def set_title(self):
        if self.organization and (self.is_new() or not self.title):
            title = frappe.db.get_value("Organization", self.organization, "title") or self.organization
            self.title = f"Подання {title}"[:100]

    def validate_tax_office_code(self):
        if not re.fullmatch(r"[0-9]{4}", (self.tax_office_code or "").strip()):
            frappe.throw(_("Код контролюючого органу має містити 4 цифри"), frappe.ValidationError)
        self.tax_office_code = self.tax_office_code.strip()

    def validate_sign_level(self):
        if self.sign_level == "cades_t" and (self.ca_mode == "offline" or self.dps_environment == "sandbox"):
            frappe.throw(_("CAdES-T потребує онлайн-перевірки сертифіката"), frappe.ValidationError)

    def validate_api_url(self):
        url = (self.api_url or "").strip()
        if not url:
            if self.dps_environment == "staging":
                frappe.throw(_("Для тестового середовища ДПС вкажіть адресу API"), frappe.ValidationError)
            return
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not host.endswith(".gov.ua"):
            frappe.throw(
                _("Адреса API ДПС має бути https-адресою сервера державного домену (.gov.ua)"),
                frappe.ValidationError,
            )
        self.api_url = url

    def validate_encryption(self):
        if self.dps_encrypt and not (self.dps_certificate or "").strip():
            frappe.throw(_("Вкажіть сертифікат ДПС для шифрування"), frappe.ValidationError)

    def validate_contact_email(self):
        if self.contact_email:
            validate_email_address(self.contact_email, throw=True)

    def validate_signers(self):
        employees = set()
        for row in self.get("signers") or []:
            if row.employee in employees:
                frappe.throw(
                    _("Рядок {0}: співробітник {1} уже має роль підписанта").format(row.idx, row.employee),
                    frappe.ValidationError,
                )
            employees.add(row.employee)
            if not re.fullmatch(r"[0-9]{8}|[0-9]{10}", (row.certificate_code or "").strip()):
                frappe.throw(
                    _("Рядок {0}: код у сертифікаті має містити 8 або 10 цифр").format(row.idx),
                    frappe.ValidationError,
                )
