"""Business Unit catalog: warehouses, retail stores and departments."""

import frappe
from frappe import _

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.core.choice import choice
from hivefirm.company.utils import next_code


@choice("Business Unit", "parent_business_unit", message="„{значення}“ не є групою", allow_groups=True)
def parent_business_unit_choice(doc, row=None):
    """The parent of a business unit can only be a group."""
    return {"is_group": 1}


class BusinessUnit(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code

    def validate(self):
        # Before the base class, so the specific message wins over its generic one.
        self._check_predefined()
        super().validate()

    def _check_predefined(self):
        if self.is_new():
            return
        stored = frappe.db.get_value(self.doctype, self.name, ["predefined", "unit_type"], as_dict=True)
        if not stored or not stored.predefined:
            return
        if self.unit_type != stored.unit_type:
            frappe.throw(_("Тип структурної одиниці не можна змінити: за нею є документи або рухи"))
        if self.deletion_mark:
            frappe.throw(_("Предвизначений елемент „{0}“ не можна позначити на видалення").format(self.title))

    def on_trash(self):
        if self.predefined:
            frappe.throw(_("Структурну одиницю „{0}“ не можна видалити: на неї є посилання").format(self.title))
