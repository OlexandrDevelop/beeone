"""Automatic discount catalog: docs/ціноутворення/автоматичні-знижки.md."""
from decimal import Decimal
import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.utils import get_time
from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.pricing import enums

HUNDRED = Decimal("100")
NUMERIC_KINDS = ("document_amount", "item_quantity")
DAY_START = get_time("00:00:00")
DAY_END = get_time("23:59:59")


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


class AutomaticDiscount(HiveFirmCatalog):
    def before_insert(self):
        # The code always comes from the counter; a copied or caller given value is replaced.
        self.code = getseries("HF-AUTODISC-", 9)
        if len(self.code) > 9:
            frappe.throw(_("Вичерпано діапазон кодів автоматичних знижок"))

    def validate(self):
        super().validate()
        self._check_title()
        self._check_value()
        self._check_dates()
        self._check_scope()
        self._check_conditions()
        self._check_schedule()
        previous = self.get_doc_before_save()
        if previous and self.code != previous.code:
            frappe.throw(_("Код автоматичної знижки змінювати не можна"))

    def _check_title(self):
        title = (self.title or "").strip()
        if not title:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        self.title = title
        clash = frappe.db.sql(
            "select name from `tabAutomatic Discount` where lower(title) = lower(%s) and name != %s limit 1",
            (title, self.name or ""),
        )
        if clash:
            frappe.throw(_("Автоматична знижка „{0}“ уже існує").format(title))

    def _check_value(self):
        if self.assignment == "percent":
            self.amount = 0
            if not 0 < _dec(self.percent) <= HUNDRED:
                frappe.throw(_("Вкажіть відсоток знижки від 0,01 до 100"))
        elif self.assignment == "amount":
            self.percent = 0
            if _dec(self.amount) <= 0:
                frappe.throw(_("Вкажіть суму знижки"))

    def _check_dates(self):
        if self.start_date and self.end_date and str(self.start_date) > str(self.end_date):
            frappe.throw(_("Початок дії знижки пізніший за кінець"))

    def _check_scope(self):
        if self.scope_kind != "listed_items":
            self.set("scope", [])
            return
        if not self.scope:
            frappe.throw(_("Вкажіть товари, на які діє знижка"))
        seen = {}
        for number, row in enumerate(self.scope, 1):
            row.idx = number
            if not row.item_or_group:
                frappe.throw(_("Не заповнено колонку „Номенклатура / категорія“ у рядку {0}").format(number))
            if row.item_type == "Item Category":
                if row.item_variant:
                    frappe.throw(_("Характеристику не можна вказати для категорії (рядок {0})").format(number))
            elif row.item_variant:
                owner = frappe.db.get_value("Item Variant", row.item_variant, "item")
                if owner != row.item_or_group:
                    frappe.throw(_("Характеристика „{0}“ не належить номенклатурі „{1}“ (рядок {2})").format(
                        row.item_variant, row.item_or_group, number))
            key = (row.item_type, row.item_or_group, row.item_variant or "")
            if key in seen:
                frappe.throw(_("Рядок {0} повторює рядок {1}").format(number, seen[key]))
            seen[key] = number

    def _check_conditions(self):
        for number, row in enumerate(self.conditions, 1):
            row.idx = number
            kind = row.condition_kind
            if kind not in enums.ids("discount_condition_kind"):
                frappe.throw(_("Не заповнено колонку „Вид умови“ у рядку {0}").format(number))
            if kind in NUMERIC_KINDS:
                row.segment = None
                row.card_type = None
                if row.comparison not in enums.ids("comparison_kind"):
                    frappe.throw(_("Не заповнено колонку „Порівняння“ у рядку {0}").format(number))
                # A row never given a value (None) is a freshly added one; an explicit 0 is rejected.
                if row.value is not None and _dec(row.value) <= 0:
                    frappe.throw(_("Вкажіть значення умови в рядку {0}").format(number))
                continue
            row.comparison = None
            row.value = 0
            if kind == "counterparty_segment":
                row.card_type = None
                if not row.segment:
                    frappe.throw(_("Вкажіть сегмент у рядку {0}").format(number))
            else:
                row.segment = None
                if not row.card_type:
                    frappe.throw(_("Вкажіть вид картки в рядку {0}").format(number))

    def _check_schedule(self):
        spans = []
        for number, row in enumerate(self.schedule, 1):
            row.idx = number
            start = get_time(row.time_from) if row.time_from else None
            end = get_time(row.time_to) if row.time_to else None
            if start and end and start >= end:
                frappe.throw(_("Початок інтервалу пізніший за кінець у рядку {0}").format(number))
            spans.append((number, row.weekday, start or DAY_START, end or DAY_END))
        for index, (first, day, start, end) in enumerate(spans):
            for second, other_day, other_start, other_end in spans[index + 1:]:
                if day and day == other_day and start < other_end and other_start < end:
                    frappe.throw(_("Інтервали рядків {0} і {1} перетинаються").format(first, second))
