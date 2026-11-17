# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Opening Balance Entry (KOM-021): structure only.

Numbering, behaviour, checks, movements and print are added by later tasks (KOM-190…KOM-219).
"""

import frappe

from hivefirm.company.doctype.opening_balance_entry.opening_balance_checks import check_inventory_on_save
from hivefirm.core.document import HiveFirmDocument

# kind -> (title, option of HiveFirm Settings that enables the section)
OPTIONAL_KINDS = {
    "advance_holders": ("Підзвітні особи", "use_advance_holders"),
    "payroll_settlements": ("Розрахунки з персоналом", "use_payroll"),
    "fixed_assets": ("Майно", "use_fixed_assets"),
    "commission_out": ("Запаси на комісії, передані", "use_commission_out"),
    "commission_in": ("Запаси на комісії, прийняті", "use_commission_in"),
}


class OpeningBalanceEntry(HiveFirmDocument):
    def validate(self):
        self.check_kind_not_changed()
        self.check_kind_available()
        check_inventory_on_save(self)

    def check_kind_available(self):
        """KOM-192: the kind is available only when the option of its section is on (server check)."""
        from hivefirm.company.settings import get_setting

        title, option = OPTIONAL_KINDS.get(self.operation_kind, (None, None))
        if option and not get_setting(option):
            label = frappe.get_meta("HiveFirm Settings").get_field(option).label
            frappe.throw(f"Вид операції «{title}» недоступний: вимкнено опцію «{label}»")

    def check_kind_not_changed(self):
        """KOM-192: the kind is read-only after the first posting."""
        if self.is_new() or not self.docstatus:
            return
        previous = frappe.db.get_value(self.doctype, self.name, "operation_kind")
        if previous and previous != self.operation_kind:
            frappe.throw("Вид операції не можна змінити після проведення")
