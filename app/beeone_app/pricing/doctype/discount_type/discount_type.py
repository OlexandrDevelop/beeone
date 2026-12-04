"""Manual discount/markup catalog: docs/ціноутворення/види-знижок.md."""
from decimal import Decimal, InvalidOperation
import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.model.delete_doc import get_linked_docs, get_dynamic_linked_docs
from beeone_app.core.catalog import HiveFirmCatalog


class DiscountType(HiveFirmCatalog):
    def before_insert(self):
        # A copied row gets its own code; the naming counter is transaction locked.
        self.code = getseries("HF-DISCOUNT-", 9)
        if len(self.code) > 9:
            frappe.throw(_("Вичерпано діапазон кодів видів знижок"))

    def validate(self):
        super().validate()
        if not (self.title or "").strip():
            frappe.throw(_("Не заповнено поле „Найменування“"))
        self.title = self.title.strip()
        if self.nature not in {"discount", "markup"}:
            frappe.throw(_("Не заповнено поле „Знижка / націнка“"))
        try:
            percent = Decimal(str(self.percent))
        except (InvalidOperation, TypeError, ValueError):
            frappe.throw(_("Не заповнено поле „Відсоток“"))
        maximum = Decimal("100") if self.nature == "discount" else Decimal("999.99")
        if not percent.is_finite() or percent < Decimal("0.01") or percent > maximum or percent != percent.quantize(Decimal("0.01")):
            frappe.throw(_("Відсоток знижки має бути від 0,01 до 100") if self.nature == "discount" else _("Відсоток націнки має бути від 0,01 до 999,99"))
        previous = self.get_doc_before_save()
        marking = (previous and self.disabled != previous.disabled) or (not previous and self.disabled)
        if marking and not {"Керівник", "Адміністратор"}.intersection(frappe.get_roles()) and frappe.session.user != "Administrator":
            frappe.throw(_("Позначати вид знижки на видалення може лише керівник"), frappe.PermissionError)
        if previous:
            if self.code != previous.code:
                frappe.throw(_("Код виду знижки змінювати не можна"))
            if self.nature != previous.nature and (get_linked_docs(self) or get_dynamic_linked_docs(self)):
                frappe.throw(_("Вид знижки „{0}“ використовується; змінити знижку на націнку неможливо").format(self.title))

    def on_trash(self):
        if get_linked_docs(self) or get_dynamic_linked_docs(self):
            frappe.throw(_("Вид знижки використовується в договорі або документі"))
