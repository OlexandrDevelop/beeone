# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Item Batch controller according to docs/номенклатура/партії.md (NOM-016)."""

import frappe
from frappe import _
from frappe.utils import getdate, nowdate
from beeone_app.core.catalog import HiveFirmCatalog


class ItemBatch(HiveFirmCatalog):
    """Batch of an item that is accounted by batches."""

    def get_title(self):
        return self.batch_no or self.name or ""

    def validate(self):
        super().validate()
        if not self.item:
            frappe.throw(_("Не заповнено поле „Номенклатура“"), frappe.MandatoryError)
        self.batch_no = (self.batch_no or "").strip()
        if not self.batch_no:
            frappe.throw(_("Не заповнено поле „Номер партії“"), frappe.MandatoryError)
        self.validate_owner()
        self.validate_dates()
        self.validate_supplier()
        self.validate_unique()

    def validate_owner(self):
        owner = frappe.db.get_value("Item", self.item, ["is_group", "item_type", "use_batches"], as_dict=True)
        if not owner:
            return
        if owner.is_group:
            frappe.throw(_("Власником партії має бути елемент номенклатури, не група"))
        if owner.item_type != "stock":
            frappe.throw(_("Власником партії має бути номенклатура типу «Запас»"))
        if not owner.use_batches:
            frappe.throw(_("Для номенклатури „{0}“ облік за партіями не ведеться").format(self.item))

    def validate_dates(self):
        if self.manufacturing_date and self.expiry_date and getdate(self.manufacturing_date) > getdate(self.expiry_date):
            frappe.throw(_("Дата виготовлення пізніша за термін придатності"))
        if self.manufacturing_date and getdate(self.manufacturing_date) > getdate(nowdate()):
            frappe.throw(_("Дата виготовлення не може бути у майбутньому"))

    def validate_supplier(self):
        if self.supplier and not frappe.db.get_value("Counterparty", self.supplier, "is_supplier"):
            frappe.throw(_("Контрагент „{0}“ не є постачальником").format(self.supplier))

    def validate_unique(self):
        if frappe.db.exists(
            "Item Batch", {"item": self.item, "batch_no": self.batch_no, "name": ("!=", self.name or "")}
        ):
            frappe.throw(_("У номенклатури „{0}“ уже є партія „{1}“").format(self.item, self.batch_no))
