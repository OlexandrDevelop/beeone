"""Serial identity catalog; stock state belongs to the future stock register."""

import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.utils import getdate, nowdate

from beeone_app.company.settings import is_enabled
from beeone_app.core.catalog import HiveFirmCatalog

CREATORS = {"Комірник", "Закупівельник", "Адміністратор", "System Manager"}


def has_permission(doc, ptype=None, user=None, **kwargs):
    return is_enabled("use_serial_numbers")


def permission_query_conditions(user=None):
    return "" if is_enabled("use_serial_numbers") else "1=0"


def on_doctype_update():
    """Idempotent, non-destructive uniqueness migration, including empty variants.

    Conflicting legacy rows abort migration; no identity or reference is rewritten.
    """
    conflicts = frappe.db.sql('''
        SELECT item, COALESCE(item_variant, ''), serial_number
        FROM "tabSerial Number"
        GROUP BY item, COALESCE(item_variant, ''), serial_number
        HAVING COUNT(*) > 1
    ''')
    if conflicts:
        raise frappe.ValidationError("Serial Number uniqueness conflicts; resolve duplicate identities before migrating")
    frappe.db.sql('''CREATE UNIQUE INDEX IF NOT EXISTS hf_serial_identity_unique
        ON "tabSerial Number" (item, COALESCE(item_variant, ''), serial_number)''')


class SerialNumber(HiveFirmCatalog):
    def get_title(self):
        return self.serial_number or self.name or ""

    def before_insert(self):
        self.code = getseries("HF-SERIAL-", 11)
        if len(self.code) > 11:
            frappe.throw(_("Вичерпано діапазон кодів серійних номерів"))

    def validate(self):
        super().validate()
        if not is_enabled("use_serial_numbers"):
            frappe.throw(_("Облік за серійними номерами вимкнено"))
        self.validate_rights()
        self.serial_number = (self.serial_number or "").strip()
        if not self.serial_number:
            frappe.throw(_("Не заповнено поле „Серійний номер“"), frappe.MandatoryError)
        owner = frappe.db.get_value(
            "Item", self.item,
            ["is_group", "disabled", "item_type", "use_serial_numbers", "use_variants", "category"],
            as_dict=True,
        ) if self.item else None
        if not owner or owner.is_group or owner.disabled or owner.item_type != "stock" or not owner.use_serial_numbers:
            frappe.throw(_("Для номенклатури „{0}“ не ведеться облік за серійними номерами").format(self.item))
        previous = self.get_doc_before_save()
        owner_changed = previous and previous.item != self.item
        variant = frappe.db.get_value("Item Variant", self.item_variant, ["item", "item_category", "disabled"], as_dict=True) if self.item_variant else None
        valid_variant = variant and not variant.disabled and (variant.item == self.item or (variant.item_category and variant.item_category == owner.category))
        if self.item_variant and not valid_variant:
            if owner_changed:
                self.item_variant = None
            else:
                frappe.throw(_("Характеристика „{0}“ не належить номенклатурі „{1}“").format(self.item_variant, self.item))
        if owner.use_variants and not self.item_variant:
            frappe.throw(_("Не заповнено поле „Характеристика“"))
        if self.item_variant and not owner.use_variants:
            frappe.throw(_("Для номенклатури не ведеться облік за характеристиками"))
        if self.batch:
            batch = frappe.db.get_value("Item Batch", self.batch, ["item", "disabled"], as_dict=True)
            if not batch or batch.disabled or batch.item != self.item:
                if owner_changed:
                    self.batch = None
                else:
                    frappe.throw(_("Партія не належить номенклатурі або позначена на видалення"))
        if self.production_date and getdate(self.production_date) > getdate(nowdate()):
            frappe.throw(_("Дата виготовлення не може бути у майбутньому"))
        if self.production_date and self.warranty_until and getdate(self.warranty_until) < getdate(self.production_date):
            frappe.throw(_("Гарантія спливає раніше дати виготовлення"))
        if frappe.db.exists("Serial Number", {
            "item": self.item, "item_variant": self.item_variant or ("is", "not set"),
            "serial_number": self.serial_number, "name": ("!=", self.name or ""),
        }):
            frappe.throw(_("Серійний номер „{0}“ уже існує для номенклатури „{1}“").format(self.serial_number, self.item))
        if previous and self.code != previous.code:
            frappe.throw(_("Код доступний лише для читання"))

    def validate_rights(self):
        if self.flags.ignore_permissions or frappe.session.user == "Administrator":
            return
        roles = set(frappe.get_roles())
        if roles & CREATORS:
            return
        if self.is_new() or not roles & {"Менеджер з продажу", "Керівник"}:
            frappe.throw(_("Недостатньо прав"), frappe.PermissionError)
        for field in self.meta.fields:
            if field.fieldtype not in frappe.model.no_value_fields and field.fieldname != "warranty_until" and not field.is_virtual and self.has_value_changed(field.fieldname):
                frappe.throw(_("Дозволено змінювати лише гарантію"), frappe.PermissionError)
