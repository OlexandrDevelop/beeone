# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for ZAR-064: Payroll Accrual — document totals and «Підсумки по співробітниках» (А9).

Source of truth: docs/зарплата/нарахування-зарплати.md (Підсумки документа; Алгоритми › А9; Поведінка полів › ТЧ
«Підсумки по співробітниках»; Шапка). The spec has no differences from the docs, except the example of
``test_employee_totals_per_employee`` (7700,00 for the second employee): the test uses data that give the figures
(20000 − 3600 − 1000 = 15400,00 and 10000 − 1800 − 500 = 7700,00).

Contract fixed by the tests:
- ``total_accrued``, ``total_withheld``, ``total_net``, ``total_ssc`` and the rows of ``employee_totals`` (``employee``,
  ``accrued``, ``withheld``, ``net_pay``, ``ssc``) are rebuilt by the server on every save (and by ``@totals`` in the
  form) from the three tables; the values of the caller are ignored; an employee without rows in ``accruals`` has no
  row in ``employee_totals``; the rows are sorted by the title of the employee (ПІБ); the sums are rounded to 0,01;
- ``employee_totals`` and its columns are read-only and closed by a permission level (the right «Бачити зарплату»).

Deferred without stubs: the check ``net_pay >= 0`` at posting (ZAR-068).
"""

from decimal import Decimal

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tests import forms as form_helpers
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Payroll Accrual"
TOTAL = "Payroll Accrual Total"
KIND = "Earning Deduction Kind"
ACCOUNTANT = "Бухгалтер із зарплати"
VIEW_RIGHT = "Бачити зарплату"
D = Decimal


def _analytics():
    from beeone_app.tests.factories.company import make_business_unit
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

    return {
        "department": make_business_unit(unit_type="department").name,
        "business_line": make_business_line().name,
        "income_expense_item": make_income_expense_item().name,
    }


class TestZar064AccrualTotals(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.addCleanup(setattr, frappe.local, "lang", previous_lang)
        self.addCleanup(clear_settings_cache)
        from beeone_app.company.settings import get_setting
        from beeone_app.tests.factories.company import make_currency, make_beeone_settings, make_organization
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        # the accrual is available only with the option «Зарплата і персонал» (KOM-100)
        values = {"accounting_start_date": "2026-01-01", "use_payroll": 1}
        if not get_setting("accounting_currency"):
            values["accounting_currency"] = make_currency("UAH").name
        make_beeone_settings(**values)
        clear_settings_cache()
        self.organization = make_organization().name
        self.analytics = _analytics()
        self.salary = make_earning_deduction_kind(calc_method="manual").name
        self.pit = frappe.db.get_value(KIND, {"code": "pit"}, "name")
        self.levy = frappe.db.get_value(KIND, {"code": "military_levy"}, "name")
        self.ssc = frappe.db.get_value(KIND, {"code": "ssc"}, "name")
        self.first = self._worker()
        self.second = self._worker()

    # ---------------------------------------------------------------- helpers
    def _worker(self, **individual):
        from beeone_app.tests.factories.payroll import make_employee, make_employee_history, make_individual

        values = {"organization": self.organization, "hire_date": "2026-01-01"}
        if individual:
            values["individual"] = make_individual(**individual).name
        employee = make_employee(**values).name
        make_employee_history(employee=employee, period="2026-01-01", is_working=1, employment_type="main")
        return employee

    def _accrual(self, employee, amount, kind=None):
        return {"employee": employee, "earning_kind": kind or self.salary, "amount": amount, **self.analytics}

    def _deduction(self, employee, kind, amount):
        return {"employee": employee, "earning_kind": kind, "base_amount": 0, "rate_percent": 0, "amount": amount}

    def _contribution(self, employee, amount):
        return {
            "employee": employee,
            "earning_kind": self.ssc,
            "base_amount": 0,
            "rate_percent": 22,
            "amount": amount,
            **self.analytics,
        }

    def _values(self, accruals, deductions=(), contributions=(), **extra):
        return {
            "doctype": DOCTYPE,
            "organization": self.organization,
            "pay_period": "2026-03-01",
            "posting_date": "2026-03-31",
            "accruals": list(accruals),
            "deductions": list(deductions),
            "contributions": list(contributions),
            **extra,
        }

    def _save(self, accruals, deductions=(), contributions=(), **extra):
        doc = frappe.get_doc(self._values(accruals, deductions, contributions, **extra))
        doc.insert(ignore_permissions=True)
        return doc

    def _standard(self):
        return self._save(
            [self._accrual(self.first, 20000), self._accrual(self.second, 10000)],
            [
                self._deduction(self.first, self.pit, 3600),
                self._deduction(self.first, self.levy, 1000),
                self._deduction(self.second, self.pit, 1800),
                self._deduction(self.second, self.levy, 500),
            ],
            [self._contribution(self.first, 4400), self._contribution(self.second, 2200)],
        )

    def _money(self, value):
        return D(str(frappe.utils.flt(value, 2)))

    def _totals(self, doc):
        return {row.employee: row for row in doc.employee_totals}

    def _as(self, roles):
        from beeone_app.tests.factories.company import make_user

        previous = frappe.session.user
        self.addCleanup(frappe.set_user, previous)
        frappe.set_user("Administrator")
        frappe.set_user(make_user(roles=list(roles)).name)

    # ---------------------------------------------------------------- formulas
    def test_totals_formulas(self):
        doc = self._save(
            [self._accrual(self.first, 20000), self._accrual(self.second, 5000)],
            [
                self._deduction(self.first, self.pit, 3600),
                self._deduction(self.first, self.levy, 1000),
                self._deduction(self.second, self.pit, 900),
                self._deduction(self.second, self.levy, 250),
            ],
            [self._contribution(self.first, 4400), self._contribution(self.second, 1100)],
        )
        doc.reload()
        self.assertEqual(self._money(doc.total_accrued), D("25000.00"))
        self.assertEqual(self._money(doc.total_withheld), D("5750.00"))
        self.assertEqual(self._money(doc.total_net), D("19250.00"))
        self.assertEqual(self._money(doc.total_ssc), D("5500.00"))

    def test_employee_totals_per_employee(self):
        doc = self._standard()
        doc.reload()
        self.assertEqual(len(doc.employee_totals), 2)
        totals = self._totals(doc)
        self.assertEqual(self._money(totals[self.first].accrued), D("20000.00"))
        self.assertEqual(self._money(totals[self.first].withheld), D("4600.00"))
        self.assertEqual(self._money(totals[self.first].net_pay), D("15400.00"))
        self.assertEqual(self._money(totals[self.first].ssc), D("4400.00"))
        self.assertEqual(self._money(totals[self.second].net_pay), D("7700.00"))
        self.assertEqual(self._money(totals[self.second].ssc), D("2200.00"))

    def test_net_pay_formula_a9(self):
        doc = self._save(
            [self._accrual(self.first, 10000)],
            [self._deduction(self.first, self.pit, 1800)],
            [self._contribution(self.first, 2200)],
        )
        doc.reload()
        row = self._totals(doc)[self.first]
        self.assertEqual(self._money(row.net_pay), D("8200.00"))
        self.assertEqual(self._money(doc.total_net), D("8200.00"))

    def test_employee_without_deductions_has_zero_withheld(self):
        doc = self._save(
            [self._accrual(self.first, 20000), self._accrual(self.second, 10000)],
            [self._deduction(self.first, self.pit, 3600)],
        )
        doc.reload()
        row = self._totals(doc)[self.second]
        self.assertEqual(self._money(row.withheld), D("0.00"))
        self.assertEqual(self._money(row.net_pay), D("10000.00"))
        self.assertEqual(self._money(row.ssc), D("0.00"))

    # ---------------------------------------------------------------- recalculation
    def test_totals_recomputed_on_row_change(self):
        doc = self._standard()
        loaded = frappe.get_doc(DOCTYPE, doc.name)
        loaded.deductions[0].amount = 2600
        loaded.accruals[1].amount = 12000
        loaded.save(ignore_permissions=True)
        loaded.reload()
        self.assertEqual(self._money(loaded.total_accrued), D("32000.00"))
        self.assertEqual(self._money(loaded.total_withheld), D("5900.00"))
        self.assertEqual(self._money(loaded.total_net), D("26100.00"))
        totals = self._totals(loaded)
        self.assertEqual(self._money(totals[self.first].net_pay), D("16400.00"))
        self.assertEqual(self._money(totals[self.second].net_pay), D("9700.00"))

    def test_removed_employee_leaves_employee_totals(self):
        doc = self._standard()
        loaded = frappe.get_doc(DOCTYPE, doc.name)
        loaded.accruals = [row for row in loaded.accruals if row.employee == self.first]
        loaded.deductions = [row for row in loaded.deductions if row.employee == self.first]
        loaded.contributions = [row for row in loaded.contributions if row.employee == self.first]
        loaded.save(ignore_permissions=True)
        loaded.reload()
        self.assertEqual([row.employee for row in loaded.employee_totals], [self.first])
        self.assertEqual(self._money(loaded.total_accrued), D("20000.00"))

    def test_totals_recomputed_in_form_on_row_change(self):
        doc = form_helpers.new(
            DOCTYPE, organization=self.organization, pay_period="2026-03-01", posting_date="2026-03-31"
        )
        doc.append("accruals", self._accrual(self.first, 1000))
        doc.append("deductions", self._deduction(self.first, self.pit, 180))
        form_helpers.change_row(doc, "deductions", 0, "amount", 300)
        self.assertEqual(self._money(doc.total_net), D("700.00"))
        self.assertEqual(self._money(self._totals(doc)[self.first].net_pay), D("700.00"))

    def test_totals_recomputed_on_server_insert(self):
        values = self._values(
            [self._accrual(self.first, 20000)],
            [self._deduction(self.first, self.pit, 3600)],
            [self._contribution(self.first, 4400)],
            total_accrued=1,
            total_withheld=2,
            total_net=3,
            total_ssc=4,
        )
        values["employee_totals"] = [
            {"employee": self.first, "accrued": 1, "withheld": 2, "net_pay": 3, "ssc": 4},
            {"employee": self.second, "accrued": 5, "withheld": 6, "net_pay": 7, "ssc": 8},
        ]
        doc = frappe.get_doc(values)
        doc.insert(ignore_permissions=True)
        doc.reload()
        self.assertEqual(self._money(doc.total_accrued), D("20000.00"))
        self.assertEqual(self._money(doc.total_withheld), D("3600.00"))
        self.assertEqual(self._money(doc.total_net), D("16400.00"))
        self.assertEqual(self._money(doc.total_ssc), D("4400.00"))
        self.assertEqual([row.employee for row in doc.employee_totals], [self.first])
        row = doc.employee_totals[0]
        self.assertEqual(
            [self._money(row.accrued), self._money(row.withheld), self._money(row.net_pay), self._money(row.ssc)],
            [D("20000.00"), D("3600.00"), D("16400.00"), D("4400.00")],
        )

    def test_form_values_of_employee_totals_ignored_on_save(self):
        doc = self._standard()
        loaded = frappe.get_doc(DOCTYPE, doc.name)
        loaded.employee_totals[0].net_pay = 999999
        loaded.total_net = 5
        loaded.save(ignore_permissions=True)
        loaded.reload()
        self.assertEqual(self._money(loaded.total_net), D("23100.00"))
        self.assertEqual(self._money(self._totals(loaded)[self.first].net_pay), D("15400.00"))

    # ---------------------------------------------------------------- order, sign, rounding
    def test_employee_totals_sorted_by_name(self):
        late = self._worker(last_name="Яблонський")
        early = self._worker(last_name="Антонов")
        doc = self._save([self._accrual(late, 1000), self._accrual(early, 2000)])
        doc.reload()
        titles = {name: frappe.db.get_value("Employee", name, "title") for name in (late, early)}
        self.assertEqual([row.employee for row in doc.employee_totals], [early, late])
        self.assertLess(titles[early], titles[late])

    def test_negative_net_pay_possible_temporarily(self):
        doc = self._save([self._accrual(self.first, 1000)], [self._deduction(self.first, self.pit, 1500)])
        doc.reload()
        self.assertEqual(self._money(self._totals(doc)[self.first].net_pay), D("-500.00"))
        self.assertEqual(self._money(doc.total_net), D("-500.00"))

    def test_rounding_two_decimals(self):
        doc = form_helpers.new(
            DOCTYPE, organization=self.organization, pay_period="2026-03-01", posting_date="2026-03-31"
        )
        doc.append("accruals", self._accrual(self.first, 100.004))
        doc.append("accruals", self._accrual(self.first, 200.004, kind=self._second_kind()))
        doc.append("deductions", self._deduction(self.first, self.pit, 50.001))
        form_helpers.change_row(doc, "deductions", 0, "amount", 50.001)
        self.assertEqual(doc.total_accrued, 300.01)
        self.assertEqual(doc.total_withheld, 50.0)
        self.assertEqual(doc.total_net, 250.01)
        self.assertEqual(self._totals(doc)[self.first].accrued, 300.01)
        self.assertEqual(self._totals(doc)[self.first].net_pay, 250.01)

    def _second_kind(self):
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        return make_earning_deduction_kind(calc_method="manual").name

    # ---------------------------------------------------------------- read-only, rights
    def test_employee_totals_readonly(self):
        meta = frappe.get_meta(DOCTYPE)
        self.assertTrue(meta.get_field("employee_totals").read_only)
        for fieldname in ("total_accrued", "total_withheld", "total_net", "total_ssc"):
            self.assertTrue(meta.get_field(fieldname).read_only, fieldname)
        child = frappe.get_meta(TOTAL)
        for fieldname in ("employee", "accrued", "withheld", "net_pay", "ssc"):
            self.assertTrue(child.get_field(fieldname).read_only, fieldname)

    def test_totals_hidden_without_view_right(self):
        doc = self._standard()
        meta = frappe.get_meta(DOCTYPE)
        for fieldname in ("total_accrued", "total_withheld", "total_net", "total_ssc", "employee_totals"):
            self.assertGreater(int(meta.get_field(fieldname).permlevel or 0), 0, fieldname)
        level = int(meta.get_field("employee_totals").permlevel)
        self._as([ACCOUNTANT])
        self.assertNotIn(level, meta.get_permlevel_access("read"))
        loaded = frappe.get_doc(DOCTYPE, doc.name)
        loaded.apply_fieldlevel_read_permissions()
        self.assertFalse(loaded.get("employee_totals"))
        self.assertFalse(loaded.get("total_net"))
        self._as([ACCOUNTANT, VIEW_RIGHT])
        self.assertIn(level, meta.get_permlevel_access("read"))
        loaded = frappe.get_doc(DOCTYPE, doc.name)
        loaded.apply_fieldlevel_read_permissions()
        self.assertEqual(len(loaded.employee_totals), 2)
        self.assertEqual(self._money(loaded.total_net), D("23100.00"))
