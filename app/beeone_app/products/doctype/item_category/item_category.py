# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Item Category catalog controller according to docs/номенклатура/категорії-номенклатури.md."""

import frappe
from frappe import _
from frappe.model.delete_doc import get_dynamic_linked_docs, get_linked_docs
from frappe.model.naming import getseries
from beeone_app.core.catalog import HiveFirmCatalog


class ItemCategory(HiveFirmCatalog):
    """Catalog for Item Category (NOM-010)."""

    def get_title(self):
        return self.category_name or self.name or ""

    def before_insert(self):
        if not self.category_code:
            self.category_code = getseries("HF-ITEM-CAT-", 11)
            if len(self.category_code) > 11:
                frappe.throw(_("Вичерпано діапазон кодів категорій номенклатури"))

    def validate(self):
        super().validate()
        self.category_name = (self.category_name or "").strip()
        if not self.category_name:
            frappe.throw(_("Не заповнено поле „Найменування“"))

        table = frappe.qb.DocType("Item Category")
        dup_name = (
            frappe.qb.from_(table)
            .select(table.name)
            .where(table.category_name == self.category_name)
            .where(table.name != (self.name or ""))
            .run()
        )
        if dup_name:
            frappe.throw(_("Категорія „{0}“ уже існує").format(self.category_name))

        if self.category_code:
            self.category_code = str(self.category_code).strip()
            if len(self.category_code) > 11:
                frappe.throw(_("Вичерпано діапазон кодів категорій номенклатури"))
            dup_code = (
                frappe.qb.from_(table)
                .select(table.name, table.category_name)
                .where(table.category_code == self.category_code)
                .where(table.name != (self.name or ""))
                .run(as_dict=True)
            )
            if dup_code:
                frappe.throw(
                    _("Код „{0}“ уже використовується категорією „{1}“").format(
                        self.category_code, dup_code[0].category_name
                    )
                )

        previous = self.get_doc_before_save()
        if previous:
            if previous.category_code and self.category_code != previous.category_code:
                frappe.throw(_("Код категорії змінювати не можна"))

            if previous.use_variants and not self.use_variants:
                if frappe.db.table_exists("Item Variant") and frappe.db.exists(
                    "Item Variant", {"item_category": self.name}
                ):
                    frappe.throw(
                        _("Облік за характеристиками не можна вимкнути: є характеристики категорії")
                    )

    def on_trash(self):
        if hasattr(super(), "on_trash"):
            super().on_trash()
        if get_linked_docs(self) or get_dynamic_linked_docs(self):
            frappe.throw(
                _("Категорію не можна видалити: на неї посилається номенклатура")
            )
