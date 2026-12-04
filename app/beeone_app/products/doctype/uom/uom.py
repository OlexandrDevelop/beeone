# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the UOM catalog."""

import frappe
from frappe import _
from frappe.query_builder.functions import Lower
from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.products import uom_usage


class UOM(HiveFirmCatalog):
    """Unit of measure catalog (DK 011-96)."""

    def autoname(self):
        self.name = (self.uom_name or "").strip()

    def is_predefined(self) -> bool:
        """Identify predefined units only by their persistent identifier."""
        return self.get("predefined_id") in ("piece", "hour")

    def validate(self):
        if self.is_predefined() and (self.disabled or self.get("deletion_mark")):
            frappe.throw(
                _("Предвизначену одиницю „{0}“ не можна позначити на видалення").format(
                    self.uom_name or self.name
                )
            )

        super().validate()
        self.uom_name = (self.uom_name or "").strip()
        if not self.uom_name:
            frappe.throw(_("Не заповнено поле „Найменування“"))

        self.symbol = (self.symbol or "").strip()
        if not self.symbol:
            frappe.throw(_("Не заповнено поле „Скорочення“"))

        if self.code:
            self.code = str(self.code).strip()
            if not self.code.isdigit():
                frappe.throw(_("Код одиниці має складатися з цифр"))

            table = frappe.qb.DocType("UOM")
            dup_code = (
                frappe.qb.from_(table)
                .select(table.name, table.uom_name)
                .where(table.code == self.code)
                .where(table.name != (self.name or ""))
                .run(as_dict=True)
            )
            if dup_code:
                frappe.throw(
                    _("Код „{0}“ уже має одиниця „{1}“").format(
                        self.code, dup_code[0].uom_name
                    )
                )

        table = frappe.qb.DocType("UOM")
        dup_sym = (
            frappe.qb.from_(table)
            .select(table.name, table.uom_name)
            .where(table.symbol == self.symbol)
            .where(table.name != (self.name or ""))
            .run(as_dict=True)
        )
        if dup_sym:
            frappe.throw(
                _("Скорочення „{0}“ уже має одиниця „{1}“").format(
                    self.symbol, dup_sym[0].uom_name
                )
            )

        dup_name = (
            frappe.qb.from_(table)
            .select(table.name)
            .where(Lower(table.uom_name) == self.uom_name.lower())
            .where(table.name != (self.name or ""))
            .where(table.disabled == 0)
            .run()
        )
        if dup_name and not self.disabled:
            frappe.throw(_("Одиниця „{0}“ уже існує").format(self.uom_name))

        self._check_integer_switch()

    def _check_integer_switch(self):
        if not self.is_integer:
            return
        was_integer = 0
        if not self.is_new():
            was_integer = frappe.db.get_value("UOM", self.name, "is_integer") or 0
        if not was_integer and uom_usage.fractional_quantity_exists(self.name):
            frappe.throw(_("Одиницю не можна зробити цілою: є дробові кількості"))

    def before_delete(self):
        if hasattr(super(), "before_delete"):
            super().before_delete()
        if self.is_predefined():
            frappe.throw(
                _("Предвизначену одиницю „{0}“ не можна видалити").format(
                    self.uom_name or self.name
                )
            )

    def on_trash(self):
        if hasattr(super(), "on_trash"):
            super().on_trash()
        if self.is_predefined():
            frappe.throw(
                _("Предвизначену одиницю „{0}“ не можна видалити").format(
                    self.uom_name or self.name
                )
            )
        if uom_usage.is_used(self.name):
            frappe.throw(
                _("Одиницю „{0}“ не можна видалити: на неї є посилання").format(
                    self.uom_name or self.name
                )
            )

    def after_insert(self):
        self.flags.ignore_permissions = False


def integer_quantity_error(uom: str, qty, row_idx) -> str | None:
    """Message for documents: fractional `qty` in a row with an integer-only unit."""
    values = frappe.db.get_value("UOM", uom, ["is_integer", "symbol"], as_dict=True)
    if not values or not values.is_integer:
        return None
    if float(qty or 0) == int(float(qty or 0)):
        return None
    return _("Кількість у рядку {0} має бути цілою для одиниці „{1}“").format(
        row_idx, values.symbol
    )
