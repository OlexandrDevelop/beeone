# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""ZAR-051: Payroll Accrual — algorithm А1 «Заповнення» and «Підібрати співробітників».

Source of truth: docs/зарплата/нарахування-зарплати.md (Алгоритми › А1; Поведінка полів › ТЧ «Нарахування»).

Contract fixed by the tests (the docs give no Python interface; Developer builds on it):
- ``beeone_app.payroll.accrual_fill.fill_accruals(doc)`` fills ``doc.accruals`` in place (no save) and returns the
  list of warning texts (``beeone_app.payroll.planned.warning_text``) of the employees without planned earnings;
- ``beeone_app.payroll.accrual_fill.add_employees(doc, employees)`` is «Підібрати співробітників»: appends rows by the
  same rule for the chosen employees only (employees who did not work in the month are not added) and returns the
  warnings too; an employee that already has rows is not duplicated;
- the plan is read with ``planned_on`` on the end of the month, or on the day of dismissal when the employee was
  dismissed within the month; ``rate`` = plan ``amount``; planned records of the class «Утримання» are skipped;
- rows with ``is_manual = 1`` survive a refill unchanged, all the other rows are replaced; two fills in a row give
  the same rows (no duplicates); the rows are sorted by the employee title, then by ``calc_order`` of the kind.

Deferred without stubs (the objects they need do not exist yet):
- «після заповнення викликається „Розрахувати утримання“» (ZAR-065) — the command does not exist;
- ``qty`` and ``amount`` of the salary/hourly/piecework rows by А2–А4 (ZAR-052…ZAR-056): checked only for the
  ``fixed`` method, whose amount equals the rate (ZAR-050);
