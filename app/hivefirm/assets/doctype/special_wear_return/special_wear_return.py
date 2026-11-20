# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Special Wear Return document, «Повернення спецодягу на склад» (MAI-041, MAI-042): structure, numbering, rights, checks.

Source of truth: docs/майно/повернення-спецодягу.md (section «Перевірки при записі і проведенні»).
The behaviour of the fields and the command «Заповнити залишками» are in special_wear_return_form.py.
Lot allocation and movements are not implemented here.
"""

import frappe
from frappe import _
from frappe.utils import flt

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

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
