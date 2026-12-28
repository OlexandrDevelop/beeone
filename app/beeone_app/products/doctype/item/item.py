# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Item catalog controller according to docs/номенклатура/номенклатура.md (NOM-011)."""

import re

import frappe
from frappe import _
from frappe.model.naming import getseries

from beeone_app.core.catalog import BeeOneCatalog

FULL_NAME_MAX_LENGTH = 1024
SERVICE_CODE_RE = re.compile(r"^\d{2}\.\d{2}\.\d{2}$")
WRITER_ROLES = {"Керівник", "Менеджер з продажу", "Закупівельник", "Адміністратор", "System Manager"}


class Item(BeeOneCatalog):
    """Hierarchical catalog of goods, services, works, operations and bundles."""

    def get_title(self):
        return self.item_name or self.name or ""

    def before_insert(self):
        if not self.item_code:
            self.item_code = getseries("HF-ITEM-", 11)
            if len(self.item_code) > 11:
                frappe.throw(_("Вичерпано діапазон кодів номенклатури"))

    def validate(self):
        super().validate()
        self.item_name = (self.item_name or "").strip()
        if not self.item_name:
            frappe.throw(_("Не заповнено поле „Найменування“"), frappe.MandatoryError)
        if not (self.full_name or "").strip():
            self.full_name = self.item_name
        if len(self.full_name) > FULL_NAME_MAX_LENGTH:
            frappe.throw(_("Повне найменування не може перевищувати {0} символів").format(FULL_NAME_MAX_LENGTH))

        previous = self.get_doc_before_save()
        self.check_storekeeper_rights(previous)
        self.validate_group(previous)
        self.validate_parent()
        if self.is_group:
            self.clear_element_attributes()
        else:
            self.validate_element()

    def check_storekeeper_rights(self, previous):
        """Комірник може створювати номенклатуру, але не змінювати наявну."""
        if not previous or self.flags.ignore_permissions:
            return
        roles = set(frappe.get_roles())
        if "Комірник" not in roles or roles & WRITER_ROLES:
            return
        for field in self.meta.get("fields"):
            if field.fieldtype in frappe.model.no_value_fields:
                continue
            if self.has_value_changed(field.fieldname):
                frappe.throw(
                    _("Комірник не може змінювати реквізити наявної номенклатури"),
                    frappe.PermissionError,
                )

    def validate_group(self, previous):
        if previous and int(previous.is_group or 0) != int(self.is_group or 0):
            frappe.throw(_("Ознаку групи не можна змінити після запису"))

    def validate_parent(self):
        if not self.parent_item:
            return
        if self.name and self.parent_item == self.name:
            frappe.throw(_("Група не може входити сама в себе"))
        parent = frappe.db.get_value("Item", self.parent_item, ["is_group", "item_name"], as_dict=True)
        if parent and not parent.is_group:
            frappe.throw(_("Батьківський елемент „{0}“ не є групою").format(parent.item_name))
        current = self.parent_item
        seen = set()
        while current and current not in seen:
            if self.name and current == self.name:
                frappe.throw(_("Група не може входити в свою підгрупу"))
            seen.add(current)
            current = frappe.db.get_value("Item", current, "parent_item")

    def clear_element_attributes(self):
        for name in (
            "item_type", "category", "stock_uom", "vat_rate", "service_code", "weight",
            "standard_duration_hours", "min_stock", "order_multiple", "write_off_method", "document_uom", "report_uom", "places_uom",
        ):
            self.set(name, None)
        self.set("uom_rows", [])
        for name in ("use_variants", "use_batches", "use_serial_numbers"):
            self.set(name, 0)

    def validate_element(self):
        for name, label in (("item_type", "Тип номенклатури"), ("stock_uom", "Одиниця виміру"), ("vat_rate", "Ставка ПДВ")):
            if not self.get(name):
                frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)
        if self.service_code:
            self.service_code = self.service_code.strip()
            if self.item_type not in ("service", "work"):
                frappe.throw(_("Код послуги допустимий лише для типів „Послуга“ та „Робота“"))
            if not SERVICE_CODE_RE.match(self.service_code):
                frappe.throw(_("Код послуги має формат NN.NN.NN"))
        self.validate_type_option()
        self.validate_document_and_report_uom()
        self.validate_base_uom()
        if self.item_type != "stock":
            # docs/номенклатура/номенклатура.md: for the types other than «Запас» the replenishment and write-off methods are empty
            self.replenishment_method = None
            self.write_off_method = None
            if self.use_batches:
                frappe.throw(_("Облік за партіями допустимий лише для типу „Запас“"))
            if self.use_serial_numbers:
                frappe.throw(_("Облік за серійними номерами допустимий лише для типу „Запас“"))
        if self.item_type == "bundle" and self.use_variants:
            frappe.throw(_("Облік за характеристиками не допустимий для типу „Набір“"))

    def validate_type_option(self):
        """«Набір» is offered only with the option «Набори» (checked when the type is set, not on every later save)."""
        if self.item_type != "bundle":
            return
        previous = self.get_doc_before_save()
        if previous and previous.item_type == "bundle":
            return
        from beeone_app.company.settings import is_enabled

        if not is_enabled("use_bundles"):
            frappe.throw(_("Тип „{0}“ недоступний: вимкнено відповідну опцію").format(_("Набір")))

    def validate_base_uom(self):
        """The registers keep the quantity in the base unit: it is fixed once the item is in a posted document."""
        previous = self.get_doc_before_save()
        if not previous or not previous.stock_uom or previous.stock_uom == self.stock_uom or frappe.flags.get("in_migration_utp"):
            return
        if frappe.db.exists("Item UOM", {"item": self.name, "uom": self.stock_uom}):
            frappe.throw(_("Одиниця „{0}“ уже є упаковкою цієї номенклатури, вона не може стати базовою").format(self.stock_uom))
        from beeone_app.products.units import posted_document_of

        used = posted_document_of(self.name)
        if used:
            frappe.throw(
                _("Базову одиницю не можна змінити: номенклатура використовується ({0}). Додайте іншу одиницю в розділі „Одиниці виміру“ з коефіцієнтом").format(used)
            )

    def validate_document_and_report_uom(self):
        """«Одиниця для документів» / «Одиниця для звітів»: empty (the base unit) or an enabled packing of this item."""
        for field, label in (("document_uom", "Одиниця для документів"), ("report_uom", "Одиниця для звітів"), ("places_uom", "Одиниця місць")):
            packing = self.get(field)
            if not packing:
                continue
            values = frappe.db.get_value("Item UOM", packing, ["item", "disabled"], as_dict=True)
            if not values or values["item"] != self.name:
                frappe.throw(_("„{0}“: одиниця має бути базовою або упаковкою цієї номенклатури").format(_(label)))
            if values.disabled:
                frappe.throw(_("„{0}“: одиницю позначено на видалення").format(_(label)))

    def onload(self):
        """The tab «Одиниці виміру» shows the Item UOM records of the item."""
        if not self.is_group and not self.is_new():
            self.set_uom_rows()

    def set_uom_rows(self):
        self.set("uom_rows", [])
        if self.stock_uom:  # the base unit is not an Item UOM: it is always shown as the first row, factor 1
            self.append("uom_rows", {"is_base": 1, "uom": self.stock_uom, "conversion_factor": 1, "weight": self.weight})
        for packing in frappe.get_all(
            "Item UOM",
            filters={"item": self.name},
            fields=["name", "uom", "conversion_factor", "weight", "volume", "disabled"],
            order_by="creation asc",
        ):
            self.append(
                "uom_rows",
                {
                    "item_uom": packing.name,
                    "uom": packing.uom,
                    "conversion_factor": packing.conversion_factor,
                    "weight": packing.weight,
                    "volume": packing.volume,
                    "disabled": packing.disabled,
                },
            )

    def on_update(self):
        if not self.is_group:
            self.save_uom_rows()

    def save_uom_rows(self):
        """The rows of «Одиниці виміру» are written to Item UOM (all its checks run); the rows themselves are not stored.

        A row is never deleted: «Позначка на видалення» (`disabled`) of the Item UOM is the removal mark, so the references of
        documents, prices and barcodes stay valid.
        """
        for row in list(self.get("uom_rows") or []):
            if self.is_base_row(row):
                continue
            if row.item_uom:
                packing = frappe.get_doc("Item UOM", row.item_uom)
                if packing.item != self.name:
                    frappe.throw(_("Одиниця „{0}“ належить іншій номенклатурі").format(row.item_uom))
            else:
                packing = frappe.new_doc("Item UOM")
                packing.item = self.name
            changed = packing.is_new()
            for field in ("uom", "conversion_factor", "weight", "volume", "disabled"):
                value = row.get(field)
                if not changed and field in ("conversion_factor", "weight", "volume"):
                    changed = abs(float(packing.get(field) or 0) - float(value or 0)) >= 0.0005
                elif not changed:
                    changed = (packing.get(field) or 0) != (value or 0)
                packing.set(field, value)
            if changed:
                packing.flags.ignore_permissions = True
                packing.save()
        frappe.db.delete("Item UOM Row", {"parent": self.name, "parenttype": "Item"})
        self.set_uom_rows()

    def is_base_row(self, row):
        """The shown base unit (also the one of a copied card, without the flag): it follows the field «Одиниця виміру»."""
        return bool(row.is_base) or (
            not row.item_uom and row.uom == self.stock_uom and abs(float(row.conversion_factor or 1) - 1) < 0.0005
        )

    def on_trash(self):
        if frappe.db.exists("Item", {"parent_item": self.name}):
            frappe.throw(_("Групу не можна видалити: вона містить елементи"))
        # Serial identities reference variants/batches, so remove them first.
        from beeone_app.products.platform import delete_serial_numbers

        delete_serial_numbers(self)
        for variant in frappe.get_all("Item Variant", filters={"item": self.name}, pluck="name"):
            frappe.delete_doc("Item Variant", variant, force=True, ignore_permissions=True)
        for batch in frappe.get_all("Item Batch", filters={"item": self.name}, pluck="name"):
            frappe.delete_doc("Item Batch", batch, force=True, ignore_permissions=True)
