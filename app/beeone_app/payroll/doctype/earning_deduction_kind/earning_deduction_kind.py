# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Earning Deduction Kind catalog (ZAR-030)."""

import re

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from beeone_app.company.settings import is_enabled
from beeone_app.core.catalog import BeeOneCatalog

CODE_PATTERN = re.compile(r"^[a-z0-9_]+$")
METHODS_BY_CLASS = {
    "accrual": ("fixed", "salary", "hourly", "piecework", "sales_percent", "percent_of_base", "manual", "indexation"),
    "deduction": ("fixed", "percent_of_base", "manual", "pit", "military_levy"),
    "employer_contribution": ("ssc",),
}
TAX_METHODS = ("pit", "military_levy", "ssc")
RATE_METHODS = TAX_METHODS + ("sales_percent", "percent_of_base")
PAYEE_METHODS = ("fixed", "percent_of_base", "manual")
USAGE_TABLES = ("Payroll Accrual Item", "Payroll Accrual Deduction", "Payroll Accrual Contribution")


class EarningDeductionKind(BeeOneCatalog):
    """Catalog of earnings, deductions and employer contributions."""

    def _set_defaults(self):
        # The class has a form default (accrual), but a record saved through the
        # API must still state it explicitly: remember whether it was supplied
        # before Frappe merges the defaults in.
        self._class_supplied = bool(self.get("earning_class"))
        super()._set_defaults()

    def before_insert(self):
        self._validate_code()

    def validate(self):
        self._validate_class_supplied()
        super().validate()
        self._validate_code()
        self._validate_title()
        self._validate_predefined()
        self._validate_class_change()
        self._validate_method()
        self._validate_flags()
        self._validate_item()
        self._validate_payee()
        self._fill_rate_dates()
        self._validate_rates()
        self._validate_base_kinds()
        self._validate_calc_order()

    def on_trash(self):
        if self.is_predefined:
            frappe.throw(_("Предвизначений вид не можна видаляти"))

    def _db_values(self):
        if self.is_new():
            return None
        return frappe.db.get_value(
            self.doctype, self.name, ["code", "earning_class", "calc_method", "is_predefined"], as_dict=True
        )

    def _validate_code(self):
        code = self.get("code")
        if not code:
            return
        if not CODE_PATTERN.match(code):
            frappe.throw(_("Код може містити лише латинські малі літери, цифри та _"))
        if self.is_new() and frappe.db.exists(self.doctype, code):
            frappe.throw(_("Вид з кодом „{0}“ уже існує").format(code))

    def _validate_title(self):
        title = self.get("title")
        if not title:
            return
        duplicate = frappe.db.exists(
            self.doctype, {"title": title, "deletion_mark": 0, "name": ("!=", self.name or "")}
        )
        if duplicate and not self.get("deletion_mark"):
            frappe.throw(_("Вид з назвою „{0}“ уже існує").format(title))

    def _validate_predefined(self):
        before = self._db_values()
        if before and before.is_predefined:
            for field in ("code", "earning_class", "calc_method"):
                if self.get(field) != before.get(field):
                    frappe.throw(_("Для предвизначеного виду поле „{0}“ змінювати не можна").format(
                        _(self.meta.get_label(field))))
        if self.is_predefined and self.deletion_mark:
            frappe.throw(_("Предвизначений вид не можна позначити на видалення"))

    def _validate_class_change(self):
        before = self._db_values()
        if not before or before.earning_class == self.earning_class:
            return
        for table in USAGE_TABLES:
            if frappe.db.exists(table, {"earning_kind": self.name}):
                frappe.throw(_("Вид використовується в документах"))

    def _validate_method(self):
        earning_class, method = self.earning_class, self.calc_method
        if method not in METHODS_BY_CLASS.get(earning_class, ()):
            frappe.throw(
                _("Спосіб розрахунку „{0}“ не відповідає класу „{1}“").format(_(method or ""), _(earning_class or ""))
            )
        before = self._db_values()
        if before and before.calc_method == method:
            return
        if method == "piecework" and not is_enabled("use_piecework"):
            frappe.throw(_("Відрядна оплата потребує опції „Відрядні наряди“"))
        if method == "hourly" and not is_enabled("use_time_tracking"):
            frappe.throw(_("Погодинна оплата потребує опції „Облік робочого часу“"))

    def _validate_flags(self):
        if self.get("income_code") and (self.earning_class != "accrual" or not re.fullmatch(r"[1-9][0-9]{2}", self.income_code)):
            frappe.throw(_("Income code must be a three-digit code on an accrual kind"))
        if self.earning_class != "accrual" and (self.is_taxable or self.in_ssc_base or self.get("min_wage_excluded")
                                                or self.get("average_excluded") or self.get("bonus_period")):
            frappe.throw(_("Ознака застосовується лише до нарахувань"))

    def _validate_item(self):
        item = self.get("income_expense_item")
        if item:
            row = frappe.db.get_value(
                "Income Expense Item", item, ["title", "item_kind", "deletion_mark"], as_dict=True
            )
            if row and (row.item_kind != "expense" or row.deletion_mark):
                frappe.throw(_("Стаття „{0}“ не є статтею витрат").format(row.title))
        elif self.earning_class in ("accrual", "employer_contribution"):
            frappe.throw(_("Стаття доходів і витрат обов'язкова для класу „{0}“").format(_(self.earning_class)))

    def _validate_payee(self):
        if self.code == "writ_deduction" and self.is_predefined:
            return  # recipient is recorded on each writ deduction, never on this shared kind
        if self.earning_class == "deduction" and self.calc_method in PAYEE_METHODS and not self.payee:
            frappe.throw(_("Вкажіть отримувача утримання"))

    def _validate_calc_order(self):
        order = self.calc_order
        if order is None or not 1 <= order <= 999:
            frappe.throw(_("Порядок розрахунку має бути в межах від 1 до 999"))
        for row in self.get("base_kinds") or []:
            base_order = frappe.db.get_value(self.doctype, row.base_kind, "calc_order")
            if base_order is not None and order <= base_order:
                frappe.throw(_("Вид „{0}“ розраховується раніше за вид своєї бази").format(self.title))

    def _fill_rate_dates(self):
        for row in self.get("rates") or []:
            if not row.get("valid_from"):
                row.valid_from = f"{getdate(nowdate()).year}-01-01"

    def _validate_rates(self):
        method = self.calc_method
        rows = self.get("rates") or []
        if method not in RATE_METHODS:
            return
        if method in TAX_METHODS and not rows:
            frappe.throw(_("Вкажіть хоча б одну ставку"))
        seen = set()
        for number, row in enumerate(rows, 1):
            day = getdate(row.valid_from)
            if day in seen:
                frappe.throw(_("Дата {0} повторюється").format(day.strftime("%d.%m.%Y")))
            seen.add(day)
            if not 0 <= flt(row.rate_percent) <= 100:
                frappe.throw(_("Ставка в рядку {0} поза діапазоном 0…100").format(number))
            if method in ("pit", "military_levy"):
                # the bounds do not apply to PIT / military levy (docs); other methods keep what was saved (ZAR-030)
                row.min_base = None
                row.max_base = None
                continue
            if method != "ssc":
                continue
            for field in ("min_base", "max_base"):
                if row.get(field) is not None and flt(row.get(field)) < 0:
                    frappe.throw(_("База в рядку {0} не може бути від'ємною").format(number))
            if row.min_base and row.max_base and flt(row.max_base) <= flt(row.min_base):
                frappe.throw(_("Максимальна база не більша за мінімальну (рядок {0})").format(number))

    def _validate_base_kinds(self):
        rows = self.get("base_kinds") or []
        if self.calc_method != "percent_of_base":
            return
        if not rows:
            frappe.throw(_("Вкажіть хоча б один вид бази розрахунку"))
        own = self.name or self.code
        seen = set()
        for row in rows:
            name = row.base_kind
            if name == own:
                frappe.throw(_("Вид „{0}“ не може входити у власну базу").format(self.title))
            if name in seen:
                frappe.throw(_("Вид „{0}“ повторюється в базі розрахунку").format(name))
            seen.add(name)
            if frappe.db.get_value(self.doctype, name, "earning_class") != "accrual":
                frappe.throw(_("У базу можна включати лише нарахування"))
        pending = list(seen)
        visited = set()
        while pending:
            name = pending.pop()
            if name in visited:
                continue
            visited.add(name)
            for base in frappe.get_all("Earning Deduction Base", filters={"parent": name, "parenttype": self.doctype},
                                       pluck="base_kind"):
                if base == own:
                    frappe.throw(_("Цикл у базі розрахунку"))
                pending.append(base)

    def _validate_class_supplied(self):
        if not self.is_new() or getattr(self, "_class_supplied", True):
            return
        frappe.throw(
            _("Value missing for: {0}").format(_(self.meta.get_label("earning_class"))),
            frappe.MandatoryError,
        )
