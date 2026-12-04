"""«Розрахунок авансу» — the advance of the first half of the month (T-2546, as the preliminary calculation of 1С)."""

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.payroll.doctype.payroll_advance import payroll_advance as pa
from beeone_app.tests.base import HiveFirmTestCase


class TestPayrollAdvance(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(clear_settings_cache)
        from beeone_app.company.settings import get_setting
        from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds
        from beeone_app.tests.factories.company import make_business_unit, make_currency, make_beeone_settings, make_organization
        from beeone_app.tests.factories.payroll import (make_employee, make_employee_history, make_individual,
                                                      make_individual_document, make_planned_earnings, make_work_schedule)

        if not (get_setting("accounting_start_date") and get_setting("accounting_currency")):
            make_beeone_settings(accounting_start_date="2026-01-01", accounting_currency=make_currency("UAH").name)
            clear_settings_cache()
        # payroll documents are available only with the option «Зарплата і персонал» (KOM-100)
        make_beeone_settings(use_payroll=1)
        ensure_predefined_kinds()
        self.org = make_organization().name
        schedule = make_work_schedule().name
        department = make_business_unit(unit_type="department").name
        person = make_individual(documents=[make_individual_document(number=str(__import__("random").randint(100000, 999999)))]).name
        self.employee = make_employee(organization=self.org, hire_date="2026-01-01", individual=person).name
        make_employee_history(employee=self.employee, period="2026-01-01", is_working=1, department=department,
                              work_schedule=schedule)
        make_planned_earnings(employee=self.employee, earning_kind="salary", amount=22000, period="2026-01-01")

    def _advance(self):
        doc = frappe.get_doc({"doctype": "Payroll Advance", "organization": self.org, "pay_period": "2026-03-01",
                              "posting_date": "2026-03-15", "posting_time": "12:00:00"})
        doc.fill()
        return doc

    def test_the_advance_is_the_salary_of_the_days_up_to_the_15th(self):
        doc = self._advance()
        row = doc.employees[0]
        # March 2026: 22 working days (176 h), the 1st–15th: 10 working days (80 h)
        self.assertEqual((row.worked_hours, row.norm_hours), (80.0, 176.0))
        self.assertEqual(row.accrued, 10000.0)
        self.assertEqual((row.pit, row.military_levy, row.net_pay), (1800.0, 500.0, 7700.0))
        self.assertEqual(str(doc.period_end), "2026-03-15")

    def test_a_statement_of_the_advance_is_limited_by_the_advance_not_by_the_debt(self):
        doc = self._advance()
        doc.insert()
        doc.submit()
        frappe.db.set_value("Employee", self.employee, "payout_method", "cash")
        if not frappe.db.exists("Cash Box", {"organization": self.org}):
            frappe.get_doc({"doctype": "Cash Box", "title": f"Каса {self.org}", "organization": self.org,
                            "currency": "UAH"}).insert(ignore_permissions=True)
        names = pa.make_statements(doc.name)
        self.assertEqual(len(names), 1)
        statement = frappe.get_doc("Payroll Statement", names[0])
        self.assertEqual(statement.payroll_advance, doc.name)
        self.assertEqual([r.amount for r in statement.employees], [7700.0])
        # nothing is accrued yet (the debt is 0): the advance allows the payout, a bigger amount is refused
        self.assertEqual(statement._advance_net(), {self.employee: 7700.0})
        statement.employees[0].amount = 7700.01
        with self.assertRaises(frappe.ValidationError):
            statement.check_approvable()

    def test_the_advance_writes_no_movements(self):
        self.assertEqual(self._advance().make_movements(), {})
