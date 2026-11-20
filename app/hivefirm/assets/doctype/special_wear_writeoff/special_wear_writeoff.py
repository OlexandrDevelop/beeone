# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Special Wear Writeoff document, «Списання спецодягу з експлуатації» (MAI-045): structure, numbering, rights.

Source of truth: docs/майно/списання-спецодягу.md (section «Перевірки при записі і проведенні»).
The behaviour of the fields is in special_wear_writeoff_form.py. Lot allocation and movements are MAI-046.
"""

import frappe
from frappe import _

from hivefirm.assets.doctype.special_wear_return.special_wear_return import check_holder, check_rows
from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Special Wear Writeoff"
DEFAULT_PREFIX = "СС"
TABLE = "items"


class SpecialWearWriteoff(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        check_holder(self)
        check_rows(self)

    def before_submit(self):
        if not self.get(TABLE):
            frappe.throw(_("Заповніть табличну частину „Спецодяг і спецоснащення“"), frappe.ValidationError)
