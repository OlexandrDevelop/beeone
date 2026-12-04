# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for ZAR-036: amount, percent, expense attributes of Planned Earnings and the slices
``beeone_app.payroll.planned`` (``planned_on``, ``current_salary``, ``has_planned``, ``salary_history``, ``warning_text``).

Source of truth: docs/зарплата/планові-нарахування.md («Форма запису: поведінка полів» › Сума / ставка; Відсоток;
Підрозділ витрат, Напрям діяльності, Стаття витрат; «Контроль»; «Типові запити»). Where the task text and the docs
leave room (decisions):
- D1 Every record belongs to a NEW employee and new kinds, so the dates of the spec (2026-01-01 …) never collide on
  the shared stack. The employees have no Employee History (no work-period restriction, see ZAR-035 D1).
- D2 ``planned_on(employee, date)`` returns a list of dicts with at least ``earning_kind``, ``amount``, ``percent``
  and ``period`` (the latest record of each kind on the date, only ``is_active = 1``).
- D3 ``current_salary`` returns ``Decimal``: the amount of the active record of a kind whose calc method is
  ``salary``; 0 without one. ``salary_history(employee)`` returns a list of dicts ``{"period", "amount"}`` of the
  ``salary`` kinds in ascending order of dates.
- D4 ``planned_earnings_form.visible_fields(doc)`` additionally contains ``cost_department`` / ``business_line``
  when the system has more than one department / business line (the test creates two of each, so the check does not
  depend on the data of the shared stack). The «at most one» side is not checkable on a shared stack: deferred.
- D5 The choice filters of ``cost_department``, ``business_line``, ``income_expense_item`` are the registered
  ``@choice`` filters seen through ``beeone_app.core.api.choice_filters`` and applied with ``frappe.get_all``.
- D6 The mandatory/range errors without a text in the docs (negative amount, zero percent for a percent method) are
  checked as ``frappe.ValidationError`` (MandatoryError is its subclass); the texts given in the docs are exact.

