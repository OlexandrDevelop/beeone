# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for ZAR-061: Payroll Accrual — A8 «Розподіл внеску за аналітикою витрат».

Source of truth: docs/зарплата/нарахування-зарплати.md (Алгоритми › А8; Поведінка полів › ТЧ «Нарахування» ›
Підрозділ витрат, Напрям діяльності, Стаття витрат; ТЧ «Внески»). The spec has no differences from the docs.

Contract fixed by the tests (the docs and the spec are silent on the exact interface):
- ``beeone_app.payroll.calc.ssc_distribution.distribute_ssc(doc, employee, ssc_amount, effective_base, kind="ssc")``
  replaces the ``contributions`` rows of the employee in the (unsaved) document by one row per combination
  (department, business_line, income_expense_item, production_order) of the employee's ``accruals`` rows whose kind
  has ``in_ssc_base``; it returns these rows. Rows are in the order of the first appearance of the combination;
  ``earning_kind`` is the contribution kind (default the predefined «ssc»), ``rate_percent`` is the rate of the kind
  for the month. Calling it again gives the same rows (it replaces, it does not add);
- ``effective_base`` is the base of the contribution row of A7 (``calc_ssc()["base_amount"]``);
- the form reactions on ``accruals.department`` / ``accruals.business_line`` / ``accruals.income_expense_item``
  redistribute the contributions of that employee (the total contribution and the total base are kept).