- the dialog of the form and the button wiring in ``payroll_accrual.js`` (no form-metadata API).
"""

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Payroll Accrual"


def _unit():
    from beeone_app.tests.factories.company import make_business_unit

    return make_business_unit(unit_type="department").name


def _kind(method="fixed", **values):
    from beeone_app.tests.factories.payroll import make_earning_deduction_kind

    return make_earning_deduction_kind(calc_method=method, **values).name


def _worker(organization, hire="2026-01-01", dismissal=None, department=None, last_name=None):
    from beeone_app.tests.factories.payroll import make_employee, make_employee_history, make_individual

    data = {"organization": organization, "hire_date": hire}
    if dismissal:
        data["dismissal_date"] = dismissal
    if last_name:
        data["individual"] = make_individual(last_name=last_name).name
    employee = make_employee(**data).name
    history = {"employee": employee, "period": hire, "is_working": 1}
    if department:
        history["department"] = department
    make_employee_history(**history)
    if dismissal:
        make_employee_history(employee=employee, period=dismissal, is_working=0)
    return employee


def _plan(employee, kind, amount, period="2026-01-01", **values):
    from beeone_app.tests.factories.payroll import make_planned_earnings

    return make_planned_earnings(employee=employee, earning_kind=kind, amount=amount, period=period, **values)


class TestZar051AccrualFill(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.addCleanup(setattr, frappe.local, "lang", previous_lang)
        self.addCleanup(clear_settings_cache)
        from beeone_app.company.settings import get_setting
        from beeone_app.tests.factories.company import make_currency, make_beeone_settings, make_organization

        values = {"accounting_start_date": "2026-01-01"}
        if not get_setting("accounting_currency"):
            values["accounting_currency"] = make_currency("UAH").name
        make_beeone_settings(**values)
        clear_settings_cache()
        self.organization = make_organization().name
        self.salary = _kind("salary", calc_order=10)
        self.bonus = _kind("fixed", calc_order=20)

    def _doc(self, **values):
        from beeone_app.tests.forms import new

        data = {"organization": self.organization, "pay_period": "2026-03-01", "posting_date": "2026-03-31"}
        data.update(values)
        return new(DOCTYPE, **data)

    def _fill(self, doc):
        from beeone_app.payroll.accrual_fill import fill_accruals

        return fill_accruals(doc)

    def _rows(self, doc, employee=None):
        return [r for r in doc.accruals if employee is None or r.employee == employee]

    def _by_kind(self, doc, employee):
        return {r.earning_kind: r for r in self._rows(doc, employee)}

    # ---------------------------------------------------------------- the rows
    def test_fill_creates_row_per_planned_kind(self):
        employee = _worker(self.organization)
        _plan(employee, self.salary, 20000)
        _plan(employee, self.bonus, 1000)
        doc = self._doc()
        self._fill(doc)
        rows = self._by_kind(doc, employee)
        self.assertEqual(set(rows), {self.salary, self.bonus})
        self.assertEqual(len(doc.accruals), 2)
        self.assertEqual(float(rows[self.salary].rate), 20000)
        self.assertEqual(float(rows[self.bonus].rate), 1000)
        self.assertEqual(float(rows[self.bonus].amount), 1000)

    def test_fill_uses_plan_on_month_end(self):
        employee = _worker(self.organization)
        _plan(employee, self.salary, 20000)
        _plan(employee, self.salary, 25000, period="2026-03-20")
        _plan(employee, self.salary, 30000, period="2026-04-01")
        doc = self._doc()
        self._fill(doc)
        # the salary changed inside the month: one row per period, as 1C (test_salary_split_periods); April is not read
        self.assertEqual(
            [(float(r.rate), str(r.date_from), str(r.date_to)) for r in self._rows(doc, employee)],
            [(20000, "2026-03-01", "2026-03-19"), (25000, "2026-03-20", "2026-03-31")],
        )

    def test_fill_dismissed_in_month_uses_plan_on_dismissal_day(self):
        employee = _worker(self.organization, dismissal="2026-03-10")
        _plan(employee, self.salary, 20000)
        _plan(employee, self.salary, 25000, period="2026-03-05")
        doc = self._doc()
        self._fill(doc)
        self.assertEqual(
            [(float(r.rate), str(r.date_from), str(r.date_to)) for r in self._rows(doc, employee)],
            [(20000, "2026-03-01", "2026-03-04"), (25000, "2026-03-05", "2026-03-10")],
        )

    def test_fill_includes_hired_in_month(self):
        employee = _worker(self.organization, hire="2026-03-20")
        _plan(employee, self.salary, 20000, period="2026-03-20")
        doc = self._doc()
        self._fill(doc)
        self.assertEqual(len(self._rows(doc, employee)), 1)

    def test_fill_excludes_not_working_in_month(self):
        before = _worker(self.organization, hire="2025-06-01", dismissal="2026-02-28")
        after = _worker(self.organization, hire="2026-04-01")
        _plan(before, self.salary, 20000, period="2025-06-01")
        _plan(after, self.salary, 20000, period="2026-04-01")
        doc = self._doc()
        self._fill(doc)
        self.assertEqual(self._rows(doc, before), [])
        self.assertEqual(self._rows(doc, after), [])

    def test_fill_department_filter(self):
        d1, d2 = _unit(), _unit()
        e1 = _worker(self.organization, department=d1)
        e2 = _worker(self.organization, department=d2)
        for employee in (e1, e2):
            _plan(employee, self.salary, 20000)
        doc = self._doc(department=d1)
        self._fill(doc)
        self.assertEqual(len(self._rows(doc, e1)), 1)
        self.assertEqual(self._rows(doc, e2), [])

    def test_fill_other_organization_not_included(self):
        from beeone_app.tests.factories.company import make_organization

        other = _worker(make_organization().name)
        _plan(other, self.salary, 20000)
        doc = self._doc()
        self._fill(doc)
        self.assertEqual(self._rows(doc, other), [])

    # ---------------------------------------------------------------- analytics
    def test_fill_analytics_from_plan_then_defaults(self):
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

        kind_item = make_income_expense_item().name
        kind = _kind("fixed", income_expense_item=kind_item)
        hr_unit = _unit()
        with_plan = _worker(self.organization, department=hr_unit)
        without_plan = _worker(self.organization, department=hr_unit)
        plan_unit, plan_line, plan_item = _unit(), make_business_line().name, make_income_expense_item().name
        _plan(
            with_plan, kind, 500, cost_department=plan_unit, business_line=plan_line, income_expense_item=plan_item
        )
        _plan(without_plan, kind, 500)
        doc = self._doc()
        self._fill(doc)
        planned = self._rows(doc, with_plan)[0]
        self.assertEqual(
            (planned.department, planned.business_line, planned.income_expense_item), (plan_unit, plan_line, plan_item)
        )
        defaults = self._rows(doc, without_plan)[0]
        self.assertEqual(defaults.department, hr_unit)
        self.assertEqual(defaults.income_expense_item, kind_item)
        self.assertTrue(defaults.business_line)

    # ---------------------------------------------------------------- deductions
    def test_fill_skips_planned_deductions_rows(self):
        employee = _worker(self.organization)
        _plan(employee, self.salary, 20000)
        from beeone_app.tests.factories.counterparties import make_counterparty

        deduction = _kind(
            "fixed", earning_class="deduction", is_taxable=0, in_ssc_base=0, payee=make_counterparty().name
        )
        _plan(employee, deduction, 300)
        doc = self._doc()
        self._fill(doc)
        self.assertEqual([r.earning_kind for r in self._rows(doc, employee)], [self.salary])

    # ---------------------------------------------------------------- manual rows, repeat
    def test_fill_keeps_manual_rows(self):
        employee = _worker(self.organization)
        _plan(employee, self.salary, 20000)
        _plan(employee, self.bonus, 1000)
        doc = self._doc()
        self._fill(doc)
        by_kind = self._by_kind(doc, employee)
        by_kind[self.salary].rate = 22000
        by_kind[self.salary].amount = 22000
        by_kind[self.salary].is_manual = 1
        premium = _kind("manual", calc_order=30)
        doc.append(
            "accruals",
            {
                "employee": employee,
                "earning_kind": premium,
                "amount": 700,
                "is_manual": 1,
                "department": by_kind[self.bonus].department,
                "business_line": by_kind[self.bonus].business_line,
                "income_expense_item": by_kind[self.bonus].income_expense_item,
            },
        )
        by_kind[self.bonus].amount = 999  # not marked manual: has to be replaced
        self._fill(doc)
        rows = self._by_kind(doc, employee)
        self.assertEqual(set(rows), {self.salary, self.bonus, premium})
        self.assertEqual(len(doc.accruals), 3)
        self.assertEqual(float(rows[self.salary].rate), 22000)
        self.assertEqual(float(rows[self.salary].amount), 22000)
        self.assertEqual(float(rows[premium].amount), 700)
        self.assertEqual(float(rows[self.bonus].amount), 1000)

    def test_fill_twice_no_duplicates(self):
        employee = _worker(self.organization)
        _plan(employee, self.salary, 20000)
        _plan(employee, self.bonus, 1000)
        doc = self._doc()
        self._fill(doc)
        first = [(r.employee, r.earning_kind, float(r.rate)) for r in doc.accruals]
        self._fill(doc)
        self.assertEqual([(r.employee, r.earning_kind, float(r.rate)) for r in doc.accruals], first)
        self.assertEqual([r.idx for r in doc.accruals], [1, 2])

    # ---------------------------------------------------------------- warnings
    def test_fill_warning_for_employee_without_plan(self):
        from beeone_app.payroll.planned import warning_text

        planned = _worker(self.organization)
        _plan(planned, self.salary, 20000)
        bare = _worker(self.organization)
        doc = self._doc()
        warnings = self._fill(doc)
        self.assertEqual(self._rows(doc, bare), [])
        self.assertEqual(len(self._rows(doc, planned)), 1)
        title = frappe.db.get_value("Employee", bare, "title")
        self.assertIn(warning_text(bare), warnings)
        self.assertIn(f"Для співробітника „{title}“ немає планових нарахувань", warnings)
        self.assertNotIn(warning_text(planned), warnings)

    # ---------------------------------------------------------------- order
    def test_fill_sorted_by_name_and_order(self):
        late = _kind("fixed", calc_order=50)
        early = _kind("fixed", calc_order=5)
        zed = _worker(self.organization, last_name="Яковенко")
        abe = _worker(self.organization, last_name="Абрамов")
        for employee in (zed, abe):
            _plan(employee, late, 100)
            _plan(employee, early, 100)
        doc = self._doc()
        self._fill(doc)
        self.assertEqual(
            [(r.employee, r.earning_kind) for r in doc.accruals],
            [(abe, early), (abe, late), (zed, early), (zed, late)],
        )
        self.assertEqual([r.idx for r in doc.accruals], [1, 2, 3, 4])

    # ---------------------------------------------------------------- «Підібрати співробітників»
    def test_pick_employees_adds_rows_for_selected(self):
        from beeone_app.payroll.accrual_fill import add_employees

        chosen = _worker(self.organization)
        other = _worker(self.organization)
        gone = _worker(self.organization, hire="2025-06-01", dismissal="2026-02-28")
        _plan(chosen, self.salary, 20000)
        _plan(other, self.salary, 20000)
        _plan(gone, self.salary, 20000, period="2025-06-01")
        doc = self._doc()
        add_employees(doc, [chosen, gone])
        self.assertEqual(len(self._rows(doc, chosen)), 1)
        self.assertEqual(self._rows(doc, other), [])
        self.assertEqual(self._rows(doc, gone), [])
        add_employees(doc, [chosen])
        self.assertEqual(len(self._rows(doc, chosen)), 1)

    def test_pick_employees_keeps_existing_rows(self):
        from beeone_app.payroll.accrual_fill import add_employees

        first = _worker(self.organization)
        second = _worker(self.organization)
        for employee in (first, second):
            _plan(employee, self.salary, 20000)
        doc = self._doc()
        add_employees(doc, [first])
        add_employees(doc, [second])
        self.assertEqual(len(self._rows(doc, first)), 1)
        self.assertEqual(len(self._rows(doc, second)), 1)