Deferred (objects belong to other tasks): the warning in the Payroll Accrual document (ZAR-0xx) — only
``warning_text`` is tested here, as the task says.
"""

from decimal import Decimal

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.core import api
from beeone_app.tests import forms as form_helpers
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_business_unit
from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
from beeone_app.tests.factories.payroll import (
    make_earning_deduction_kind,
    make_employee,
    make_planned_earnings,
)

DOCTYPE = "Planned Earnings"
KIND = "Earning Deduction Kind"
PERCENT_ERROR = "Відсоток поза діапазоном 0…100"


def _kind_by_code(code):
    name = frappe.db.get_value(KIND, {"code": code}, "name")
    if not name:
        raise AssertionError(f"Predefined earning kind '{code}' is missing")
    return name


def _salary_kind():
    return make_earning_deduction_kind(calc_method="salary").name


def _fixed_kind():
    return make_earning_deduction_kind(calc_method="fixed").name


def _record(**values):
    return make_planned_earnings(**values)


class TestZar036PlannedEarningsValues(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.addCleanup(setattr, frappe.local, "lang", previous_lang)
        self.addCleanup(clear_settings_cache)

    def set_option(self, name, value):
        frappe.db.set_single_value("BeeOne Settings", name, value)
        clear_settings_cache()

    def assertRejected(self, fn, text=None):
        with self.assertRaises(frappe.ValidationError) as ctx:
            fn()
        if text:
            self.assertIn(text, str(ctx.exception))

    def _form(self):
        from beeone_app.payroll.doctype.planned_earnings import planned_earnings_form

        return planned_earnings_form

    def _planned(self):
        from beeone_app.payroll import planned

        return planned

    def _allowed(self, doctype, fieldname):
        doc = form_helpers.new(DOCTYPE)
        filters = api.choice_filters(doc, fieldname)
        return set(frappe.get_all(doctype, filters=filters, pluck="name", limit_page_length=0))

    # ------------------------------------------------------------------ amount
    def test_amount_required_for_salary(self):
        employee = make_employee().name
        self.assertRejected(
            lambda: _record(
                employee=employee, earning_kind=_kind_by_code("salary"), amount=0, period="2026-03-01"
            ),
            "Вкажіть суму для виду „Оклад“",
        )

    def test_amount_required_for_fixed_and_hourly(self):
        employee = make_employee().name
        kind = _fixed_kind()
        title = frappe.db.get_value(KIND, kind, "title")
        self.assertRejected(
            lambda: _record(employee=employee, earning_kind=kind, amount=0, period="2026-03-01"),
            f"Вкажіть суму для виду „{title}“",
        )
        self.set_option("use_time_tracking", 1)
        self.assertRejected(
            lambda: _record(
                employee=employee, earning_kind=_kind_by_code("hourly_pay"), amount=0, period="2026-03-01"
            ),
            "Вкажіть суму для виду „Погодинна оплата“",
        )

    def test_amount_zero_ok_when_not_active(self):
        employee = make_employee().name
        doc = _record(employee=employee, earning_kind=_salary_kind(), amount=0, is_active=0, period="2026-03-01")
        self.assertTrue(doc.name)

    def test_amount_zero_ok_for_piecework(self):
        self.set_option("use_piecework", 1)
        employee = make_employee().name
        doc = _record(
            employee=employee, earning_kind=_kind_by_code("piecework_pay"), amount=0, period="2026-03-01"
        )
        self.assertTrue(doc.name)

    def test_amount_default_zero(self):
        doc = form_helpers.new(DOCTYPE)
        self.assertEqual(doc.amount or 0, 0)
        self.assertEqual(doc.percent or 0, 0)

    def test_amount_negative_rejected(self):
        employee = make_employee().name
        self.assertRejected(lambda: _record(employee=employee, earning_kind=_salary_kind(), amount=-1))

    def test_amount_visible_for_piecework_and_hidden_for_percent(self):
        self.set_option("use_piecework", 1)
        form = self._form()
        piece = form_helpers.new(DOCTYPE, earning_kind=_kind_by_code("piecework_pay"), amount=0)
        self.assertIn("amount", form.visible_fields(piece))
        percent = form_helpers.new(DOCTYPE, earning_kind=_kind_by_code("sales_bonus"), percent=5)
        self.assertNotIn("amount", form.visible_fields(percent))

    # ----------------------------------------------------------------- percent
    def test_percent_required_for_sales_percent(self):
        employee = make_employee().name
        self.assertRejected(
            lambda: _record(
                employee=employee, earning_kind=_kind_by_code("sales_bonus"), amount=0, percent=0, period="2026-03-01"
            )
        )

    def test_percent_required_for_percent_of_base(self):
        employee = make_employee().name
        base = make_earning_deduction_kind(calc_method="salary")
        kind = make_earning_deduction_kind(
            calc_method="percent_of_base", calc_order=base.calc_order + 1, base_kinds=[{"base_kind": base.name}]
        ).name
        self.assertRejected(lambda: _record(employee=employee, earning_kind=kind, amount=0, percent=0))
        self.assertTrue(_record(employee=employee, earning_kind=kind, amount=0, percent=12.5).name)

    def test_percent_range(self):
        kind = _kind_by_code("sales_bonus")
        ok = _record(employee=make_employee().name, earning_kind=kind, amount=0, percent=100, period="2026-03-01")
        self.assertEqual(float(ok.percent), 100)
        self.assertRejected(
            lambda: _record(employee=make_employee().name, earning_kind=kind, amount=0, percent=101),
            PERCENT_ERROR,
        )
        self.assertRejected(
            lambda: _record(employee=make_employee().name, earning_kind=kind, amount=0, percent=-1),
            PERCENT_ERROR,
        )

    def test_percent_hidden_for_salary(self):
        form = self._form()
        doc = form_helpers.new(DOCTYPE, earning_kind=_kind_by_code("salary"), amount=1000, percent=0)
        self.assertNotIn("percent", form.visible_fields(doc))
        self.assertIn("amount", form.visible_fields(doc))

    # -------------------------------------------------------- expense attributes
    def test_cost_department_must_be_department(self):
        employee = make_employee().name
        warehouse = make_business_unit(unit_type="warehouse").name
        department = make_business_unit(unit_type="department").name
        kind = _salary_kind()
        self.assertRejected(lambda: _record(employee=employee, earning_kind=kind, cost_department=warehouse))
        doc = _record(employee=employee, earning_kind=kind, cost_department=department)
        self.assertEqual(doc.cost_department, department)
        allowed = self._allowed("Business Unit", "cost_department")
        self.assertIn(department, allowed)
        self.assertNotIn(warehouse, allowed)

    def test_business_line_not_marked_for_deletion(self):
        employee = make_employee().name
        marked = make_business_line(deletion_mark=1).name
        live = make_business_line().name
        self.assertRejected(lambda: _record(employee=employee, earning_kind=_salary_kind(), business_line=marked))
        doc = _record(employee=employee, earning_kind=_salary_kind(), business_line=live)
        self.assertEqual(doc.business_line, live)
        allowed = self._allowed("Business Line", "business_line")
        self.assertIn(live, allowed)
        self.assertNotIn(marked, allowed)

    def test_item_must_be_expense(self):
        employee = make_employee().name
        revenue = make_income_expense_item(item_kind="income", expense_class=None, expense_element=None)
        expense = make_income_expense_item()
        self.assertRejected(
            lambda: _record(employee=employee, earning_kind=_salary_kind(), income_expense_item=revenue.name),
            f"Стаття „{revenue.title}“ не є статтею витрат",
        )
        doc = _record(employee=employee, earning_kind=_salary_kind(), income_expense_item=expense.name)
        self.assertEqual(doc.income_expense_item, expense.name)
        allowed = self._allowed("Income Expense Item", "income_expense_item")
        self.assertIn(expense.name, allowed)
        self.assertNotIn(revenue.name, allowed)

    def test_defaults_empty(self):
        doc = form_helpers.new(DOCTYPE)
        self.assertFalse(doc.cost_department)
        self.assertFalse(doc.business_line)
        self.assertFalse(doc.income_expense_item)
        saved = _record(employee=make_employee().name)
        self.assertFalse(saved.cost_department)
        self.assertFalse(saved.business_line)
        self.assertFalse(saved.income_expense_item)

    def test_departments_and_lines_visible_when_several(self):
        make_business_unit(unit_type="department")
        make_business_unit(unit_type="department")
        make_business_line()
        make_business_line()
        doc = form_helpers.new(DOCTYPE, earning_kind=_kind_by_code("salary"), amount=1000)
        visible = self._form().visible_fields(doc)
        self.assertIn("cost_department", visible)
        self.assertIn("business_line", visible)

    # ------------------------------------------------------------------ slices
    def _history(self):
        """An employee with the salary 15000 from 2026-01-01, 20000 from 2026-03-01 and a 1000 fixed bonus."""
        employee = make_employee().name
        salary, fixed = _salary_kind(), _fixed_kind()
        _record(employee=employee, earning_kind=salary, period="2026-01-01", amount=15000)
        _record(employee=employee, earning_kind=salary, period="2026-03-01", amount=20000)
        _record(employee=employee, earning_kind=fixed, period="2026-02-01", amount=1000)
        return employee, salary, fixed

    def _amounts(self, rows):
        return {row["earning_kind"]: float(row["amount"]) for row in rows}

    def test_planned_on_latest_per_kind(self):
        employee, salary, fixed = self._history()
        planned = self._planned()
        self.assertEqual(self._amounts(planned.planned_on(employee, "2026-03-15")), {salary: 20000, fixed: 1000})
        self.assertEqual(self._amounts(planned.planned_on(employee, "2026-02-15")), {salary: 15000, fixed: 1000})
        self.assertEqual(self._amounts(planned.planned_on(employee, "2026-01-15")), {salary: 15000})
        self.assertEqual(planned.planned_on(employee, "2025-12-31"), [])

    def test_planned_on_excludes_inactive(self):
        employee, salary, fixed = self._history()
        _record(employee=employee, earning_kind=fixed, period="2026-03-01", amount=0, is_active=0)
        planned = self._planned()
        self.assertEqual(self._amounts(planned.planned_on(employee, "2026-03-15")), {salary: 20000})
        self.assertEqual(self._amounts(planned.planned_on(employee, "2026-02-28")), {salary: 15000, fixed: 1000})

    def test_current_salary(self):
        employee, _, _ = self._history()
        planned = self._planned()
        value = planned.current_salary(employee, "2026-03-15")
        self.assertIsInstance(value, Decimal)
        self.assertEqual(value, Decimal("20000"))
        self.assertEqual(planned.current_salary(employee, "2026-02-15"), Decimal("15000"))
        self.assertEqual(planned.current_salary(make_employee().name, "2026-03-15"), Decimal("0"))

    def test_current_salary_zero_after_stop(self):
        employee, salary, _ = self._history()
        _record(employee=employee, earning_kind=salary, period="2026-04-01", amount=0, is_active=0)
        self.assertEqual(self._planned().current_salary(employee, "2026-04-10"), Decimal("0"))

    def test_has_planned_month_end(self):
        employee = make_employee().name
        _record(employee=employee, earning_kind=_salary_kind(), period="2026-03-20", amount=100)
        planned = self._planned()
        self.assertTrue(planned.has_planned(employee, 2026, 3))
        self.assertFalse(planned.has_planned(employee, 2026, 2))
        self.assertTrue(planned.has_planned(employee, 2026, 4))

    def test_has_planned_false_when_stopped(self):
        employee = make_employee().name
        kind = _salary_kind()
        _record(employee=employee, earning_kind=kind, period="2026-03-01", amount=100)
        _record(employee=employee, earning_kind=kind, period="2026-04-15", amount=0, is_active=0)
        planned = self._planned()
        self.assertTrue(planned.has_planned(employee, 2026, 3))
        self.assertFalse(planned.has_planned(employee, 2026, 4))

    def test_salary_history_order(self):
        employee = make_employee().name
        salary = _salary_kind()
        _record(employee=employee, earning_kind=salary, period="2026-03-01", amount=20000)
        _record(employee=employee, earning_kind=salary, period="2026-01-01", amount=15000)
        _record(employee=employee, earning_kind=salary, period="2026-06-01", amount=25000)
        _record(employee=employee, earning_kind=_fixed_kind(), period="2026-02-01", amount=1000)
        rows = self._planned().salary_history(employee)
        self.assertEqual(
            [(str(row["period"]), float(row["amount"])) for row in rows],
            [("2026-01-01", 15000), ("2026-03-01", 20000), ("2026-06-01", 25000)],
        )

    def test_warning_text(self):
        employee = make_employee()
        title = frappe.db.get_value("Employee", employee.name, "title")
        self.assertTrue(title.startswith("Іваненко П. О. ("), title)
        self.assertEqual(
            self._planned().warning_text(employee.name),
            f"Для співробітника „{title}“ немає планових нарахувань",
        )
