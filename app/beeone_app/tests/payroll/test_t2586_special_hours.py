"""T-2586 approved contract: special-hour inputs, automatic pay, taxes/average and populated PG migration."""

from datetime import date
from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.patches.t2586_special_hours import execute
from beeone_app.payroll.accrual_fill import add_employees, fill_accruals
from beeone_app.payroll.calc.hourly import calc_hourly
from beeone_app.payroll.calc.salary import calc_salary
from beeone_app.payroll.calc.special_hours import KINDS, calculate
from beeone_app.payroll.doctype.timesheet.timesheet_form import (
    apply_mark,
    validate_special_hours,
)
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import (
    make_accounting_policy,
    make_business_unit,
    make_organization,
)
from beeone_app.tests.factories.payroll import (
    make_employee,
    make_employee_history,
    make_planned_earnings,
    make_work_schedule,
)


class TestSpecialHours(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_beeone_settings

        # the accruals need the option «Зарплата і персонал» (KOM-100)
        make_beeone_settings(use_time_tracking=1, use_payroll=1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        self.org = make_organization().name
        self.department = make_business_unit(unit_type="department").name
        self.schedule = make_work_schedule().name
        self.employee = make_employee(organization=self.org, hire_date="2026-01-01").name
        make_employee_history(employee=self.employee, department=self.department, work_schedule=self.schedule)
        self.policy = make_accounting_policy(organization=self.org, night_pay_percent=20)
        self.sheet = frappe.get_doc(
            {
                "doctype": "Timesheet",
                "organization": self.org,
                "department": self.department,
                "period_month": "2026-03-01",
                "posting_date": "2026-03-31",
                "days": [],
            }
        )
        # March 2026: 22 weekdays = 176h; 8h overtime + 8h holiday above norm.
        for day in range(2, 24):
            self.sheet.append(
                "days", {"employee": self.employee, "work_date": f"2026-03-{day:02d}", "mark": "worked", "hours": 8}
            )
        self.sheet.append(
            "days",
            {
                "employee": self.employee,
                "work_date": "2026-03-24",
                "mark": "worked",
                "hours": 8,
                "overtime_hours": 8,
                "night_hours": 4,
            },
        )
        self.sheet.append(
            "days",
            {
                "employee": self.employee,
                "work_date": "2026-03-25",
                "mark": "worked",
                "hours": 8,
                "holiday_hours": 8,
                "holiday_overtime_hours": 8,
                "night_hours": 4,
            },
        )
        self.sheet.days[0].holiday_hours = 8  # paid once in the base; premium adds once
        self.sheet.insert(ignore_permissions=True)
        self.sheet.submit()

    def _doc(self, method="salary", rate=17600):
        kind = "salary" if method == "salary" else "hourly_pay"
        make_planned_earnings(employee=self.employee, earning_kind=kind, amount=rate, period="2026-01-01")
        return frappe.get_doc(
            {
                "doctype": "Payroll Accrual",
                "organization": self.org,
                "department": self.department,
                "pay_period": "2026-03-01",
                "posting_date": "2026-03-31",
            }
        )

    def _fill(self, doc):
        fill_accruals(doc)
        return {r.earning_kind: r for r in doc.accruals}

    def test_salary_and_special_pay_exact_amounts(self):
        base = calc_salary(self.employee, 17600, "2026-03-01", self.org)
        self.assertEqual((base["norm"], base["worked"], base["overtime"], base["amount"]), (176, 176, 8, 17600))
        rows = self._fill(self._doc())
        self.assertEqual(
            {k: rows[k].amount for k in KINDS}, {"overtime_pay": 1600, "night_pay": 160, "holiday_pay": 2400}
        )
        self.assertEqual(sum(r.amount for r in rows.values()), 21760)
        for k in KINDS:
            self.assertEqual(rows[k].department, self.department)
            self.assertTrue(rows[k].income_expense_item)

    def test_hourly_base_excludes_excess_and_uses_tariff(self):
        self.assertEqual(calc_hourly(self.employee, 100, "2026-03-01", self.org), {"qty": 176, "amount": 17600})
        rows = self._fill(self._doc("hourly", 100))
        self.assertEqual(rows["hourly_pay"].amount, 17600)
        self.assertEqual([rows[k].amount for k in KINDS], [1600, 160, 2400])

    def test_night_percentage_effective_policy_and_minimum(self):
        # Policy on month end, future changes do not affect March.
        make_accounting_policy(organization=self.org, valid_from="2026-03-01", night_pay_percent=35)
        make_accounting_policy(organization=self.org, valid_from="2026-04-01", night_pay_percent=50)
        self.assertEqual(calculate(self.employee, "hourly", 100, "2026-03-01", self.org)["night_pay"]["amount"], 280)
        for percent in (0, -1, 19.99):
            with self.subTest(percent=percent), self.assertRaises(frappe.ValidationError):
                make_accounting_policy(organization=self.org, valid_from="2026-05-01", night_pay_percent=percent)

    def test_default_night_percentage(self):
        with mock.patch("beeone_app.company.policy.policy_on_date", return_value=None):
            self.assertEqual(
                calculate(self.employee, "hourly", 100, "2026-03-01", self.org)["night_pay"]["amount"], 160
            )

    def test_repeat_fill_pick_and_manual_override(self):
        doc = self._doc()
        rows = self._fill(doc)
        rows["night_pay"].amount = 777
        rows["night_pay"].is_manual = 1
        rows = self._fill(doc)
        self.assertEqual(len(rows), 4)
        self.assertEqual(len(doc.accruals), 4)
        self.assertEqual(rows["night_pay"].amount, 777)
        add_employees(doc, [self.employee])
        self.assertEqual(len(doc.accruals), 4)
        self.assertEqual(sum(r.amount for r in doc.accruals), 22377)

    def test_draft_cancelled_other_org_and_month_do_not_supply_hours(self):
        self.sheet.cancel()
        self.assertEqual(calculate(self.employee, "hourly", 100, "2026-03-01", self.org), {})
        self.assertEqual(calculate(self.employee, "hourly", 100, "2026-02-01", self.org), {})
        self.assertEqual(calculate(self.employee, "hourly", 100, "2026-03-01", make_organization().name), {})
        draft = frappe.copy_doc(self.sheet)
        draft.docstatus = 0
        draft.insert(ignore_permissions=True)
        self.assertEqual(calculate(self.employee, "hourly", 100, "2026-03-01", self.org), {})

    def test_zero_special_hours_no_added_rows(self):
        for row in self.sheet.days:
            row.overtime_hours = row.night_hours = row.holiday_hours = row.holiday_overtime_hours = 0
        # Write as posted edit so the actual timesheet validation applies.
        self.sheet.save(ignore_permissions=True)
        self.assertEqual(calculate(self.employee, "hourly", 100, "2026-03-01", self.org), {})
        self.assertEqual(len(self._fill(self._doc())), 1)

    def test_invalid_hours_are_rejected_on_save(self):
        row = self.sheet.days[0]
        for values in (
            {"night_hours": -1},
            {"night_hours": 9},
            {"holiday_overtime_hours": 9},
            {"holiday_hours": 8, "overtime_hours": 1},
            {"holiday_hours": 0, "holiday_overtime_hours": 1},
            {"mark": "idle", "night_hours": 1},
        ):
            previous = row.as_dict()
            row.update(values)
            with self.subTest(values=values), self.assertRaises(frappe.ValidationError):
                self.sheet.validate()
            row.update(previous)

    def test_night_overlap_allowed_and_mark_change_clears(self):
        row = self.sheet.days[-1]
        validate_special_hours(row, 24)  # holiday 8, excess 8, night 4: valid overlap
        apply_mark(self.sheet, row, "vacation")
        self.assertEqual(
            [row.get(f) for f in ("hours", "overtime_hours", "night_hours", "holiday_hours", "holiday_overtime_hours")],
            [0, 0, 0, 0, 0],
        )

    def test_ambiguous_rates_fail_instead_of_silent_choice(self):
        doc = self._doc()
        make_planned_earnings(employee=self.employee, earning_kind="hourly_pay", amount=100, period="2026-01-01")
        with self.assertRaises(frappe.ValidationError):
            fill_accruals(doc)

    def test_taxes_ssc_and_average_include_all_three(self):
        from beeone_app.payroll.absences import _month_earnings
        from beeone_app.payroll.calc.military_levy import calc_military_levy
        from beeone_app.payroll.calc.pit import calc_pit, document_taxable
        from beeone_app.payroll.calc.ssc import calc_ssc, document_ssc_base

        doc = self._doc()
        self._fill(doc)
        self.assertEqual(document_taxable(doc, self.employee), Decimal(21760))
        self.assertEqual(document_ssc_base(doc, self.employee), Decimal(21760))
        self.assertEqual(calc_pit(doc, self.employee)["amount"], Decimal("3916.80"))
        self.assertEqual(calc_military_levy(doc, self.employee)["amount"], Decimal("1088.00"))
        self.assertEqual(calc_ssc(doc, self.employee)["amount"], Decimal("4787.20"))
        # Persist source rows; status set directly isolates average's SQL source from posting side effects.
        doc.insert(ignore_permissions=True)
        frappe.db.set_value("Payroll Accrual", doc.name, "docstatus", 1)
        for sick in (False, True):
            self.assertEqual(_month_earnings(self.org, self.employee, date(2026, 3, 1), sick), (Decimal(21760), True))

    def test_populated_postgresql_migration_preserves_values_and_references(self):
        self.assertEqual(frappe.db.db_type, "postgres")
        doc = self._doc()
        self._fill(doc)
        doc.insert(ignore_permissions=True)
        before = frappe.db.get_value(
            "Timesheet Day",
            self.sheet.days[-1].name,
            ["employee", "hours", "holiday_hours", "holiday_overtime_hours", "parent"],
            as_dict=True,
        )
        refs = [(r.name, r.earning_kind, r.amount) for r in doc.accruals]
        # Re-running the post-sync migration preserves populated documents and their references.
        for _ in range(2):
            execute()
        self.assertEqual(
            frappe.db.get_value("Timesheet Day", self.sheet.days[-1].name, list(before), as_dict=True), before
        )
        self.assertEqual(frappe.db.get_value("Timesheet Day", self.sheet.days[0].name, "night_hours"), 0)
        self.assertEqual(frappe.db.get_value("Accounting Policy", self.policy.name, "night_pay_percent"), 20)
        self.assertEqual(
            [(r.name, r.earning_kind, r.amount) for r in frappe.get_doc("Payroll Accrual", doc.name).accruals], refs
        )
        self.assertEqual(frappe.db.count("Earning Deduction Kind", {"name": ["in", KINDS]}), 3)

    def test_migration_conflict_preserves_kind_and_reference(self):
        doc = self._doc()
        self._fill(doc)
        doc.insert(ignore_permissions=True)
        frappe.db.set_value(
            "Earning Deduction Kind", "night_pay", {"calc_method": "manual", "title": "Existing custom kind"}
        )
        before = frappe.get_doc("Earning Deduction Kind", "night_pay").as_dict()
        with self.assertRaises(frappe.ValidationError):
            execute()
        self.assertEqual(frappe.get_doc("Earning Deduction Kind", "night_pay").as_dict(), before)
        self.assertTrue(frappe.db.exists("Payroll Accrual Item", {"parent": doc.name, "earning_kind": "night_pay"}))

    def test_additive_schema_sync_on_populated_legacy_tables(self):
        from frappe.database.postgres.schema import PostgresTable

        self.assertEqual(frappe.db.db_type, "postgres")
        before = frappe.db.get_value(
            "Timesheet Day", self.sheet.days[-1].name, ["employee", "hours", "overtime_hours", "parent"], as_dict=True
        )
        policy_before = frappe.db.get_value(
            "Accounting Policy", self.policy.name, ["organization", "valid_from", "tax_system"], as_dict=True
        )
        frappe.db.savepoint("t2586_legacy_schema")
        try:
            # Only the leased test database, inside a rollback-only savepoint. Reproduce pre-T-2586 tables.
            for field in ("night_hours", "holiday_hours", "holiday_overtime_hours"):
                frappe.db.sql(f'ALTER TABLE "tabTimesheet Day" DROP COLUMN "{field}"')
            frappe.db.sql('ALTER TABLE "tabAccounting Policy" DROP COLUMN night_pay_percent')
            for _ in range(2):
                for doctype in ("Timesheet Day", "Accounting Policy"):
                    table = PostgresTable(doctype)
                    table.validate()
                    table.sync()  # Same additive sync as bench migrate, without updatedb's commit.
                execute()
            self.assertEqual(
                frappe.db.get_value("Timesheet Day", self.sheet.days[-1].name, list(before), as_dict=True), before
            )
            self.assertEqual(
                frappe.db.get_value("Accounting Policy", self.policy.name, list(policy_before), as_dict=True),
                policy_before,
            )
            self.assertEqual(
                frappe.db.get_value(
                    "Timesheet Day",
                    self.sheet.days[-1].name,
                    ["night_hours", "holiday_hours", "holiday_overtime_hours"],
                ),
                (0, 0, 0),
            )
            self.assertEqual(frappe.db.get_value("Accounting Policy", self.policy.name, "night_pay_percent"), 20)
        finally:
            frappe.db.rollback(save_point="t2586_legacy_schema")

    def test_salary_prorating_excludes_overtime_and_rounds_special_pay(self):
        # Only two workdays, 10h each, including 2h overtime; no cap masks the exclusion.
        for row in self.sheet.days:
            row.hours = row.overtime_hours = row.night_hours = row.holiday_hours = row.holiday_overtime_hours = 0
        for row in self.sheet.days[:2]:
            row.hours = 10
            row.overtime_hours = 2
            row.night_hours = 1.25
        self.sheet.save(ignore_permissions=True)
        base = calc_salary(self.employee, 20000, "2026-03-01", self.org)
        self.assertEqual((base["worked"], base["amount"], base["overtime"]), (16, 1818.18, 4))
        extra = calculate(self.employee, "salary", 20000, "2026-03-01", self.org)
        self.assertEqual(
            extra, {"overtime_pay": {"qty": 4, "amount": 909.09}, "night_pay": {"qty": 2.5, "amount": 56.82}}
        )

    def test_import_worked_time_does_not_double_count_holiday_overtime(self):
        from beeone_app.payroll.doctype.timesheet.timesheet import apply_worked_time

        row = self.sheet.days[0]
        row.night_hours = 2
        with mock.patch(
            "beeone_app.payroll.doctype.timesheet.timesheet.worked_time_by_day",
            return_value={(self.employee, date(2026, 3, 2)): 10},
        ):
            apply_worked_time(self.sheet)
        self.assertEqual(
            (row.hours, row.overtime_hours, row.holiday_hours, row.holiday_overtime_hours, row.night_hours),
            (10, 0, 8, 2, 2),
        )
        self.sheet.validate()

    def test_recurring_special_kind_does_not_override_timesheet_calculation(self):
        doc = self._doc()
        make_planned_earnings(employee=self.employee, earning_kind="night_pay", amount=777, period="2026-01-01")
        rows = self._fill(doc)
        self.assertEqual(rows["night_pay"].amount, 160)
        self.assertEqual(len(doc.accruals), 4)
