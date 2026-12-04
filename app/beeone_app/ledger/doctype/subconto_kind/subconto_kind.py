# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Контролер DocType «Subconto Kind» (BUH-001, BUH-020)."""

import re

import frappe
from frappe import _

from beeone_app.core.catalog import HiveFirmCatalog
# Register choices for API inserts as well as sessions that have booted forms.
from beeone_app.ledger.doctype.subconto_kind import subconto_kind_form  # noqa: F401


class SubcontoKind(HiveFirmCatalog):
    """DocType Subconto Kind — план видів характеристик субконто бухобліку."""

    def validate(self):
        super().validate()
        self.validate_kind()
        self.validate_mandatory_fields()

    def validate_kind(self):
        if not re.fullmatch(r"[a-z0-9_]{1,40}", self.name or ""):
            frappe.throw(_("Код може містити лише латинські малі літери, цифри і _"))
        if self.is_new() and frappe.db.exists(self.doctype, self.name):
            frappe.throw(_("Вид субконто «{0}» уже існує").format(self.name))
        if frappe.db.exists(self.doctype, {"kind_name": self.kind_name, "name": ["!=", self.name]}):
            frappe.throw(_("Вид субконто «{0}» уже існує").format(self.kind_name))
        before = self.get_doc_before_save()
        if before and (before.reference_doctype != self.reference_doctype
                       or int(before.is_dynamic or 0) != int(self.is_dynamic or 0)):
            if self.used_in_entries():
                frappe.throw(_("Вид субконто «{0}» уже використовується в проводках; тип значення змінити не можна").format(self.kind_name))
            if before.is_predefined:
                frappe.throw(_("Тип значення предвизначеного виду субконто не можна змінити"))
        for doctype in (self.get("allowed_doctypes") or "").split(","):
            doctype = doctype.strip()
            if doctype and not frappe.db.exists("DocType", doctype):
                frappe.throw(_("DocType «{0}» не існує").format(doctype))

    def used_in_entries(self):
        """A kind is used when an account declaring it has debit or credit entries."""
        if not frappe.db.exists("DocType", "Ledger Entry"):
            return False
        accounts = frappe.get_all(
            "Ledger Account Subconto",
            filters={"subconto_kind": self.name, "parenttype": "Ledger Account", "parentfield": "subconto"},
            pluck="parent",
        )
        if not accounts:
            return False
        return bool(frappe.db.exists("Ledger Entry", {"account_dr": ["in", accounts]})
                    or frappe.db.exists("Ledger Entry", {"account_cr": ["in", accounts]}))

    def before_rename(self, old_name, new_name, merge=False):
        frappe.throw(_("Код виду субконто після запису змінювати не можна"))

    def on_trash(self):
        if self.is_predefined:
            frappe.throw(_("Предвизначений вид субконто «{0}» не можна видалити").format(self.kind_name))

    def validate_mandatory_fields(self):
        is_dynamic = int(self.get("is_dynamic") or 0)
        if not is_dynamic and not self.get("reference_doctype"):
            frappe.throw(_("Не вказано тип значення субконто"))

        if is_dynamic and not (self.get("allowed_doctypes") or "").strip():
            frappe.throw(_("Allowed DocTypes is required when Subconto Kind is dynamic"))
