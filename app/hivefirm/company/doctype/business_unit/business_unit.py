"""Business Unit catalog: warehouses, retail stores and departments."""

import frappe
from frappe import _

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.core.choice import choice
from hivefirm.company.utils import next_code


@choice("Business Unit", "parent_business_unit", message="„{значення}“ не є групою", allow_groups=True)
def parent_business_unit_choice(doc, row=None):
    """The parent can only be a live group, never the unit itself or one of its own subgroups."""
    filters = {"is_group": 1, "deletion_mark": 0}
    excluded = _self_and_descendants(_get(doc, "name"))
    if excluded:
        filters["name"] = ["not in", excluded]
    return filters


def allowed_unit_types():
    """Types offered by the form: a retail store only while the retail option is on."""
    from hivefirm.company.settings import is_enabled

    types = ["warehouse", "department"]
    if is_enabled("use_retail"):
        types.append("retail_store")
    return types


def _get(doc, key):
    return doc.get(key) if hasattr(doc, "get") else getattr(doc, key, None)


def _self_and_descendants(name):
    """The record and all units below it (walk down the parent links; the table is small)."""
    if not name:
        return []
    found = [name]
    frontier = [name]
    while frontier:
        children = frappe.get_all(
            "Business Unit", filters={"parent_business_unit": ["in", frontier]}, pluck="name"
        )
        frontier = [c for c in children if c not in found]
        found.extend(frontier)
    return found


class BusinessUnit(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code

    def onload(self):
        from hivefirm.company.settings import is_enabled

        self.set_onload("use_order_scheme_option", is_enabled("use_order_scheme"))
        self.set_onload("use_storage_bins_option", is_enabled("use_storage_bins"))
        self.set_onload("retail_enabled", is_enabled("use_retail"))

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
