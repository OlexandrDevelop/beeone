"""Sick Leave: the insured months of the last 12 months counted by BeeOne (лікарняний.md, «Стаж за останні 12 місяців»).

Posted payroll with SSC decides a month; a month without the employee's posted payroll is decided by the HR history.
6 and more months confirm the service without the registry; fewer keep the registry check with the precise number.
"""

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.payroll import sick_insurance as insurance
from beeone_app.tests.base import BeeOneTestCase

SHORT = r"BeeOne\D+3\D"


class TestSickRecentServiceAuto(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import get_setting
        from beeone_app.tests.factories.company import make_currency, make_organization
        from beeone_app.tests.factories.finance import make_business_line

        self.addCleanup(clear_settings_cache)
        self.organization = make_organization().name
        values = {"accounting_start_date": "2025-01-01", "default_organization": self.organization, "use_payroll": 1}
        if not get_setting("accounting_currency"):
            values["accounting_currency"] = make_currency("UAH").name
        if not get_setting("default_business_line"):
            values["default_business_line"] = make_business_line().name
        for fieldname, value in values.items():
            frappe.db.set_single_value("BeeOne Settings", fieldname, value)
        clear_settings_cache()

    def employee(self, hire, **values):
        from beeone_app.tests.factories.payroll import make_employee, make_employee_history

        employee = make_employee(organization=values.pop("organization", self.organization), hire_date=hire, **values)
        make_employee_history(employee=employee.name, period=hire, is_working=1, employment_type="main")
        return employee.name

    def sick_leave(self, employee, **values):
        data = {
            "doctype": "Sick Leave", "organization": self.organization, "employee": employee,
            "posting_date": "2026-03-11", "sick_kind": "illness", "insurance_years": 10, "insurance_manual": 1,
            "certificate_number": "1234567-12345678-1", "date_from": "2026-03-02", "date_to": "2026-03-11",
            "earnings": [
                {"month": "2026-01-01", "earnings": 15500, "days": 31, "is_manual": 1},
                {"month": "2026-02-01", "earnings": 14000, "days": 28, "is_manual": 1},
            ],
        }
        data.update(values)
        doc = frappe.get_doc(data)
        doc.insert(ignore_permissions=True)
        return doc

    def accrual(self, employee, month, ssc):
        """A posted Payroll Accrual of the month with the employee's pay and SSC (written as migrated data)."""
        doc = frappe.get_doc(dict(doctype="Payroll Accrual", organization=self.organization, pay_period=month,
                                  posting_date=month, docstatus=1))
        doc.name = "T-SICK-" + frappe.generate_hash(length=10)
        doc.db_insert()
        for table, kind, amount in (("accruals", "salary", 10000), ("contributions", "ssc", ssc)):
            row = doc.append(table, dict(employee=employee, earning_kind=kind, amount=amount))
            row.parent, row.parenttype, row.parentfield = doc.name, "Payroll Accrual", table
            row.db_insert()

    def assertNoServiceWarning(self, doc):
        for message in doc.flags.get("sick_limit_warnings") or []:
            self.assertNotIn("insured months", message)

    def test_long_time_employee_is_confirmed_by_beeone_and_posts(self):
        doc = self.sick_leave(self.employee("2020-01-01"))
        self.assertEqual((doc.recent_service_computed, doc.recent_insurance_months, doc.recent_service_confirmed,
                          doc.recent_service_auto), (12, 12, 1, 1))
        self.assertNoServiceWarning(doc)
        doc.save(ignore_permissions=True)
        self.assertNoServiceWarning(doc)
        doc.submit()
        self.assertEqual((doc.docstatus, doc.amount), (1, 5000))

    def test_new_employee_with_three_months_needs_the_registry_and_cannot_post_until_ticked(self):
        employee = self.employee("2025-12-01")  # Dec, Jan, Feb of the window Mar 2025 – Feb 2026
        doc = self.sick_leave(employee)
        self.assertEqual((doc.recent_service_computed, doc.recent_insurance_months, doc.recent_service_confirmed,
                          doc.recent_service_auto), (3, 3, 0, 0))
        self.assertIn(insurance.SHORT_SERVICE_MESSAGE.format(3), doc.flags.sick_limit_warnings)
        with self.assertRaisesRegex(frappe.ValidationError, SHORT):
            doc.submit()
        doc = frappe.get_doc("Sick Leave", doc.name)
        self.assertEqual(doc.docstatus, 0)
        # the precise message also when posting without a draft calculation in the request
        with self.assertRaisesRegex(frappe.ValidationError, SHORT):
            doc._check_before_post()
        doc.recent_service_confirmed = 1  # the registry shows previous employers: 3 months is the accountant's answer
        doc.save(ignore_permissions=True)
        self.assertEqual((doc.recent_insurance_months, doc.recent_service_confirmed, doc.recent_service_auto), (3, 1, 0))
        doc.submit()
        self.assertEqual(doc.docstatus, 1)

    def test_manual_values_are_kept_on_the_next_saves(self):
        employee = self.employee("2025-12-01")
        doc = self.sick_leave(employee, recent_insurance_months=9, recent_service_confirmed=1)
        for _save in range(2):
            doc.save(ignore_permissions=True)
            doc.reload()
            self.assertEqual((doc.recent_insurance_months, doc.recent_service_confirmed, doc.recent_service_auto,
                              doc.recent_service_computed), (9, 1, 0, 3))
        # typed months without the tick are kept too, and the warning stays
        doc.recent_service_confirmed, doc.recent_insurance_months = 0, 5
        doc.save(ignore_permissions=True)
        self.assertEqual((doc.recent_insurance_months, doc.recent_service_confirmed), (5, 0))
        self.assertIn(insurance.SHORT_SERVICE_MESSAGE.format(3), doc.flags.sick_limit_warnings)

        # months typed over BeeOne's confirmation become the accountant's; the short-service cap then applies
        long = self.sick_leave(self.employee("2020-01-01"), certificate_number="7654321-87654321-2")
        self.assertEqual((long.recent_service_confirmed, long.recent_service_auto), (1, 1))
        long.recent_insurance_months = 4
        long.save(ignore_permissions=True)
        long.save(ignore_permissions=True)
        self.assertEqual((long.recent_insurance_months, long.recent_service_confirmed, long.recent_service_auto), (4, 1, 0))
        # a new illness date resets the manual values: BeeOne counts again
        long.date_from, long.date_to = "2026-03-03", "2026-03-12"
        long.save(ignore_permissions=True)
        self.assertEqual((long.recent_insurance_months, long.recent_service_confirmed, long.recent_service_auto), (12, 1, 1))

    def test_payroll_with_ssc_decides_a_month_before_the_hr_history(self):
        employee = self.employee("2020-01-01")
        # Mar–Oct 2025 accrued without SSC (e.g. unpaid), Nov 2025 with SSC; Dec–Feb not accrued → HR history
        for month in ("2025-03-01", "2025-04-01", "2025-05-01", "2025-06-01", "2025-07-01", "2025-08-01",
                      "2025-09-01", "2025-10-01"):
            self.accrual(employee, month, 0)
        self.accrual(employee, "2025-11-01", 2200)
        self.assertEqual(insurance.recent_insured_months(employee, "2026-03-02"), 4)
        doc = self.sick_leave(employee)
        self.assertEqual((doc.recent_insurance_months, doc.recent_service_confirmed), (4, 0))
        # a payroll with SSC posted later turns the BeeOne count over 6 on the next save
        for month in ("2025-03-01", "2025-04-01"):
            self.accrual(employee, month, 2200)
        doc.save(ignore_permissions=True)
        self.assertEqual((doc.recent_insurance_months, doc.recent_service_confirmed, doc.recent_service_auto), (6, 1, 1))

    def test_other_employee_records_of_the_same_person_count_and_gaps_do_not(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.payroll import make_employee_history

        earlier = self.employee("2024-01-01", organization=make_organization().name)
        make_employee_history(employee=earlier, period="2025-05-31", is_working=0)  # dismissed: Jan 2024 – May 2025
        person = frappe.db.get_value("Employee", earlier, "individual")
        current = self.employee("2025-12-15", individual=person)
        # Mar, Apr, May 2025 at the earlier employer + Dec, Jan, Feb here
        self.assertEqual(insurance.recent_insured_months(current, "2026-03-02"), 6)
        self.assertEqual(insurance.recent_insured_months(self.employee("2026-02-20"), "2026-03-02"), 1)

    def test_work_injury_needs_no_confirmation(self):
        doc = self.sick_leave(self.employee("2025-12-01"), sick_kind="work_injury")
        self.assertEqual(doc.recent_service_confirmed, 0)
        self.assertNoServiceWarning(doc)
        doc.submit()
        self.assertEqual(doc.docstatus, 1)
