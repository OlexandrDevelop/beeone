"""Business Unit catalog: warehouses, retail stores and departments."""

import frappe
from frappe import _

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.core.choice import choice
from hivefirm.company.utils import is_used, next_code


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
        self._check_code()
        self._check_title()
        self._check_parent()
        self._check_is_group()
        self._check_unit_type()
        super().validate()

    def _check_code(self):
        if self.code and frappe.db.exists(self.doctype, {"code": self.code, "name": ["!=", self.name]}):
            frappe.throw(_("Код „{0}“ уже використовується").format(self.code))

    def _check_title(self):
        title = (self.title or "").strip()
        if not title:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        self.title = title
        filters = {"title": title, "deletion_mark": 0, "name": ["!=", self.name]}
        filters["parent_business_unit"] = self.parent_business_unit or ["is", "not set"]
        if self.deletion_mark or not frappe.db.exists(self.doctype, filters):
            return
        group = _("(корінь)")
        if self.parent_business_unit:
            group = frappe.db.get_value(self.doctype, self.parent_business_unit, "title") or group
        frappe.throw(_("Структурна одиниця „{0}“ уже існує в групі „{1}“").format(title, group))

    def _check_parent(self):
        parent = self.parent_business_unit
        if not parent:
            return
        if parent in _self_and_descendants(self.name if not self.is_new() else None):
            frappe.throw(_("Група не може бути підпорядкована сама собі або власній підгрупі"))
        parent_row = frappe.db.get_value(self.doctype, parent, ["is_group", "title"], as_dict=True)
        if not parent_row or not parent_row.is_group:
            frappe.throw(_("„{0}“ не є групою").format(parent_row.title if parent_row else parent))

    def _check_is_group(self):
        if self.is_new():
            return
        stored = frappe.db.get_value(self.doctype, self.name, "is_group")
        if stored is None or int(stored) == int(self.is_group or 0):
            return
        has_children = frappe.db.exists(self.doctype, {"parent_business_unit": self.name})
        if has_children or is_used(self.doctype, self.name):
            frappe.throw(_("Ознаку „Це група“ змінити не можна: є підпорядковані об'єкти або посилання"))

    def _check_unit_type(self):
        if self.is_group:
            return
        if not self.unit_type:
            frappe.throw(_("Не заповнено поле „Тип“"))
        stored_type = None if self.is_new() else frappe.db.get_value(self.doctype, self.name, "unit_type")
        if self.unit_type == "retail_store" and stored_type != "retail_store":
            if "retail_store" not in allowed_unit_types():
                frappe.throw(_("Тип „Роздрібний магазин“ недоступний: роздрібну торгівлю не ввімкнено"))
        if (
            stored_type
            and stored_type != self.unit_type
            and is_used(self.doctype, self.name)
        ):
            frappe.throw(_("Тип структурної одиниці не можна змінити: за нею є документи або рухи"))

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
