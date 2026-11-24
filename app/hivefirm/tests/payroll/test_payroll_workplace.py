"""«Зарплата» — the payroll of a month in one click (payroll/page/payroll_workplace, user 2026-11-24)."""

import frappe

from hivefirm.company.settings import clear_settings_cache
from hivefirm.payroll.page.payroll_workplace import payroll_workplace as w
from hivefirm.tests.base import HiveFirmTestCase


def _worker(organization, hire="2026-01-01", dismissal=None):
    import random

    from hivefirm.tests.factories.payroll import (make_employee, make_employee_history, make_individual,
                                                  make_individual_document)

    person = make_individual(documents=[make_individual_document(number=str(random.randint(100000, 999999)))]).name
    data = {"organization": organization, "hire_date": hire, "individual": person}
    if dismissal:
        data["dismissal_date"] = dismissal
    employee = make_employee(**data).name
    from hivefirm.tests.factories.company import make_business_unit

    make_employee_history(employee=employee, period=hire, is_working=1,
                          department=make_business_unit(unit_type="department").name)
    if dismissal:
        make_employee_history(employee=employee, period=dismissal, is_working=0)
    return employee


class TestPayrollWorkplace(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(clear_settings_cache)
        from hivefirm.company.settings import get_setting
        from hivefirm.tests.factories.company import make_currency, make_hivefirm_settings, make_organization
        from hivefirm.tests.factories.payroll import make_earning_deduction_kind, make_planned_earnings

        if not (get_setting("accounting_start_date") and get_setting("accounting_currency")):
            make_hivefirm_settings(accounting_start_date="2026-01-01", accounting_currency=make_currency("UAH").name)
            clear_settings_cache()
        self.org = make_organization().name
        self.kind = make_earning_deduction_kind(calc_method="fixed", calc_order=10).name
        self.a = _worker(self.org)
        self.b = _worker(self.org, hire="2026-03-10")
        make_planned_earnings(employee=self.a, earning_kind=self.kind, amount=20000, period="2026-01-01")
        make_planned_earnings(employee=self.b, earning_kind=self.kind, amount=15000, period="2026-03-10")

    def test_calculate_makes_the_run_of_the_month(self):
        result = w.calculate(self.org, "2026-03-01")
        doc = frappe.get_doc("Payroll Accrual", result["name"])
        self.assertTrue(doc.monthly_run)
        self.assertEqual({r.employee: r.amount for r in doc.accruals}, {self.a: 20000, self.b: 15000})
        # a second click counts the same draft again, it does not make another one
        self.assertEqual(w.calculate(self.org, "2026-03-01")["name"], result["name"])
        month = w.month(self.org, "2026-03-01")
        self.assertEqual(month["totals"]["accrued"], 35000)
        rows = {r["employee"]: r for r in month["rows"]}
        self.assertIn("прийнято 10.03", [f["text"] for f in rows[self.b]["flags"]])
        self.assertEqual(w.year(self.org, 2026)[2]["state"], "draft")

    def test_an_employee_accrued_by_another_document_is_not_counted_twice(self):
        from hivefirm.tests.factories.payroll import add_accrual_row, make_payroll_accrual

        salary = frappe.db.get_value("Earning Deduction Kind", {"calc_method": "salary"}) or \
            __import__("hivefirm.tests.factories.payroll", fromlist=["x"]).make_earning_deduction_kind(calc_method="salary").name
        other = make_payroll_accrual(organization=self.org, pay_period="2026-03-01", posting_date="2026-03-31")
        add_accrual_row(other, self.a, salary, 20000)
        other.flags.ignore_validate = True
        other.save()
        frappe.db.set_value("Payroll Accrual", other.name, "docstatus", 1)
        self.assertEqual(w.month(self.org, "2026-03-01")["elsewhere"], [self.a])
        doc = frappe.get_doc("Payroll Accrual", w.calculate(self.org, "2026-03-01")["name"])
        self.assertEqual([r.employee for r in doc.accruals], [self.b])

    def test_the_salary_of_a_hire_order_becomes_the_planned_salary(self):
        from hivefirm.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal import SALARY_KIND

        if not frappe.db.exists("Earning Deduction Kind", SALARY_KIND):
            self.skipTest("no predefined salary kind")
        doc = frappe._dict(operation_kind="hire", posting_date="2026-04-01", name="HTD-TEST",
                           employees=[frappe._dict(employee=self.a, salary_amount=23000, effective_date="2026-04-01",
                                                   department=None)])
        from hivefirm.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal import HireTransferDismissal

        HireTransferDismissal.record_planned_salary(doc)
        self.assertEqual(frappe.db.get_value("Planned Earnings", {"employee": self.a, "earning_kind": SALARY_KIND,
                                                                   "period": "2026-04-01"}, "amount"), 23000)
