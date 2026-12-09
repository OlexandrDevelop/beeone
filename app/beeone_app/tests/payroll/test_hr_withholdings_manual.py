"""«Утримання і внески» of the HR order corrected by hand (user 2026-12-09): on a hire / transfer the rows are filled
automatically, the accountant may change the rate; the rate stays on re-save (row is_manual, the basis says so) and
payroll takes it for ПДФО, військовий збір and ЄСВ from the month of the effective date of the posted order.
"""

from decimal import Decimal

import frappe

from beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_form import (
    MANUAL_NOTE,
    refill_withholdings,
)
from beeone_app.payroll.setup.earning_kinds import add_missing_rates, ensure_predefined_kinds
from beeone_app.tests.base import BeeOneTestCase

DAY = "2026-03-02"
D = Decimal


class TestHrWithholdingsManual(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache, get_setting
        from beeone_app.tests.factories.company import (
            make_beeone_settings,
            make_business_unit,
            make_currency,
            make_organization,
        )
        from beeone_app.tests.factories.payroll import make_employee, make_individual, make_position, make_work_schedule

        values = {"accounting_start_date": "2025-01-01", "use_payroll": 1}
        if not get_setting("accounting_currency"):
            values["accounting_currency"] = make_currency("UAH").name
        make_beeone_settings(**values)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        ensure_predefined_kinds()
        add_missing_rates()
        self.org = make_organization().name
        self.department = make_business_unit(unit_type="department").name
        self.position = make_position().name
        self.schedule = make_work_schedule().name
        self.employee = make_employee(organization=self.org, individual=make_individual(documents=[]).name).name
        self.other = make_employee(organization=self.org, individual=make_individual(documents=[]).name).name

    def order(self, employees=None, day=DAY):
        rows = [{"employee": e, "effective_date": day, "employment_type": "main", "department": self.department,
                 "position": self.position, "work_schedule": self.schedule, "salary_amount": 20000}
                for e in employees or [self.employee]]
        doc = frappe.get_doc({"doctype": "Hire Transfer Dismissal", "organization": self.org, "operation_kind": "hire",
                              "posting_date": day, "employees": rows})
        doc.insert(ignore_permissions=True)
        return doc

    def row(self, doc, kind, employee=None):
        employee = employee or self.employee
        return next(r for r in doc.withholdings if r.employee == employee and r.earning_kind == kind)

    def test_auto_fill_has_no_manual_rows(self):
        doc = self.order()
        self.assertEqual({r.earning_kind for r in doc.withholdings}, {"indexation", "pit", "military_levy", "ssc"})
        self.assertTrue(all(not r.is_manual for r in doc.withholdings))
        self.assertEqual(self.row(doc, "pit").rate_percent, 18)

    def test_manual_rate_is_kept_after_resave_with_basis_note(self):
        doc = self.order()
        self.row(doc, "pit").rate_percent = 19.5  # changed without the flag (API, import): the difference marks it
        ssc = self.row(doc, "ssc")
        ssc.is_manual = 1  # flagged by the form with the same rate: stays manual too
        doc.save(ignore_permissions=True)
        doc.save(ignore_permissions=True)
        doc = frappe.get_doc("Hire Transfer Dismissal", doc.name)
        pit = self.row(doc, "pit")
        self.assertEqual((pit.rate_percent, pit.is_manual), (19.5, 1))
        self.assertTrue(pit.basis.endswith(f"; {MANUAL_NOTE}"))
        self.assertEqual(pit.basis.count(MANUAL_NOTE), 1)
        ssc = self.row(doc, "ssc")
        self.assertEqual((ssc.rate_percent, ssc.is_manual), (22, 1))
        levy = self.row(doc, "military_levy")
        self.assertEqual((levy.rate_percent, levy.is_manual), (5, 0))
        self.assertNotIn(MANUAL_NOTE, levy.basis)
        # refill (1C exchange, patches) keeps the correction
        refill_withholdings(doc.name)
        pit = self.row(frappe.get_doc("Hire Transfer Dismissal", doc.name), "pit")
        self.assertEqual((pit.rate_percent, pit.is_manual), (19.5, 1))

    def test_rows_cannot_be_added_or_deleted_and_follow_the_employees(self):
        doc = self.order([self.employee, self.other])
        doc.append("withholdings", {"employee": self.employee, "earning_kind": "ssc_disabled", "rate_percent": 8.41})
        doc.withholdings = [r for r in doc.withholdings if not (r.employee == self.employee and r.earning_kind == "pit")]
        self.row(doc, "pit", self.other).rate_percent = 20
        doc.save(ignore_permissions=True)
        kinds = {(r.employee, r.earning_kind) for r in doc.withholdings}
        self.assertIn((self.employee, "pit"), kinds)
        self.assertNotIn((self.employee, "ssc_disabled"), kinds)
        self.assertEqual(self.row(doc, "pit").is_manual, 0)
        doc.employees = [r for r in doc.employees if r.employee == self.employee]
        doc.save(ignore_permissions=True)
        self.assertEqual({r.employee for r in doc.withholdings}, {self.employee})

    def accrual(self, period):
        from beeone_app.tests import forms as form_helpers
        from beeone_app.tests.factories.company import make_business_unit
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        doc = form_helpers.new("Payroll Accrual", organization=self.org, pay_period=period,
                               posting_date=frappe.utils.get_last_day(period).isoformat())
        doc.append("accruals", {"employee": self.employee, "amount": 20000,
                                "earning_kind": make_earning_deduction_kind(calc_method="manual").name,
                                "department": make_business_unit(unit_type="department").name,
                                "business_line": make_business_line().name,
                                "income_expense_item": make_income_expense_item().name})
        return doc

    def test_payroll_uses_manual_rates_from_the_month_of_the_posted_order(self):
        from beeone_app.payroll.calc.military_levy import calc_military_levy
        from beeone_app.payroll.calc.pit import calc_pit
        from beeone_app.payroll.calc.ssc import calc_ssc
        from beeone_app.payroll.doctype.payroll_advance.payroll_advance import _rate
        from beeone_app.payroll.hr_rates import manual_rate

        doc = self.order()
        self.row(doc, "pit").rate_percent = 20
        self.row(doc, "ssc").rate_percent = 25
        doc.save(ignore_permissions=True)
        self.assertIsNone(manual_rate(self.employee, "pit", "2026-04-01"), "a draft order is not used")
        doc.submit()

        april = self.accrual("2026-04-01")
        self.assertEqual(calc_pit(april, self.employee)["rate_percent"], D("20"))
        self.assertEqual(calc_pit(april, self.employee)["amount"], D("4000.00"))
        ssc = calc_ssc(april, self.employee)
        self.assertEqual((ssc["rate_percent"], ssc["amount"]), (D("25"), D("5000.00")))
        self.assertEqual(calc_military_levy(april, self.employee)["rate_percent"], D("5"))
        self.assertEqual(_rate("pit", frappe.utils.getdate("2026-04-01"), self.employee), D("20"))

        february = self.accrual("2026-02-01")
        self.assertEqual(calc_pit(february, self.employee)["rate_percent"], D("18"))
        self.assertEqual(calc_ssc(february, self.employee)["rate_percent"], D("22"))
        self.assertEqual(_rate("pit", frappe.utils.getdate("2026-02-01"), self.employee), D("18"))

    def test_later_order_without_correction_restores_the_automatic_rate(self):
        from beeone_app.payroll.hr_rates import manual_rate

        doc = self.order()
        self.row(doc, "pit").rate_percent = 20
        doc.save(ignore_permissions=True)
        doc.submit()
        self.assertEqual(manual_rate(self.employee, "pit", "2026-05-01"), D("20"))
        transfer = frappe.get_doc({"doctype": "Hire Transfer Dismissal", "organization": self.org,
                                   "operation_kind": "transfer", "posting_date": "2026-05-04", "employees": [{
                                       "employee": self.employee, "effective_date": "2026-05-04",
                                       "employment_type": "main", "department": self.department,
                                       "position": self.position, "work_schedule": self.schedule,
                                       "salary_amount": 25000}]})
        transfer.insert(ignore_permissions=True)
        transfer.submit()
        self.assertEqual(manual_rate(self.employee, "pit", "2026-04-01"), D("20"))
        self.assertIsNone(manual_rate(self.employee, "pit", "2026-05-01"))
