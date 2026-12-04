# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Item UOM controller according to docs/номенклатура/одиниці-виміру.md (NOM-012)."""

import frappe
from frappe import _
from frappe.model.naming import getseries
from beeone_app.core.catalog import HiveFirmCatalog

PACKABLE_TYPES = ("stock", "service", "work", "bundle")


def format_factor(value):
    """Whole factors without decimals (12), others without trailing zeros (0.5)."""
    text = f"{float(value or 0):.3f}".rstrip("0").rstrip(".")
    return text or "0"


class ItemUOM(HiveFirmCatalog):
    """Packaging units of a single item with a conversion factor to its base unit."""

    def get_title(self):
        return self.uom_name or self.name or ""

    def before_insert(self):
        # The code is always assigned by the counter, a copied or caller-given value is ignored.
        self.uom_code = getseries("HF-IUOM-", 11)
        if len(self.uom_code) > 11:
            frappe.throw(_("Вичерпано діапазон кодів одиниць номенклатури"))

    def validate(self):
        super().validate()
        item = self.get_owner_item()
        self.validate_owner(item)
        self.validate_unit(item)
        self.validate_numbers()
        self.validate_factor_unchanged()
        self.fill_name(item)
        self.validate_unique(item)

    def get_owner_item(self):
        if not self.item:
            return None
        return frappe.db.get_value("Item", self.item, ["name", "item_name", "is_group", "item_type", "stock_uom"], as_dict=True)

    def validate_owner(self, item):
        if not item:
            return
        if item.is_group:
            frappe.throw(_("Власником одиниці має бути елемент номенклатури, не група"))
        if item.item_type not in PACKABLE_TYPES:
            frappe.throw(_("Для номенклатури типу „{0}“ одиниці не ведуться").format(item.item_type))

    def validate_unit(self, item):
        if item and self.uom and self.uom == item.stock_uom:
            frappe.throw(_("Одиниця „{0}“ є базовою для номенклатури „{1}“").format(self.uom, item.item_name))

    def validate_numbers(self):
        if self.conversion_factor is not None and float(self.conversion_factor) <= 0:
            frappe.throw(_("Коефіцієнт має бути більшим за нуль"))
        if float(self.weight or 0) < 0:
            frappe.throw(_("Вага не може бути від'ємною"))
        if float(self.volume or 0) < 0:
            frappe.throw(_("Об'єм не може бути від'ємним"))

    def validate_factor_unchanged(self):
        """After the first use the factor is fixed: the rows of the documents keep the factor they were made with."""
        if self.is_new():
            return
        previous = frappe.db.get_value("Item UOM", self.name, "conversion_factor")
        if previous is None or abs(float(previous) - float(self.conversion_factor or 0)) < 0.0005:
            return
        used = self.count_documents()
        if used:
            frappe.throw(_("Коефіцієнт не можна змінити: одиниця використовується в {0} документах").format(used))

    def count_documents(self):
        """Documents that hold the unit in a row (the rows keep `uom_doctype` = «Item UOM» and `uom` = the unit)."""
        total = 0
        for table in frappe.get_all("DocField", filters={"fieldname": "uom_doctype"}, pluck="parent"):
            if not frappe.db.exists("DocField", {"parent": table, "fieldname": "uom"}):
                continue
            if not frappe.get_meta(table).istable:
                continue
            total += len(set(frappe.get_all(table, filters={"uom_doctype": "Item UOM", "uom": self.name}, pluck="parent", ignore_permissions=True)))
        return total

    def fill_name(self, item):
        self.uom_name = (self.uom_name or "").strip()
        if self.uom_name:
            return
        symbol = frappe.db.get_value("UOM", self.uom, "symbol") if self.uom else None
        base = frappe.db.get_value("UOM", item.stock_uom, "symbol") if item and item.stock_uom else None
        if symbol and base:
            self.uom_name = f"{symbol} ({format_factor(self.conversion_factor)} {base})"[:50]
        else:
            self.uom_name = self.uom or self.item or ""

    def validate_unique(self, item):
        if not self.item:
            return
        owner = item.item_name if item else self.item
        others = {"item": self.item, "name": ("!=", self.name or "")}
        if self.uom and not self.disabled and frappe.db.exists("Item UOM", {**others, "uom": self.uom, "disabled": 0}):
            frappe.throw(_("Одиниця „{0}“ уже є в номенклатури „{1}“").format(self.uom, owner))
        if self.uom_name and frappe.db.exists("Item UOM", {**others, "uom_name": self.uom_name}):
            frappe.throw(_("У номенклатури „{0}“ уже є одиниця „{1}“").format(owner, self.uom_name))
