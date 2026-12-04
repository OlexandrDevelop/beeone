# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customs Code (УКТЗЕД) classifier controller according to docs/номенклатура/коди-уктзед.md."""

import re

import frappe
from frappe import _
from frappe.model.delete_doc import get_dynamic_linked_docs, get_linked_docs
from beeone_app.core.catalog import HiveFirmCatalog

CODE_LENGTHS = (2, 4, 6, 8, 10)


class CustomsCode(HiveFirmCatalog):
    """Hierarchical UKTZED classifier (NOM-013)."""

    def get_title(self):
        return self.customs_name or self.customs_code or ""

    def validate(self):
        super().validate()
        self._normalize_and_check_code()
        self.customs_name = (self.customs_name or "").strip()
        if not self.customs_name:
            frappe.throw(_("Не заповнено поле „Найменування“"))

        length = len(self.customs_code)
        previous = self.get_doc_before_save()
        if previous and int(previous.is_group or 0) != int(self.is_group or 0):
            frappe.throw(_("Ознаку групи не можна змінити після запису"))
        if length < 10 and not self.is_group:
            frappe.throw(_("Код довжиною {0} знаків може бути лише групою").format(length))
        if length == 10 and self.is_group:
            frappe.throw(_("Код довжиною 10 знаків може бути лише елементом"))

        if self.is_group:
            if self.uom:
                frappe.throw(_("Група не має одиниці"))
        self._check_parent()
        self._check_unique()
        self._check_code_change(previous)

    def _normalize_and_check_code(self):
        raw = re.sub(r"[\s\-]", "", str(self.customs_code or ""))
        if not raw:
            frappe.throw(_("Не заповнено поле „Код“"))
        if not (raw.isascii() and raw.isdigit()) or len(raw) not in CODE_LENGTHS:
            frappe.throw(_("Код УКТЗЕД має містити 2, 4, 6, 8 або 10 цифр"))
        self.customs_code = raw

    def _check_unique(self):
        if frappe.db.exists("Customs Code", {"customs_code": self.customs_code, "name": ["!=", self.name or ""]}):
            frappe.throw(_("Код „{0}“ уже існує").format(self.customs_code))

    def _check_parent(self):
        if not self.parent_code:
            return
        parent = frappe.db.get_value(
            "Customs Code", self.parent_code, ["customs_code", "is_group", "disabled"], as_dict=True
        )
        if not parent:
            frappe.throw(_("Батьківську групу не знайдено"))
        if self.parent_code == self.name:
            frappe.throw(_("Група не може входити сама в себе"))
        if not parent.is_group:
            frappe.throw(_("Батьківський код має бути групою"))
        pcode = parent.customs_code
        if not (self.customs_code.startswith(pcode) and len(pcode) < len(self.customs_code)):
            frappe.throw(_("Код „{0}“ не входить у групу „{1}“").format(self.customs_code, pcode))

    def _check_code_change(self, previous):
        if not previous or previous.customs_code == self.customs_code:
            return
        # The Item.customs_code field does not exist yet; the check applies once it does.
        if frappe.db.table_exists("Item") and frappe.get_meta("Item").has_field("customs_code"):
            if frappe.db.exists("Item", {"customs_code": self.name}):
                frappe.throw(_("Код не можна змінити: він використовується в номенклатурі"))

    def on_trash(self):
        if hasattr(super(), "on_trash"):
            super().on_trash()
        if get_linked_docs(self) or get_dynamic_linked_docs(self):
            frappe.throw(_("Код не можна видалити: він використовується"))
