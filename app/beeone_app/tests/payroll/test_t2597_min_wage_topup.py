"""T-2597 approved contract (нарахування-зарплати.md, А4а and «T-2597: доплата до мінімальної заробітної плати»):
the top-up to the minimum wage for a full, an incomplete and a part-time month, the ст. 3-1 exclusions, the tax and
SSC bases, and the populated PostgreSQL migration."""

from decimal import Decimal

import frappe

from beeone_app.patches.t2597_min_wage_topup import execute
from beeone_app.payroll.accrual_calc import recalc_deductions
from beeone_app.payroll.accrual_fill import fill_accruals
from beeone_app.payroll.calc.min_wage import KIND, month_minimum
from beeone_app.payroll.setup.earning_kinds import MIN_WAGE_EXCLUDED, ensure_predefined_kinds
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_business_unit, make_organization
from beeone_app.tests.factories.payroll import (
    add_accrual_row,
    make_earning_deduction_kind,
    make_employee,
    make_employee_history,
    make_payroll_register_row,
    make_planned_earnings,
    make_work_schedule,
)
from beeone_app.tests.factories.tax_reporting import make_tax_parameter

# March 2026: 22 weekdays of the five-day 8-hour schedule = 176 hours; min_wage 8 647 грн.
MIN_WAGE = 8647


