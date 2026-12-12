# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Bill of Materials controller according to docs/виробництво/специфікації.md (VYR-002)."""

import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.utils import flt, getdate
from beeone_app.core.catalog import BeeOneCatalog


class BillOfMaterials(BeeOneCatalog):
    """Bill of materials of a product."""

    def get_title(self):
        return self.title or self.name or ""

    def before_insert(self):
        if not self.code:
            self.code = getseries("BOM-", 5)
            if len(self.code) > 9:
                frappe.throw(_("Вичерпано діапазон кодів специфікацій"))

    def validate(self):
        super().validate()
        self.title = (self.title or "").strip()
        if not self.title:
            frappe.throw(_("Не заповнено поле „Найменування“"), frappe.MandatoryError)
        if not self.item:
            frappe.throw(_("Не заповнено поле „Продукція“"), frappe.MandatoryError)
        self.validate_item()
        if self.get("qty") is not None and flt(self.qty) <= 0:
            frappe.throw(_("Кількість продукції має бути більшою за нуль"))
        self.validate_unique_title()
        if self.valid_from and self.valid_to and getdate(self.valid_to) < getdate(self.valid_from):
            frappe.throw(_("Кінець строку дії раніше за початок"))
        self.validate_materials()
        from beeone_app.manufacturing import operations

        operations.process(self, with_rows=False)
        if self.state == "active" and not self.materials:
            frappe.throw(_("У специфікації немає матеріалів"))

    def validate_item(self):
        item_type = frappe.db.get_value("Item", self.item, "item_type")
        if item_type and item_type != "stock":
            frappe.throw(_("Номенклатура „{0}“ не є запасом, специфікацію не можна створити").format(self.item))

    def validate_unique_title(self):
        if frappe.db.exists(
            "Bill of Materials",
            {"item": self.item, "title": self.title, "name": ("!=", self.name or "")},
        ):
            frappe.throw(_("Специфікація „{0}“ для „{1}“ уже існує").format(self.title, self.item))

    def validate_materials(self):
        for row in self.materials:
            if flt(row.qty) <= 0:
                frappe.throw(_("Кількість матеріалу в рядку {0} має бути більшою за нуль").format(row.idx))
            if not 0 <= flt(row.wastage_percent) <= 100:
                frappe.throw(_("Відсоток відходів у рядку {0} поза діапазоном 0…100").format(row.idx))


# Frappe looks the controller up by the DocType name without spaces
BillofMaterials = BillOfMaterials
