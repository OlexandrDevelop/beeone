# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the UOM catalog."""

import frappe
from frappe import _
from frappe.query_builder.functions import Lower
from hivefirm.core.catalog import HiveFirmCatalog


class UOM(HiveFirmCatalog):
    """Unit of measure catalog (DK 011-96)."""

    def autoname(self):
        self.name = (self.uom_name or "").strip()

    def is_predefined(self) -> bool:
        """Check whether this unit is a predefined element ('piece' / 'hour')."""
        if getattr(self, "predefined_id", None) in ("piece", "hour"):
            return True
        name = (self.name or "").strip()
        uom_name = (getattr(self, "uom_name", None) or "").strip()
        symbol = (getattr(self, "symbol", None) or "").strip()
        if name in ("штука", "година", "шт", "год", "piece", "hour"):
            return True
        if uom_name in ("штука", "година", "шт", "год"):
            return True
        if symbol in ("шт", "год"):
            return True
        return False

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
            .run()
        )
        if dup_name:
            frappe.throw(_("Одиниця „{0}“ уже існує").format(self.uom_name))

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

    def after_insert(self):
        self.flags.ignore_permissions = False
