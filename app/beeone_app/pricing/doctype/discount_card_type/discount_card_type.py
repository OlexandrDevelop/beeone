"""Discount card type catalog: docs/ціноутворення/види-дисконтних-карток.md."""
from decimal import Decimal
import frappe
from frappe import _
from frappe.model.naming import getseries
from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.pricing import enums

HUNDRED = Decimal("100")


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


class DiscountCardType(HiveFirmCatalog):
    def before_insert(self):
        # The code always comes from the counter; a copied or caller given value is replaced.
        self.code = getseries("HF-DCTYPE-", 9)
        if len(self.code) > 9:
            frappe.throw(_("Вичерпано діапазон кодів видів дисконтних карток"))

    def validate(self):
        super().validate()
        self._check_title()
        if self.card_kind not in enums.ids("discount_card_kind"):
            frappe.throw(_("Не заповнено поле „Вид картки“"))
        if self.code_kind not in enums.ids("card_code_kind"):
            frappe.throw(_("Не заповнено поле „Вид коду“"))
        if self.card_kind == "fixed":
            self._check_fixed()
        else:
            self._check_accumulative()
        self._check_disabled_right()
        previous = self.get_doc_before_save()
        if previous and self.code != previous.code:
            frappe.throw(_("Код виду дисконтної картки змінювати не можна"))

    def _check_title(self):
        title = (self.title or "").strip()
        if not title:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        self.title = title
        clash = frappe.db.sql(
            "select name from `tabDiscount Card Type` where lower(title) = lower(%s) and name != %s limit 1",
            (title, self.name or ""),
        )
        if clash:
            frappe.throw(_("Вид дисконтної картки „{0}“ уже існує").format(title))

    def _check_fixed(self):
        self.accumulation_period = None
        self.set("scale", [])
        percent = _dec(self.fixed_percent)
        if percent <= 0 or percent > HUNDRED:
            frappe.throw(_("Вкажіть відсоток знижки від 0,01 до 100"))

    def _check_accumulative(self):
        self.fixed_percent = 0
        if not self.accumulation_period:
            frappe.throw(_("Вкажіть період накопичення"))
        if self.accumulation_period not in enums.ids("accumulation_period"):
            frappe.throw(_("Вкажіть період накопичення"))
        if not self.scale:
            frappe.throw(_("Додайте хоча б один рядок шкали знижок"))
        for row in self.scale:
            if _dec(row.threshold_amount) < 0:
                frappe.throw(_("Поріг не може бути від’ємним"))
            if not 0 <= _dec(row.percent) <= HUNDRED:
                frappe.throw(_("Відсоток знижки в шкалі має бути від 0 до 100"))
        rows = sorted(self.scale, key=lambda r: _dec(r.threshold_amount))
        seen = set()
        for row in rows:
            threshold = _dec(row.threshold_amount)
            if threshold in seen:
                frappe.throw(_("Поріг {0} повторюється").format(threshold))
            seen.add(threshold)
        if _dec(rows[0].threshold_amount) != 0:
            frappe.throw(_("Шкала повинна починатися з порогу 0"))
        for previous, row in zip(rows, rows[1:]):
            if _dec(row.percent) < _dec(previous.percent):
                frappe.throw(_("Відсоток для порогу {0} менший, ніж для попереднього").format(_dec(row.threshold_amount)))
        self.scale = rows
        for number, row in enumerate(self.scale, 1):
            row.idx = number

    def _check_disabled_right(self):
        previous = self.get_doc_before_save()
        marking = (previous and self.disabled != previous.disabled) or (not previous and self.disabled)
        if marking and "Адміністратор" not in frappe.get_roles() and frappe.session.user != "Administrator":
            frappe.throw(_("Позначати вид дисконтної картки на видалення може лише адміністратор"), frappe.PermissionError)
