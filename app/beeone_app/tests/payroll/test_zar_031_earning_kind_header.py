# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Header behavior of Earning Deduction Kind (ZAR-031), docs/зарплата/види-нарахувань-і-утримань.md
(section «Поведінка полів › Шапка», «Перевірки при записі»).

Acceptance criteria:
- AC1: ZAR-031 реалізовано відповідно до docs.
- AC2: Усі тести цього файлу проходять (кожен ≤ 20 с), і повторно на тому ж стеку.

Deferred without stubs (the objects do not exist yet, they belong to other tasks):
- predefined Tax Kind records «pit», «military_levy», «ssc» and predefined Income Expense Items
  «payroll», «social_contributions» (ZAR-033 / buhoblik, finance data): `tax` auto-fill,
  «Для способу „{с}“ має бути податок „{п}“», default expense item, tax required for pit/ssc;
- the planned accruals document (ZAR-034): deletion mark of a kind used in planned accruals.
"""

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tests import forms as form_helpers
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.counterparties import make_counterparty
from beeone_app.tests.factories.finance import make_income_expense_item
from beeone_app.tests.factories.payroll import (
    add_accrual_row,
    make_earning_deduction_kind,
    make_payroll_accrual,
    make_working_employee,
)

DOCTYPE = "Earning Deduction Kind"
CODE_FORMAT_ERROR = "Код може містити лише латинські малі літери, цифри та _"
ONLY_ACCRUALS_ERROR = "Ознака застосовується лише до нарахувань"
PAYEE_ERROR = "Вкажіть отримувача утримання"
PIECEWORK_ERROR = "Відрядна оплата потребує опції „Відрядні наряди“"
HOURLY_ERROR = "Погодинна оплата потребує опції „Облік робочого часу“"
USED_ERROR = "Вид використовується в документах"


def _tag():
    return make_tag().lower()


def _deduction(**values):
    """A deduction of a fixed amount with a payee; no expense item is needed."""
    data = {
        "earning_class": "deduction",
        "calc_method": "fixed",
        "calc_order": 90,
        "is_taxable": 0,
        "in_ssc_base": 0,
        "income_expense_item": None,
        "payee": make_counterparty().name,
    }
    data.update(values)
    return make_earning_deduction_kind(**data)


def _build(**values):
    """An unsaved kind (no factory defaults beyond what is given)."""
    data = {
        "doctype": DOCTYPE,
        "code": f"k_{_tag()}",
        "title": f"Вид {make_tag()}",
        "earning_class": "accrual",
        "calc_method": "fixed",
        "calc_order": 10,
    }
    if "income_expense_item" not in values:
        data["income_expense_item"] = make_income_expense_item().name
    data.update(values)
    return frappe.get_doc(data)


class TestZar031EarningKindHeader(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.addCleanup(setattr, frappe.local, "lang", previous_lang)
        self.addCleanup(clear_settings_cache)

    def set_option(self, name, value):
        frappe.db.set_single_value("BeeOne Settings", name, value)
        clear_settings_cache()

    def assertRejected(self, fn, text):
        with self.assertRaises(frappe.ValidationError) as ctx:
            fn()
        self.assertIn(text, str(ctx.exception))

    # ------------------------------------------------------------------ code
    def test_code_format_rejected(self):
        for code in ("Salary", "a-b"):
            self.assertRejected(lambda c=code: _build(code=c).insert(ignore_permissions=True), CODE_FORMAT_ERROR)
        self.assertTrue(_build(code=f"ok_1_{_tag()}").insert(ignore_permissions=True).name)

    def test_code_unique(self):
        code = f"bonus_{_tag()}"
        make_earning_deduction_kind(code=code)
        self.assertRejected(
            lambda: _build(code=code).insert(ignore_permissions=True),
            f"Вид з кодом „{code}“ уже існує",
        )

    def test_code_empty_on_copy(self):
        original = make_earning_deduction_kind()
        copy = form_helpers.copy(original)
        self.assertFalse(copy.code)

    # ----------------------------------------------------------------- title
    def test_title_unique_and_copy_suffix(self):
        title = f"Премія квартальна {make_tag()}"
        original = make_earning_deduction_kind(title=title)
        self.assertRejected(lambda: _build(title=title).insert(ignore_permissions=True), title)
        self.assertEqual(form_helpers.copy(original).title, f"{title} (копія)")

    def test_title_unique_ignores_marked(self):
        title = f"Надбавка {make_tag()}"
        first = make_earning_deduction_kind(title=title)
        first.deletion_mark = 1
        first.save(ignore_permissions=True)
        self.assertTrue(_build(title=title).insert(ignore_permissions=True).name)

    def test_title_required(self):
        with self.assertRaises(frappe.MandatoryError):
            _build(title=None).insert(ignore_permissions=True)

    # ----------------------------------------------------------------- class
    def test_new_kind_defaults(self):
        doc = form_helpers.new(DOCTYPE)
        self.assertEqual(doc.earning_class, "accrual")
        self.assertEqual(doc.calc_method, "fixed")
        self.assertEqual(doc.calc_order, 10)
        self.assertEqual((doc.is_taxable, doc.in_ssc_base), (1, 1))

    def test_class_change_resets_method(self):
        doc = form_helpers.new(DOCTYPE)
        form_helpers.change(doc, "earning_class", "employer_contribution")
        self.assertEqual(doc.calc_method, "ssc")
        form_helpers.change(doc, "earning_class", "deduction")
        self.assertEqual(doc.calc_method, "fixed")
        form_helpers.change(doc, "earning_class", "accrual")
        self.assertEqual(doc.calc_method, "fixed")

    def test_class_change_clears_incompatible_refs(self):
        doc = form_helpers.new(DOCTYPE, income_expense_item=make_income_expense_item().name)
        form_helpers.change(doc, "earning_class", "deduction")
        self.assertFalse(doc.income_expense_item)
        doc.payee = make_counterparty().name
        form_helpers.change(doc, "earning_class", "accrual")
        self.assertFalse(doc.payee)

    def test_class_change_blocked_when_used(self):
        kind = make_earning_deduction_kind()
        accrual = make_payroll_accrual()
        # the row takes an employee working in the organization of the accrual (ZAR-049)
        add_accrual_row(accrual, make_working_employee(organization=accrual.organization).name, kind.name, 1000)
        accrual.save(ignore_permissions=True)
        kind.reload()
        kind.earning_class = "deduction"
        kind.calc_method = "fixed"
        kind.income_expense_item = None
        kind.payee = make_counterparty().name
        self.assertRejected(lambda: kind.save(ignore_permissions=True), USED_ERROR)

    def test_class_change_allowed_when_unused(self):
        kind = make_earning_deduction_kind()
        kind.earning_class = "deduction"
        kind.calc_method = "fixed"
        kind.income_expense_item = None
        kind.payee = make_counterparty().name
        kind.calc_order = 90
        kind.is_taxable = 0
        kind.in_ssc_base = 0
        kind.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value(DOCTYPE, kind.name, "earning_class"), "deduction")

    # ---------------------------------------------------------------- method
    def test_method_must_match_class(self):
        self.assertRejected(
            lambda: _deduction(calc_method="salary"),
            "Спосіб розрахунку „Оклад за відпрацьованим часом“ не відповідає класу „Утримання“",
        )

    def test_employer_contribution_only_ssc(self):
        for method in ("fixed", "salary", "pit"):
            self.assertRejected(
                lambda m=method: _build(earning_class="employer_contribution", calc_method=m, calc_order=100)
                .insert(ignore_permissions=True),
                "не відповідає класу „Внесок роботодавця“",
            )

    def test_accrual_rejects_deduction_methods(self):
        for method in ("pit", "military_levy", "ssc"):
            self.assertRejected(
                lambda m=method: _build(calc_method=m).insert(ignore_permissions=True),
                "не відповідає класу „Нарахування“",
            )

    def test_piecework_requires_option(self):
        self.set_option("use_piecework", 0)
        self.assertRejected(lambda: make_earning_deduction_kind(calc_method="piecework"), PIECEWORK_ERROR)
        self.set_option("use_piecework", 1)
        kind = make_earning_deduction_kind(calc_method="piecework")
        self.assertEqual(frappe.db.get_value(DOCTYPE, kind.name, "calc_method"), "piecework")

    def test_hourly_requires_option(self):
        self.set_option("use_time_tracking", 0)
        self.assertRejected(lambda: make_earning_deduction_kind(calc_method="hourly"), HOURLY_ERROR)
        self.set_option("use_time_tracking", 1)
        kind = make_earning_deduction_kind(calc_method="hourly")
        self.assertEqual(frappe.db.get_value(DOCTYPE, kind.name, "calc_method"), "hourly")

    # ----------------------------------------------------------------- flags
    def test_taxable_flags_only_for_accruals(self):
        for flag in ("is_taxable", "in_ssc_base"):
            self.assertRejected(lambda f=flag: _deduction(**{f: 1}), ONLY_ACCRUALS_ERROR)
        self.assertTrue(_deduction().name)

    # ------------------------------------------------------------------ item
    def test_item_must_be_expense(self):
        income = make_income_expense_item(item_kind="income", expense_class=None, expense_element=None)
        self.assertRejected(
            lambda: make_earning_deduction_kind(income_expense_item=income.name),
            f"Стаття „{income.title}“ не є статтею витрат",
        )

    def test_item_required_for_accrual_and_contribution(self):
        self.assertRejected(lambda: _build(income_expense_item=None).insert(ignore_permissions=True), "Стаття")
        self.assertRejected(
            lambda: _build(
                earning_class="employer_contribution", calc_method="ssc", calc_order=100, income_expense_item=None
            ).insert(ignore_permissions=True),
            "Стаття",
        )

    def test_item_not_needed_for_deduction(self):
        self.assertTrue(_deduction().name)

    # ----------------------------------------------------------------- payee
    def test_payee_required_for_other_deduction(self):
        for method in ("fixed", "percent_of_base", "manual"):
            self.assertRejected(lambda m=method: _deduction(calc_method=m, payee=None), PAYEE_ERROR)
        self.assertTrue(_deduction().name)

    # ------------------------------------------------------------ calc_order
    def test_calc_order_defaults(self):
        doc = form_helpers.new(DOCTYPE)
        self.assertEqual(doc.calc_order, 10)
        form_helpers.change(doc, "earning_class", "deduction")
        self.assertEqual(doc.calc_order, 90)
        form_helpers.change(doc, "calc_method", "pit")
        self.assertEqual(doc.calc_order, 80)
        form_helpers.change(doc, "calc_method", "military_levy")
        self.assertEqual(doc.calc_order, 80)
        form_helpers.change(doc, "calc_method", "manual")
        self.assertEqual(doc.calc_order, 90)
        form_helpers.change(doc, "earning_class", "employer_contribution")
        self.assertEqual(doc.calc_order, 100)
        form_helpers.change(doc, "earning_class", "accrual")
        self.assertEqual(doc.calc_order, 10)

    def test_calc_order_range(self):
        for value in (0, 1000):
            self.assertRejected(lambda v=value: _build(calc_order=v).insert(ignore_permissions=True), "999")
        for value in (1, 999):
            self.assertTrue(_build(calc_order=value).insert(ignore_permissions=True).name)

    def test_calc_order_before_base_rejected(self):
        base = make_earning_deduction_kind(title=f"Оклад {make_tag()}", calc_order=10)
        title = f"Надбавка 10% {make_tag()}"
        self.assertRejected(
            lambda: make_earning_deduction_kind(
                title=title, calc_method="percent_of_base", calc_order=10, base_kinds=[{"base_kind": base.name}]
            ),
            f"Вид „{title}“ розраховується раніше за вид своєї бази",
        )
        later = make_earning_deduction_kind(
            title=title, calc_method="percent_of_base", calc_order=11, base_kinds=[{"base_kind": base.name}]
        )
        self.assertEqual(frappe.db.get_value(DOCTYPE, later.name, "calc_order"), 11)

    # -------------------------------------------------------- deletion mark
    def test_deletion_mark_blocked_for_predefined(self):
        kind = make_earning_deduction_kind(is_predefined=1)
        kind.deletion_mark = 1
        with self.assertRaises(frappe.ValidationError):
            kind.save(ignore_permissions=True)
        with self.assertRaises(frappe.ValidationError):
            frappe.delete_doc(DOCTYPE, kind.name, ignore_permissions=True)

    def test_deletion_mark_blocked_when_used(self):
        kind = make_earning_deduction_kind()
        accrual = make_payroll_accrual()
        # the row takes an employee working in the organization of the accrual (ZAR-049)
        add_accrual_row(accrual, make_working_employee(organization=accrual.organization).name, kind.name, 1000)
        accrual.save(ignore_permissions=True)
        with self.assertRaises(frappe.ValidationError):
            frappe.delete_doc(DOCTYPE, kind.name, ignore_permissions=True)

    def test_deletion_mark_allowed_for_free_kind(self):
        kind = make_earning_deduction_kind()
        kind.deletion_mark = 1
        kind.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value(DOCTYPE, kind.name, "deletion_mark"), 1)

    # ------------------------------------------------------------ predefined
    def test_predefined_code_and_method_readonly(self):
        kind = make_earning_deduction_kind(is_predefined=1)
        for field, value in (
            ("code", f"x_{_tag()}"),
            ("earning_class", "deduction"),
            ("calc_method", "manual"),
        ):
            kind.reload()
            kind.set(field, value)
            with self.assertRaises(frappe.ValidationError, msg=field):
                kind.save(ignore_permissions=True)
        kind.reload()
        kind.title = f"Нова назва {make_tag()}"
        kind.save(ignore_permissions=True)
