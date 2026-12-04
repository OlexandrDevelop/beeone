# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Item Variant controller according to docs/номенклатура/характеристики.md (NOM-015)."""

import frappe
from frappe import _
from frappe.model.naming import getseries
from beeone_app.core.catalog import HiveFirmCatalog


class ItemVariant(HiveFirmCatalog):
    """Variant of an item (or of all items of a category) distinguished by attribute values."""

    def get_title(self):
        return self.variant_name or self.name or ""

    def before_insert(self):
        # The code is always assigned by the counter, a copied or caller-given value is ignored.
        self.variant_code = getseries("HF-IVAR-", 11)
        if len(self.variant_code) > 11:
            frappe.throw(_("Вичерпано діапазон кодів характеристик"))

    def validate(self):
        super().validate()
        self.validate_owner()
        self.validate_attributes()
        self.fill_name()
        self.validate_unique()

    def validate_owner(self):
        if bool(self.item) == bool(self.item_category):
            frappe.throw(_("Вкажіть одного власника характеристики: номенклатуру або категорію"))
        if self.item:
            owner = frappe.db.get_value("Item", self.item, ["item_name", "is_group", "use_variants"], as_dict=True)
            if owner and owner.is_group:
                frappe.throw(_("Власником характеристики має бути елемент номенклатури, не група"))
            if owner and not owner.use_variants:
                frappe.throw(_("Для номенклатури „{0}“ облік за характеристиками не ведеться").format(self.item))
        else:
            use_variants = frappe.db.get_value("Item Category", self.item_category, "use_variants")
            if not use_variants:
                frappe.throw(_("Для категорії „{0}“ облік за характеристиками не ведеться").format(self.item_category))

    def validate_attributes(self):
        seen = set()
        for row in self.get("attributes") or []:
            if row.attribute in seen:
                frappe.throw(_("Властивість „{0}“ повторюється (рядок {1})").format(row.attribute, row.idx))
            seen.add(row.attribute)

    def fill_name(self):
        self.variant_name = (self.variant_name or "").strip()
        if not self.variant_name:
            values = [str(r.value).strip() for r in self.get("attributes") or [] if (r.value or "").strip()]
            self.variant_name = ", ".join(values)[:150]
        if not self.variant_name:
            frappe.throw(_("Не заповнено поле „Найменування“"), frappe.MandatoryError)

    def validate_unique(self):
        if self.disabled:
            return
        owner_filter = {"item": self.item} if self.item else {"item_category": self.item_category}
        if frappe.db.exists(
            "Item Variant",
            {**owner_filter, "variant_name": self.variant_name, "disabled": 0, "name": ("!=", self.name or "")},
        ):
            frappe.throw(
                _("У власника „{0}“ уже є характеристика „{1}“").format(self.item or self.item_category, self.variant_name)
            )
