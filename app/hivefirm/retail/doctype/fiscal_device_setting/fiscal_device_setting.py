# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Fiscal Device Setting (ROZ-002): connection settings of a fiscal device / PRRO.

Single source of truth: docs/роздріб/фіскальні-пристрої.md.
Identity checks (title, fiscal number, provider, organization, test mode, deletion mark): ROZ-021.
Credential/address checks belong to ROZ-022.
"""

DIGITS_ONLY = re.compile(r"^[0-9]{1,10}$")
LETTERS_DIGITS_DASH = re.compile(r"^[0-9A-Za-zА-Яа-яІіЇїЄєҐґ-]{1,20}$")

import re

import frappe
from frappe import _
from hivefirm.company.utils import next_code
from frappe.utils.password import get_decrypted_password

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.retail.fiscal.secrets import PASSWORD_FIELDS


class FiscalDeviceSetting(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype, digits=9)
        self.name = self.code

    def validate(self):
        super().validate()
        # `disabled` is the docs identifier of the deletion mark: keep it as a mirror
        self.disabled = 1 if self.deletion_mark else 0
        self.check_title()
        self.check_fiscal_number()
        self.check_provider()
        self.check_locked_by_shifts()
        self.check_test_mode_with_open_shift()
        self.check_deletion_mark()
        self.keep_stored_secrets()

    def check_title(self):
        title = (self.title or "").strip()
        if not title:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        if self.deletion_mark:
            return
        duplicate = frappe.db.exists(
            "Fiscal Device Setting",
            {"title": title, "organization": self.organization, "deletion_mark": 0, "name": ["!=", self.name]},
        )
        if duplicate:
            frappe.throw(_("Фіскальний пристрій „{0}“ уже є").format(title))

    def check_fiscal_number(self):
        number = (self.fiscal_number or "").strip()
        if not number:
            return
        if frappe.db.exists("Fiscal Device Setting", {"fiscal_number": number, "name": ["!=", self.name]}):
            frappe.throw(_("Фіскальний номер {0} уже використовується").format(number))
        if self.provider == "dps_prro":
            if not DIGITS_ONLY.match(number):
                frappe.throw(_("Фіскальний номер має містити лише цифри (до 10)"))
        elif self.provider in ("checkbox", "vchasno_kasa", "emulator"):
            if not LETTERS_DIGITS_DASH.match(number):
                frappe.throw(_("Фіскальний номер містить недопустимі символи"))

    def check_provider(self):
        if self.provider == "emulator" and not frappe.conf.developer_mode:
            frappe.throw(_("Емулятор у робочій базі заборонений"))

    def _before(self):
        return None if self.is_new() else self.get_doc_before_save()

    def _shift_filters(self, **extra):
        registers = frappe.get_all("POS Register", filters={"fiscal_device": self.name}, pluck="name")
        if not registers:
            return None
        return {"pos_register": ["in", registers], **extra}

    def check_locked_by_shifts(self):
        before = self._before()
        if not before:
            return
        org_changed = before.organization != self.organization
        id_changed = before.provider != self.provider or (before.fiscal_number or "") != (self.fiscal_number or "")
        if not (org_changed or id_changed):
            return
        filters = self._shift_filters()
        if not filters or not frappe.db.exists("POS Shift", filters):
            return
        if org_changed:
            frappe.throw(_("Організація не змінюється: за пристроєм є зміни"))
        frappe.throw(_("Провайдер і фіскальний номер не змінюються: за пристроєм є зміни"))

    def check_test_mode_with_open_shift(self):
        before = self._before()
        if not before or int(before.test_mode or 0) == int(self.test_mode or 0):
            return
        filters = self._shift_filters(shift_state=["!=", "closed"])
        if filters and frappe.db.exists("POS Shift", filters):
            frappe.throw(_("Спершу закрийте зміну"))

    def check_deletion_mark(self):
        if not self.deletion_mark or self.is_new():
            return
        before = self._before()
        if before and before.deletion_mark:
            return
        register = frappe.db.get_value("POS Register", {"fiscal_device": self.name}, "title")
        if register:
            frappe.throw(_("Пристрій використовується касою РРО „{0}“").format(register))

    def keep_stored_secrets(self):
        """Empty input of a Password field keeps the stored value (ROZ-023).

        Frappe removes the stored value on an empty field; here an empty field means "not changed".
        The platform dummy value (asterisks) makes _save_passwords skip the field.
        """
        if self.is_new():
            return
        for fieldname in PASSWORD_FIELDS:
            if not self.get(fieldname) and get_decrypted_password(
                self.doctype, self.name, fieldname, raise_exception=False
            ):
                self.set(fieldname, "*****")

    def as_dict(self, *args, **kwargs):
        """Do not return fields removed by apply_fieldlevel_read_permissions (not even as None).

        Secrets must be absent from API responses for users without the permlevel read right.
        """
        data = super().as_dict(*args, **kwargs)
        for df in self.meta.fields:
            if df.permlevel and df.fieldname not in self.__dict__:
                data.pop(df.fieldname, None)
        return data