Deferred without stubs: ``test_production_order_part_of_combination`` — the field ``production_order`` of the
tables is added by ZAR-066 (test_zar_047 asserts it is absent now); the implementation takes it from the row when it
exists; the check «Аналітика внеску (рядок {n}) відсутня серед нарахувань» (ZAR-063).
"""

from decimal import Decimal

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tests import forms as form_helpers
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Payroll Accrual"
D = Decimal


def _analytics():
    from beeone_app.tests.factories.company import make_business_unit
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

    return {
        "department": make_business_unit(unit_type="department").name,
        "business_line": make_business_line().name,
        "income_expense_item": make_income_expense_item().name,
    }


def _kind(**values):
    from beeone_app.tests.factories.payroll import make_earning_deduction_kind

    values.setdefault("calc_method", "manual")
    return make_earning_deduction_kind(**values).name


class TestZar061AccrualSscDistribution(HiveFirmTestCase):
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
        self.employee = self._worker()
        self.salary = _kind()
        self.no_base = _kind(in_ssc_base=0)

    def _worker(self):
        """Hired in the middle of the month: the minimum base does not apply (partial month)."""
        from beeone_app.tests.factories.payroll import make_employee, make_employee_history

        employee = make_employee(organization=self.organization, hire_date="2026-03-10").name
        make_employee_history(employee=employee, period="2026-03-10", is_working=1, employment_type="main")
        return employee

    def _doc(self, rows):
        """Unsaved document; rows are (kind, amount, analytics) of the employee."""
        doc = form_helpers.new(
            DOCTYPE,
            organization=self.organization,
            pay_period="2026-03-01",
            posting_date="2026-03-31",
        )
        for kind, amount, analytics in rows:
            doc.append(
                "accruals",
                {"employee": self.employee, "earning_kind": kind, "amount": amount, **(analytics or _analytics())},
            )
        return doc

    def _distribute(self, doc, amount, base):
        from beeone_app.payroll.calc.ssc_distribution import distribute_ssc

        return distribute_ssc(doc, self.employee, D(str(amount)), D(str(base)))

    def _calc_and_distribute(self, doc):
        from beeone_app.payroll.calc.ssc import calc_ssc
        from beeone_app.payroll.calc.ssc_distribution import distribute_ssc

        result = calc_ssc(doc, self.employee)
        distribute_ssc(doc, self.employee, result["amount"], result["base_amount"])
        return result

    def _rows(self, doc):
        return [r for r in doc.contributions if r.employee == self.employee]

    def _amounts(self, doc):
        return [D(str(r.amount)) for r in self._rows(doc)]

    # ---------------------------------------------------------------- distribution
    def test_single_combination(self):
        doc = self._doc([(self.salary, 20000, None)])
        self._calc_and_distribute(doc)
        rows = self._rows(doc)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(D(str(row.amount)), D("4400.00"))
        self.assertEqual(D(str(row.base_amount)), D("20000"))
        self.assertEqual(D(str(row.rate_percent)), D("22"))
        self.assertEqual(row.earning_kind, "ssc")
        accrual = doc.accruals[0]
        for field in ("department", "business_line", "income_expense_item"):
            self.assertEqual(row.get(field), accrual.get(field), field)

    def test_two_combinations_proportional(self):
        first, second = _analytics(), _analytics()
        doc = self._doc([(self.salary, 12000, first), (self.salary, 8000, second)])
        self._distribute(doc, "4400.00", 20000)
        rows = self._rows(doc)
        self.assertEqual([D(str(r.amount)) for r in rows], [D("2640.00"), D("1760.00")])
        self.assertEqual(rows[0].department, first["department"])
        self.assertEqual(rows[1].department, second["department"])
        self.assertEqual(rows[1].income_expense_item, second["income_expense_item"])

    def test_same_combination_rows_merged(self):
        analytics = _analytics()
        doc = self._doc([(self.salary, 5000, analytics), (self.salary, 5000, analytics)])
        self._calc_and_distribute(doc)
        self.assertEqual(self._amounts(doc), [D("2200.00")])
        self.assertEqual(D(str(self._rows(doc)[0].base_amount)), D("10000"))

    def test_remainder_to_last_row(self):
        doc = self._doc([(self.salary, "1000.01", None) for _ in range(3)])
        self._distribute(doc, "660.01", "3000.03")
        self.assertEqual(self._amounts(doc), [D("220.00"), D("220.00"), D("220.01")])

    def test_sum_equals_ssc_month_delta(self):
        doc = self._doc([(self.salary, "7777.77", None), (self.salary, "3333.33", None), (self.salary, "999.99", None)])
        result = self._calc_and_distribute(doc)
        self.assertEqual(len(self._rows(doc)), 3)
        self.assertEqual(sum(self._amounts(doc)), D(str(result["amount"])))

    def test_rows_not_in_ssc_base_excluded(self):
        base_analytics, other = _analytics(), _analytics()
        doc = self._doc([(self.salary, 10000, base_analytics), (self.no_base, 5000, other)])
        self._calc_and_distribute(doc)
        rows = self._rows(doc)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].department, base_analytics["department"])
        self.assertEqual(D(str(rows[0].amount)), D("2200.00"))

    def test_storno_distribution(self):
        doc = self._doc([(self.salary, 12000, None), (self.salary, 8000, None)])
        self._distribute(doc, "-440.00", 20000)
        self.assertEqual(self._amounts(doc), [D("-264.00"), D("-176.00")])

    def test_no_ssc_base_no_contribution_rows(self):
        doc = self._doc([(self.no_base, 5000, None)])
        self.assertEqual(list(self._distribute(doc, "0.00", 0)), [])
        self.assertEqual(self._rows(doc), [])

    def test_distribute_replaces_rows_of_the_employee(self):
        doc = self._doc([(self.salary, 12000, None), (self.salary, 8000, None)])
        self._distribute(doc, "4400.00", 20000)
        self._distribute(doc, "4400.00", 20000)
        self.assertEqual(self._amounts(doc), [D("2640.00"), D("1760.00")])

    def test_base_amount_distributed_sum_equals_effective_base(self):
        doc = self._doc([(self.salary, "1000.01", None) for _ in range(3)])
        self._distribute(doc, "660.01", "3000.03")
        bases = [D(str(r.base_amount)) for r in self._rows(doc)]
        self.assertEqual(sum(bases), D("3000.03"))
        self.assertEqual(bases, [D("1000.01"), D("1000.01"), D("1000.01")])

    # ---------------------------------------------------------------- redistribution on a row change
    def _redistribution_doc(self):
        first, second = _analytics(), _analytics()
        doc = self._doc([(self.salary, 12000, first), (self.salary, 8000, second)])
        self._distribute(doc, "4400.00", 20000)
        return doc, first, second

    def test_change_row_department_redistributes(self):
        # the rows differ only by the department: two combinations, then one after the change
        first = _analytics()
        second = {**first, "department": _analytics()["department"]}
        doc = self._doc([(self.salary, 12000, first), (self.salary, 8000, second)])
        self._distribute(doc, "4400.00", 20000)
        self.assertEqual(self._amounts(doc), [D("2640.00"), D("1760.00")])
        form_helpers.change_row(doc, "accruals", 1, "department", first["department"])
        rows = self._rows(doc)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].department, first["department"])
        self.assertEqual(D(str(rows[0].amount)), D("4400.00"))
        self.assertEqual(D(str(rows[0].base_amount)), D("20000"))

    def test_change_row_business_line_redistributes(self):
        doc, first, second = self._redistribution_doc()
        other = _analytics()["business_line"]
        form_helpers.change_row(doc, "accruals", 0, "business_line", other)
        rows = self._rows(doc)
        self.assertEqual(self._amounts(doc), [D("2640.00"), D("1760.00")])
        self.assertEqual(rows[0].business_line, other)

    def test_change_row_item_redistributes(self):
        doc, first, second = self._redistribution_doc()
        form_helpers.change_row(doc, "accruals", 1, "income_expense_item", first["income_expense_item"])
        form_helpers.change_row(doc, "accruals", 1, "business_line", first["business_line"])
        form_helpers.change_row(doc, "accruals", 1, "department", first["department"])
        self.assertEqual(self._amounts(doc), [D("4400.00")])
