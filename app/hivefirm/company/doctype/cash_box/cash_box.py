# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Cash Box (Каси) catalog (KOM-007)."""

import frappe
from frappe import _
from hivefirm.company.settings import get_setting, is_enabled
from hivefirm.company.utils import has_cash_movements, next_code
from hivefirm.core.catalog import HiveFirmCatalog


class CashBox(HiveFirmCatalog):
    def onload(self):
        self.set_onload("use_multiple_organizations", bool(is_enabled("use_multiple_organizations")))
        self.set_onload("use_multi_currency", bool(is_enabled("use_multi_currency")))
        self.set_onload("use_payroll", bool(is_enabled("use_payroll")))
        self.set_onload("has_movements", bool(self.name) and has_cash_movements("cash", self.name))

    def before_validate(self):
        """Hidden organization / currency are filled with the only organization / the accounting currency."""
        if not self.organization:
            from hivefirm.company.doctype.cash_box.cash_box_form import single_organization

            self.organization = single_organization()
        if not self.currency:
            self.currency = get_setting("accounting_currency") or None

    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code

    def validate(self):
        # Before the base class, so the specific message wins over its generic one.
        self._check_code()
        self._check_required()
        self._check_title()
        self._check_movements()
        self._check_currency()
        self._check_cashier()
        self._check_cash_limit()
        super().validate()

    def _check_code(self):
        if self.code and frappe.db.exists(self.doctype, {"code": self.code, "name": ["!=", self.name]}):
            frappe.throw(_("Код „{0}“ уже використовується").format(self.code))

    def _check_required(self):
        self.title = (self.title or "").strip()
        for field, label in (("title", "Найменування"), ("organization", "Організація"), ("currency", "Валюта")):
            if not self.get(field):
                frappe.throw(_("Не заповнено поле „{0}“").format(label), frappe.MandatoryError)

    def _check_title(self):
        if self.deletion_mark:
            return
        filters = {
            "title": self.title,
            "organization": self.organization,
            "deletion_mark": 0,
            "name": ["!=", self.name],
        }
        if frappe.db.exists(self.doctype, filters):
            organization = frappe.db.get_value("Organization", self.organization, "title") or self.organization
            frappe.throw(_("Каса „{0}“ уже існує в організації „{1}“").format(self.title, organization))

    def _check_movements(self):
        if self.is_new() or not has_cash_movements("cash", self.name):
            return
        stored = frappe.db.get_value(self.doctype, self.name, ["organization", "currency"], as_dict=True)
        if not stored:
            return
        if stored.organization != self.organization:
            frappe.throw(_("Організацію каси не можна змінити: за нею є рухи грошей"))
        if stored.currency != self.currency:
            frappe.throw(_("Валюту каси не можна змінити: за нею є рухи грошей"))

    def _check_currency(self):
        if is_enabled("use_multi_currency"):
            return
        accounting = get_setting("accounting_currency")
        if accounting and self.currency != accounting:
            frappe.throw(_("Облік у валютах вимкнено: валюта каси має бути {0}").format(accounting))

    def _check_cashier(self):
        if not self.cashier:
            return
        employee = frappe.db.get_value("Employee", self.cashier, ["organization", "title"], as_dict=True)
        if employee and employee.organization != self.organization:
            organization = frappe.db.get_value("Organization", self.organization, "title") or self.organization
            frappe.throw(
                _("Співробітник „{0}“ не належить організації „{1}“").format(employee.title or self.cashier, organization)
            )

    def _check_cash_limit(self):
        if (self.cash_limit or 0) < 0:
            frappe.throw(_("Ліміт каси не може бути від'ємним"))

    def validate_higher_perm_levels(self):
        """A change of deletion_mark by a user without permlevel 1 write access is a permission error."""
        if (
            not self.flags.ignore_permissions
            and not frappe.flags.in_install
            and frappe.session.user != "Administrator"
            and 1 not in self.get_permlevel_access("write")
        ):
            current = int(self.get("deletion_mark") or 0)
            stored = 0 if self.is_new() else int(frappe.db.get_value(self.doctype, self.name, "deletion_mark") or 0)
            if current != stored:
                frappe.throw(_("Not permitted to change Deletion Mark"), frappe.PermissionError)
        super().validate_higher_perm_levels()
