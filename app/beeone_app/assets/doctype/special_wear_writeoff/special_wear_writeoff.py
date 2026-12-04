# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Special Wear Writeoff document, «Списання спецодягу з експлуатації» (MAI-045): structure, numbering, rights.

Source of truth: docs/майно/списання-спецодягу.md (section «Перевірки при записі і проведенні»).
The behaviour of the fields is in special_wear_writeoff_form.py. Lot allocation (А1), the movement of the register and the cancel check are MAI-046
(the logic is in beeone_app/assets/special_wear.py).
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.assets.doctype.special_wear_return.special_wear_return import check_holder, check_rows
from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Special Wear Writeoff"
DEFAULT_PREFIX = "СС"
TABLE = "items"
REGISTERS = ["Special Wear In Use"]


class SpecialWearWriteoff(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        check_holder(self)
        check_rows(self)

    def before_submit(self):
        if not self.get(TABLE):
            frappe.throw(_("Заповніть табличну частину „Спецодяг і спецоснащення“"), frappe.ValidationError)
        ensure_movement_registers()

    def before_cancel(self):
        from beeone_app.assets import special_wear

        special_wear.check_can_cancel_return(self)

    def before_update_after_submit(self):
        from frappe.beeone.registers import posting

        if posting.period_locked(self):
            frappe.throw(_("Дата документа в закритому періоді"))

    def make_movements(self):
        """Only the expense of the lots in use; no management movements, no stock (the cost was written off at the issue)."""
        from beeone_app.assets import special_wear

        employee = self.get("employee") or None
        first_line = {}
        for row in self.get(TABLE) or []:
            first_line.setdefault(row.item, row.idx)
        lots = [
            {
                "organization": self.organization,
                "employee": employee,
                "department": None if employee else self.department,
                "item": row.item,
                "issue_line": row.issue_line,
                "quantity": -flt(row.quantity),
                "cost": -flt(row.cost, 2),
                "unexpensed": -flt(row.unexpensed, 2),
                "writeoff_method": row.writeoff_method,
                "useful_life_months": 0,
                "months_done": 0,
                "income_expense_item": row.income_expense_item,
                "line_no": first_line.get(row.item),
                "direction": "expense",
            }
            for row in self.get("allocations") or []
        ]
        return {special_wear.REGISTER: lots}

    def _post_movements(self):
        from beeone_app.assets import special_wear

        # А1: the lots are taken before the register is reduced by this document
        special_wear.store_allocations(self, special_wear.allocate_return(self))
        ensure_movement_registers()
        super()._post_movements()

    def check_balances(self):
        """The lots of the register may not go below 0 (the control of the balance)."""
        from beeone_app.assets import special_wear

        special_wear.check_special_wear(self, self._collect_movements())


def ensure_movement_registers():
    """Declare the register the document writes (idempotent)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    if not all(frappe.db.exists("Register", name) for name in REGISTERS):
        return
    if meta.movement_registers(DOCTYPE) == REGISTERS:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, REGISTERS)


def on_doctype_update():
    ensure_movement_registers()
