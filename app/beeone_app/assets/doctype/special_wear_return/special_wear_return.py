# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Special Wear Return document, «Повернення спецодягу на склад» (MAI-041, MAI-042): structure, numbering, rights, checks.

Source of truth: docs/майно/повернення-спецодягу.md (section «Перевірки при записі і проведенні»).
The behaviour of the fields and the command «Заповнити залишками» are in special_wear_return_form.py.
Lot allocation (А1), movements and the cancel check are MAI-043 (the logic is in beeone_app/assets/special_wear.py).
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Special Wear Return"
DEFAULT_PREFIX = "ПВ"
TABLE = "items"


def check_holder(doc):
    if not doc.get("employee") and not doc.get("department"):
        frappe.throw(_("Вкажіть працівника або підрозділ"), frappe.ValidationError)


def check_warehouse(doc):
    warehouse = doc.get("warehouse")
    if not warehouse or not doc.get("organization") or not frappe.get_meta("Business Unit").has_field("organization"):
        return
    owner = frappe.db.get_value("Business Unit", warehouse, "organization")
    if owner and owner != doc.organization:
        frappe.throw(_("Склад {0} належить іншій організації").format(warehouse), frappe.ValidationError)


def check_rows(doc):
    for row in doc.get(TABLE) or []:
        if flt(row.get("quantity")) <= 0:
            frappe.throw(
                _("Рядок {0}: кількість має бути більше нуля").format(row.get("idx")), frappe.ValidationError
            )


class SpecialWearReturn(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        check_holder(self)
        check_warehouse(self)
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
        from beeone_app.assets import special_wear

        # the allocation is already in the rows: set by `_post_movements`
        return special_wear.return_movements(self)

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
    """Declare the registers the document writes (idempotent; keeps the registers already declared)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    from beeone_app.assets import special_wear

    wanted_registers = special_wear.RETURN_REGISTERS
    if not all(frappe.db.exists("Register", name) for name in wanted_registers):
        return
    current = meta.movement_registers(DOCTYPE)
    wanted = wanted_registers + [name for name in current if name not in wanted_registers]
    if current == wanted:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def on_doctype_update():
    ensure_movement_registers()
