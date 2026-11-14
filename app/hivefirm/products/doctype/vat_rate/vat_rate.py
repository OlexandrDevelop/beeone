"""VAT rate contract from docs/номенклатура/ставки-пдв.md."""
from decimal import Decimal, InvalidOperation
import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.model.delete_doc import get_linked_docs, get_dynamic_linked_docs
from hivefirm.core.catalog import HiveFirmCatalog

SUPPLIED = {"vat_20", "vat_7", "vat_14", "vat_0", "vat_exempt", "vat_not_object"}


class VATRate(HiveFirmCatalog):
    def before_insert(self):
        self.vat_code = getseries("HF-VAT-", 3)
        if len(self.vat_code) > 3:
            frappe.throw(_("Вичерпано діапазон кодів ставок ПДВ"))

    def validate(self):
        super().validate()
        self.vat_name = (self.vat_name or "").strip()
        if not self.vat_name:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        if self.vat_kind not in {"taxable", "exempt", "not_object"}:
            frappe.throw(_("Не заповнено поле „Вид ставки“"))
        try:
            number = Decimal(str(self.rate))
        except (InvalidOperation, TypeError, ValueError):
            frappe.throw(_("Ставка має бути від 0 до 100"))
        if not number.is_finite() or number < 0 or number > 100 or number != number.quantize(Decimal("0.01")):
            frappe.throw(_("Ставка має бути від 0 до 100"))
        if self.vat_kind != "taxable" and number != 0:
            frappe.throw(_("Для виду „{0}“ ставка має бути 0").format(self.vat_kind))
        if self.vat_kind == "taxable" and frappe.db.exists("VAT Rate", {"name": ["!=", self.name or ""], "vat_kind": "taxable", "rate": self.rate}):
            frappe.throw(_("Ставка {0} % уже є").format(self.rate))
        previous = self.get_doc_before_save()
        if previous:
            if previous.vat_code != self.vat_code:
                frappe.throw(_("Код ставки ПДВ змінювати не можна"))
            changed = (previous.rate != self.rate or previous.vat_kind != self.vat_kind)
            if changed and (self.name in SUPPLIED or get_linked_docs(self) or get_dynamic_linked_docs(self)):
                frappe.throw(_("Ставку не можна змінити: вона використовується; створіть нову"))
        if self.name in SUPPLIED and self.disabled:
            frappe.throw(_("Предвизначену ставку не можна позначити на видалення"))

    def on_trash(self):
        if self.name in SUPPLIED or get_linked_docs(self) or get_dynamic_linked_docs(self):
            frappe.throw(_("Предвизначену або використану ставку не можна видалити"))
