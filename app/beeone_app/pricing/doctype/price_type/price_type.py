"""Price type catalog: docs/ціноутворення/види-цін.md."""
from decimal import Decimal, InvalidOperation
import frappe
from frappe import _
from frappe.model.naming import getseries
from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.pricing import enums

MAX_DYNAMIC_CHAIN = 5


class PriceType(HiveFirmCatalog):
    def before_insert(self):
        # A copied row gets its own code; the naming counter is transaction locked.
        self.code = getseries("HF-PRICE-", 9)
        if len(self.code) > 9:
            frappe.throw(_("Вичерпано діапазон кодів видів цін"))

    def validate(self):
        super().validate()
        self._check_title()
        if not self.currency:
            frappe.throw(_("Не заповнено поле „Валюта“"))
        if self.rounding_method not in enums.ids("rounding_method"):
            frappe.throw(_("Не заповнено поле „Метод округлення“"))
        if not (self.for_sale or self.for_purchase):
            frappe.throw(_("Вкажіть призначення виду цін: для продажу, для закупівлі або обидва"))
        self._check_dynamic()
        self._check_disabled_right()
        previous = self.get_doc_before_save()
        if previous and self.code != previous.code:
            frappe.throw(_("Код виду цін змінювати не можна"))

    def _check_title(self):
        title = (self.title or "").strip()
        if not title:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        self.title = title
        clash = frappe.db.sql(
            "select name from `tabPrice Type` where lower(title) = lower(%s) and name != %s limit 1",
            (title, self.name or ""),
        )
        if clash:
            frappe.throw(_("Вид цін „{0}“ уже існує").format(title))

    def _check_dynamic(self):
        if not self.is_dynamic:
            self.base_price_type = None
            self.markup_percent = 0
            return
        if self.get("base_source") == "last_purchase":
            # the base is the last purchase price of the item (the supplier prices), not another price type
            self.base_price_type = None
        elif not self.base_price_type:
            frappe.throw(_("Для динамічного виду цін вкажіть базовий вид цін"))
        try:
            markup = Decimal(str(self.markup_percent or 0))
        except (InvalidOperation, TypeError, ValueError):
            frappe.throw(_("Не заповнено поле „Націнка“"))
        if not markup.is_finite() or markup <= Decimal("-100"):
            frappe.throw(_("Націнка має бути більшою за −100 %"))
        seen = {self.name}
        node = self.base_price_type
        depth = 1
        while node:
            if node in seen:
                frappe.throw(_("Базовий вид цін створює циклічну залежність"))
            seen.add(node)
            row = frappe.db.get_value("Price Type", node, ["is_dynamic", "base_price_type"], as_dict=True)
            if not row or not row.is_dynamic:
                break
            depth += 1
            if depth > MAX_DYNAMIC_CHAIN:
                frappe.throw(_("Занадто глибокий ланцюжок динамічних видів цін (максимум {0})").format(MAX_DYNAMIC_CHAIN))
            node = row.base_price_type

    def _check_disabled_right(self):
        previous = self.get_doc_before_save()
        marking = (previous and self.disabled != previous.disabled) or (not previous and self.disabled)
        if marking and not {"Керівник", "Адміністратор"}.intersection(frappe.get_roles()) and frappe.session.user != "Administrator":
            frappe.throw(_("Позначати вид цін на видалення може лише керівник"), frappe.PermissionError)



from beeone_app.core.choice import choice  # noqa: E402


@choice("Price Type", "group_markups.item", allow_groups=True)
def group_markup_item_filters(doc, row=None):
    """«Націнки за групами номенклатури»: a group of items or an item (a group is what the 1С register held)."""
    return {}