class TestMinWageTopup(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_beeone_settings

        make_beeone_settings(use_payroll=1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        ensure_predefined_kinds()
        self.org = make_organization().name
        from beeone_app.company.tax_parameters import tax_parameter

        if tax_parameter("min_wage", None, "2026-03-31") != MIN_WAGE:
            # min_wage is common to all organizations (no override); the test transaction is rolled back
            frappe.db.delete("Tax Parameter", {"parameter": "min_wage", "valid_from": "2026-03-01"})
            make_tax_parameter(parameter="min_wage", valid_from="2026-03-01", value=MIN_WAGE)
        self.department = make_business_unit(unit_type="department").name
        self.schedule = make_work_schedule().name

    def _employee(self, hired="2026-01-01", employment_type="main", schedule=None):
        employee = make_employee(organization=self.org, hire_date=hired, employment_type=employment_type).name
        make_employee_history(
            employee=employee,
            period=hired,
            department=self.department,
            employment_type=employment_type,
            work_schedule=schedule or self.schedule,
        )
        return employee

    def _doc(self):
        return frappe.get_doc(
            {
                "doctype": "Payroll Accrual",
                "organization": self.org,
                "pay_period": "2026-03-01",
                "posting_date": "2026-03-31",
            }
        )

    def _filled(self, employee, salary, period="2026-01-01"):
        make_planned_earnings(employee=employee, earning_kind="salary", amount=salary, period=period)
        doc = self._doc()
        fill_accruals(doc)
        return doc

    @staticmethod
    def _rows(doc, employee=None):
        return {r.earning_kind: r for r in doc.accruals if employee is None or r.employee == employee}

    def test_full_month_salary_below_minimum_gets_the_difference(self):
        employee = self._employee()
        doc = self._filled(employee, 6000)
        rows = self._rows(doc)
        self.assertEqual(rows["salary"].amount, 6000)
        topup = rows[KIND]
        self.assertEqual((topup.amount, topup.rate, topup.qty, topup.is_manual), (2647, 2647, 176, 0))
        self.assertEqual(topup.department, rows["salary"].department)
        self.assertEqual(topup.business_line, rows["salary"].business_line)
        self.assertTrue(topup.income_expense_item)
        self.assertEqual(sum(r.amount for r in doc.accruals), MIN_WAGE)
        # «Заповнити» again and «Розрахувати утримання» do not duplicate the row.
        fill_accruals(doc)
        recalc_deductions(doc)
        self.assertEqual([r.earning_kind for r in doc.accruals].count(KIND), 1)
        self.assertEqual(sum(r.amount for r in doc.accruals), MIN_WAGE)

    def test_incomplete_month_minimum_is_proportional_to_worked_time(self):
        # Hired on 16.03.2026: 12 weekdays = 96 of 176 hours.
        employee = self._employee(hired="2026-03-16")
        self.assertEqual(
            month_minimum(employee, "2026-03-01", self.org),
            {"minimum": Decimal("4716.55"), "worked": Decimal(96), "norm": Decimal(176)},
        )
        rows = self._rows(self._filled(employee, 6000, "2026-03-16"))
        self.assertEqual(rows["salary"].amount, 3272.73)  # 6000 × 96 / 176
        self.assertEqual((rows[KIND].amount, rows[KIND].qty), (1443.82, 96))  # 4716.55 − 3272.73

    def test_part_time_schedule_uses_full_time_norm(self):
        half = make_work_schedule(
            weekdays=[{"weekday": day, "hours": 4.0 if day <= 5 else 0.0} for day in range(1, 8)],
            full_time_schedule=self.schedule,
        ).name
        for employment_type in ("main", "part_time"):
            with self.subTest(employment_type=employment_type):
                employee = self._employee(employment_type=employment_type, schedule=half)
                self.assertEqual(month_minimum(employee, "2026-03-01", self.org)["minimum"], Decimal("4323.50"))
                rows = self._rows(self._filled(employee, 3000))
                self.assertEqual(rows["salary"].amount, 3000)  # own norm of 88 hours is met
                self.assertEqual((rows[KIND].amount, rows[KIND].qty), (1323.50, 88))

    def test_no_topup_at_or_above_minimum_civil_contract_or_without_min_wage(self):
        cases = (
            (self._employee(), MIN_WAGE),
            (self._employee(), 12000),
            (self._employee(employment_type="civil_contract"), 3000),
        )
        for employee, salary in cases:
            with self.subTest(salary=salary):
                self.assertNotIn(KIND, self._rows(self._filled(employee, salary)))
        employee = self._employee()
        frappe.db.delete("Tax Parameter", {"parameter": "min_wage"})
        self.assertIsNone(month_minimum(employee, "2026-03-01", self.org))

    def test_article_3_1_exclusions_are_not_compared(self):
        employee = self._employee()
        aid = make_earning_deduction_kind(min_wage_excluded=1).name  # e.g. «Матеріальна допомога»
        doc = self._doc()
        for kind, amount in (
            ("salary", 6000),
            ("overtime_pay", 1600),
            ("night_pay", 160),
            ("holiday_pay", 800),
            ("holiday_bonus", 1000),
            ("vacation_pay", 900),
            (aid, 500),
            ("bonus", 1000),  # a regular bonus is a wage and is compared
        ):
            add_accrual_row(doc, employee, kind, amount, department=self.department)
        recalc_deductions(doc)
        rows = self._rows(doc)
        self.assertEqual(rows[KIND].amount, 1647)  # 8647 − (6000 + 1000)
        self.assertEqual(sum(r.amount for r in doc.accruals), 13607)
        for code in ("overtime_pay", "night_pay", "holiday_pay", "holiday_bonus", "vacation_pay", KIND):
            self.assertEqual(frappe.db.get_value("Earning Deduction Kind", code, "min_wage_excluded"), 1, code)
        for code in ("salary", "hourly_pay", "bonus", "indexation"):
            self.assertEqual(frappe.db.get_value("Earning Deduction Kind", code, "min_wage_excluded"), 0, code)

    def test_topup_is_in_pit_military_levy_and_ssc_bases(self):
        from beeone_app.payroll.calc.pit import document_taxable
        from beeone_app.payroll.calc.ssc import document_ssc_base

        employee = self._employee()
        doc = self._filled(employee, 6000)
        kind = frappe.db.get_value("Earning Deduction Kind", KIND, ["is_taxable", "in_ssc_base"], as_dict=True)
        self.assertEqual((kind.is_taxable, kind.in_ssc_base), (1, 1))
        recalc_deductions(doc)
        self.assertEqual(document_taxable(doc, employee), Decimal(MIN_WAGE))
        self.assertEqual(document_ssc_base(doc, employee), Decimal(MIN_WAGE))
        deductions = {r.earning_kind: r for r in doc.deductions}
        amounts = {k: (float(r.base_amount), float(r.amount)) for k, r in deductions.items()}
        self.assertEqual(amounts["pit"], (MIN_WAGE, 1556.46))
        self.assertEqual(amounts["military_levy"], (MIN_WAGE, 432.35))
        self.assertEqual(float(sum(Decimal(str(r.amount)) for r in doc.contributions)), 1902.34)
        self.assertEqual(doc.total_accrued, MIN_WAGE)

    def test_earlier_posted_documents_of_the_month_count(self):
        employee = self._employee()
        for kind, amount in (("salary", 6000), (KIND, 1000), ("overtime_pay", 2000)):
            make_payroll_register_row(organization=self.org, employee=employee, earning_kind=kind, amount=amount)
        doc = self._doc()
        add_accrual_row(doc, employee, "bonus", 500, department=self.department)
        recalc_deductions(doc)
        self.assertEqual(self._rows(doc)[KIND].amount, 1147)  # 8647 − 6500 − the 1000 already accrued

    def test_manual_topup_row_is_kept(self):
        employee = self._employee()
        doc = self._filled(employee, 6000)
        row = self._rows(doc)[KIND]
        row.amount = row.rate = 100
        row.is_manual = 1
        recalc_deductions(doc)
        fill_accruals(doc)
        topups = [r for r in doc.accruals if r.earning_kind == KIND]
        self.assertEqual([(r.amount, r.is_manual) for r in topups], [(100, 1)])

    def test_full_time_schedule_validation(self):
        part = make_work_schedule(full_time_schedule=self.schedule)
        part.full_time_schedule = part.name
        with self.assertRaises(frappe.ValidationError):
            part.save(ignore_permissions=True)
        with self.assertRaises(frappe.ValidationError):
            make_work_schedule(full_time_schedule=part.name)

    def test_flag_only_for_accruals(self):
        with self.assertRaises(frappe.ValidationError):
            make_earning_deduction_kind(earning_class="deduction", is_taxable=0, in_ssc_base=0, min_wage_excluded=1)

    def test_populated_postgresql_migration_preserves_values_and_references(self):
        self.assertEqual(frappe.db.db_type, "postgres")
        employee = self._employee()
        doc = self._filled(employee, 6000)
        doc.insert(ignore_permissions=True)
        refs = [(r.name, r.earning_kind, r.amount) for r in doc.accruals]
        # Reproduce a pre-T-2597 database: the flag unset and a new kind missing. No savepoint: creating the missing
        # kinds commits (create_predefined_items), and the migration itself restores exactly this state.
        frappe.db.set_value(
            "Earning Deduction Kind", {"name": ("in", MIN_WAGE_EXCLUDED)}, "min_wage_excluded", 0, update_modified=False
        )
        custom = make_earning_deduction_kind().name
        frappe.db.delete("Earning Deduction Kind", {"name": "holiday_bonus"})
        for _ in range(2):
            execute()
        for code in MIN_WAGE_EXCLUDED:
            self.assertEqual(frappe.db.get_value("Earning Deduction Kind", code, "min_wage_excluded"), 1, code)
        self.assertEqual(frappe.db.get_value("Earning Deduction Kind", custom, "min_wage_excluded"), 0)
        self.assertEqual(frappe.db.get_value("Earning Deduction Kind", "salary", "min_wage_excluded"), 0)
        self.assertTrue(frappe.db.exists("Earning Deduction Kind", "holiday_bonus"))
        self.assertEqual(frappe.db.count("Earning Deduction Kind", {"name": KIND}), 1)
        self.assertEqual(
            [(r.name, r.earning_kind, r.amount) for r in frappe.get_doc("Payroll Accrual", doc.name).accruals], refs
        )

    def test_migration_conflict_preserves_kind_and_reference(self):
        employee = self._employee()
        doc = self._filled(employee, 6000)
        doc.insert(ignore_permissions=True)
        frappe.db.set_value("Earning Deduction Kind", KIND, {"calc_method": "manual", "title": "Existing custom kind"})
        before = frappe.get_doc("Earning Deduction Kind", KIND).as_dict()
        with self.assertRaises(frappe.ValidationError):
            execute()
        self.assertEqual(frappe.get_doc("Earning Deduction Kind", KIND).as_dict(), before)
        self.assertTrue(frappe.db.exists("Payroll Accrual Item", {"parent": doc.name, "earning_kind": KIND}))

    def test_additive_schema_sync_on_populated_legacy_tables(self):
        from frappe.database.postgres.schema import PostgresTable

        self.assertEqual(frappe.db.db_type, "postgres")
        kept = frappe.db.get_value("Earning Deduction Kind", "salary", ["title", "calc_method", "is_taxable"], as_dict=True)
        schedule = frappe.db.get_value("Work Schedule", self.schedule, ["title", "schedule_type"], as_dict=True)
        frappe.db.savepoint("t2597_legacy_schema")
        try:
            # Only the leased test database, inside a rollback-only savepoint: the pre-T-2597 tables.
            frappe.db.sql('ALTER TABLE "tabEarning Deduction Kind" DROP COLUMN min_wage_excluded')
            frappe.db.sql('ALTER TABLE "tabWork Schedule" DROP COLUMN full_time_schedule')
            for _ in range(2):
                for doctype in ("Earning Deduction Kind", "Work Schedule"):
                    table = PostgresTable(doctype)
                    table.validate()
                    table.sync()  # the additive sync of bench migrate, without the commit of updatedb
                execute()
            self.assertEqual(
                frappe.db.get_value("Earning Deduction Kind", "salary", list(kept), as_dict=True), kept
            )
            self.assertEqual(frappe.db.get_value("Work Schedule", self.schedule, list(schedule), as_dict=True), schedule)
            self.assertIsNone(frappe.db.get_value("Work Schedule", self.schedule, "full_time_schedule"))
            for code in MIN_WAGE_EXCLUDED:
                self.assertEqual(frappe.db.get_value("Earning Deduction Kind", code, "min_wage_excluded"), 1, code)
            self.assertEqual(frappe.db.get_value("Earning Deduction Kind", "salary", "min_wage_excluded"), 0)
        finally:
            frappe.db.rollback(save_point="t2597_legacy_schema")
