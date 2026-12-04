# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Контролер DocType «Tax Kind» (BUH-007)."""

import re

import frappe
from frappe import _

from beeone_app.core.catalog import HiveFirmCatalog
# Register choices for API inserts as well as sessions that have booted forms.
from beeone_app.ledger.doctype.tax_kind import tax_kind_form  # noqa: F401

CODE_PATTERN = re.compile(r"^[a-z0-9_]+$")
BUDGET_CODE_PATTERN = re.compile(r"^[0-9]{8}$")


class TaxKind(HiveFirmCatalog):
    """DocType Tax Kind — довідник видів податків і зборів."""

    def validate(self):
        super().validate()
        self.validate_code()
        self.validate_unique_tax_name()
        self.validate_account_subconto()
        self.validate_budget_code()
        self.validate_predefined_account()

    def validate_code(self):
        code = self.get("code")
        if not code:
            return
        if not CODE_PATTERN.match(code):
            frappe.throw(_("Код може містити лише латинські малі літери, цифри і _"))
        existing = frappe.db.get_value("Tax Kind", {"code": code, "name": ("!=", self.name)}, "name")
        if existing:
            frappe.throw(_("Податок з кодом «{0}» уже існує").format(code), frappe.DuplicateEntryError)
        if not self.is_new() and self.get("is_predefined"):
            old = frappe.db.get_value("Tax Kind", self.name, "code")
            if old and old != code:
                frappe.throw(_("Cannot change code of predefined Tax Kind"), frappe.ValidationError)

    def validate_account_subconto(self):
        account = self.get("account")
        if not account or not frappe.db.exists("Ledger Account", account):
            return
        kinds = frappe.get_all(
            "Ledger Account Subconto",
            filters={"parent": account, "parenttype": "Ledger Account"},
            pluck="subconto_kind",
        )
        if "tax_kind" not in kinds:
            frappe.throw(_("На рахунку {0} немає субконто «Податки і збори»").format(account))

    def validate_budget_code(self):
        budget_code = self.get("budget_code")
        if budget_code and not BUDGET_CODE_PATTERN.match(budget_code):
            frappe.throw(_("Код бюджетної класифікації має складатися з 8 цифр"))

    def validate_unique_tax_name(self):
        if not self.get("tax_name"):
            return
        existing = frappe.db.get_value(
            "Tax Kind", {"tax_name": self.tax_name, "name": ("!=", self.name)}, "name"
        )
        if existing:
            frappe.throw(
                _("Податок «{0}» уже існує").format(self.tax_name),
                frappe.DuplicateEntryError,
            )

    def validate_predefined_account(self):
        if self.is_new() or not self.get("is_predefined"):
            return
        old = frappe.db.get_value("Tax Kind", self.name, "account")
        if old and old != self.account:
            frappe.throw(_("Cannot change account of predefined Tax Kind"), frappe.ValidationError)

    def on_trash(self):
        if self.get("is_predefined"):
            frappe.throw(_("Предвизначений елемент «{0}» не можна видалити").format(self.tax_name))
