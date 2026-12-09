# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The salary changed inside the pay month is paid per period, as in 1C.

A transfer from the 15th with a new «Оклад» gives two «Оклад» rows of the accrual: each with its ``date_from`` /
``date_to`` and its rate, paid for the hours worked in its period against the norm of the whole month. Without a change
the row is one, without dates, as before. March 2026: 22 weekdays = 176 h; 1–14 March = 10 weekdays (80 h), 15–31 March =
12 weekdays (96 h).
"""

import frappe

from beeone_app.payroll.accrual_fill import fill_accruals
from beeone_app.payroll.calc.salary import calc_salary
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_accounting_policy, make_business_unit, make_organization
from beeone_app.tests.factories.payroll import (
    make_earning_deduction_kind,
    make_employee,
    make_employee_history,
    make_planned_earnings,
    make_work_schedule,
)

PERIOD = "2026-03-01"


class TestSalarySplitPeriods(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_beeone_settings

        make_beeone_settings(use_time_tracking=1, use_payroll=1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        self.org = make_organization().name
        self.department = make_business_unit(unit_type="department").name
        self.schedule = make_work_schedule().name
        make_accounting_policy(organization=self.org, night_pay_percent=20)
        self.salary = make_earning_deduction_kind(calc_method="salary", calc_order=10).name

    def _employee(self, dismissal=None):
        values = {"organization": self.org, "hire_date": "2026-01-01"}
        if dismissal:
            values["dismissal_date"] = dismissal
        employee = make_employee(**values).name
        make_employee_history(employee=employee, period="2026-01-01", department=self.department,
                              work_schedule=self.schedule)
        if dismissal:
            make_employee_history(employee=employee, period=dismissal, is_working=0, department=self.department,
                                  work_schedule=self.schedule)
        make_planned_earnings(employee=employee, earning_kind=self.salary, amount=17600, period="2026-01-01")
        return employee

    def _transfer(self, employee, day, amount):
        """The transfer order: a new HR record and a new «Оклад» from the day."""
        make_employee_history(employee=employee, period=day, department=self.department, work_schedule=self.schedule)
        make_planned_earnings(employee=employee, earning_kind=self.salary, amount=amount, period=day)

    def _fill(self):
        doc = frappe.get_doc({"doctype": "Payroll Accrual", "organization": self.org, "department": self.department,
                              "pay_period": PERIOD, "posting_date": "2026-03-31"})
        fill_accruals(doc)
        return doc

    def _salary_rows(self, doc, employee):
        return [
            (float(r.rate), str(r.date_from) if r.date_from else None, str(r.date_to) if r.date_to else None,
             float(r.qty), float(r.amount))
            for r in doc.accruals if r.employee == employee and r.earning_kind == self.salary
        ]

    def _timesheet(self, employee, extra=None):
        """A posted timesheet of March: 8 h on every weekday; ``extra`` updates the day rows by date."""
        from datetime import date, timedelta

        sheet = frappe.get_doc({"doctype": "Timesheet", "organization": self.org, "department": self.department,
                                "period_month": PERIOD, "posting_date": "2026-03-31", "days": []})
        day = date(2026, 3, 1)
        while day.month == 3:
            if day.weekday() < 5:
                row = {"employee": employee, "work_date": day.isoformat(), "mark": "worked", "hours": 8}
                row.update((extra or {}).get(day.isoformat(), {}))
                sheet.append("days", row)
            day += timedelta(days=1)
        sheet.insert(ignore_permissions=True)
        sheet.submit()

    # ---------------------------------------------------------------- calc_salary by a period
    def test_calc_salary_counts_only_the_days_of_the_period_against_the_month_norm(self):
        employee = self._employee()
        whole = calc_salary(employee, 17600, PERIOD, self.org)
        self.assertEqual((whole["norm"], whole["worked"], whole["amount"]), (176, 176, 17600))
        first = calc_salary(employee, 17600, PERIOD, self.org, "2026-03-01", "2026-03-14")
        self.assertEqual((first["norm"], first["worked"], first["amount"]), (176, 80, 8000))
        second = calc_salary(employee, 22000, PERIOD, self.org, "2026-03-15", "2026-03-31")
        self.assertEqual((second["norm"], second["worked"], second["amount"]), (176, 96, 12000))

    # ---------------------------------------------------------------- the fill
    def test_transfer_on_the_15th_gives_two_rows_by_period(self):
        employee = self._employee()
        self._transfer(employee, "2026-03-15", 22000)
        doc = self._fill()
        self.assertEqual(
            self._salary_rows(doc, employee),
            [(17600, "2026-03-01", "2026-03-14", 80, 8000), (22000, "2026-03-15", "2026-03-31", 96, 12000)],
        )
        self.assertEqual(sum(float(r.amount) for r in doc.accruals if r.employee == employee), 20000)

    def test_transfer_by_the_timesheet(self):
        employee = self._employee()
        self._transfer(employee, "2026-03-15", 22000)
        # 2 March is a day off by the timesheet: 72 worked hours in the first period
        self._timesheet(employee, {"2026-03-02": {"mark": "day_off", "hours": 0}})
        doc = self._fill()
        self.assertEqual(
            self._salary_rows(doc, employee),
            [(17600, "2026-03-01", "2026-03-14", 72, 7200), (22000, "2026-03-15", "2026-03-31", 96, 12000)],
        )

    def test_special_hours_take_the_rate_of_their_period(self):
        employee = self._employee()
        self._transfer(employee, "2026-03-15", 22000)
        # 8 h overtime on 24 March, in the second period: 22000 / 176 × 8 × 2
        self._timesheet(employee, {"2026-03-24": {"hours": 16, "overtime_hours": 8}})
        doc = self._fill()
        rows = {r.earning_kind: r for r in doc.accruals if r.employee == employee and r.earning_kind != self.salary}
        self.assertEqual(float(rows["overtime_pay"].amount), 2000)
        self.assertEqual(float(rows["overtime_pay"].qty), 8)

    def test_no_change_gives_one_row_without_dates(self):
        employee = self._employee()
        doc = self._fill()
        self.assertEqual(self._salary_rows(doc, employee), [(17600, None, None, 176, 17600)])

    def test_dismissal_in_the_middle_of_the_month(self):
        employee = self._employee(dismissal="2026-03-20")
        doc = self._fill()
        # the HR record «does not work» of 20 March ends the employment: 2–19 March, 14 weekdays = 112 h (as before)
        self.assertEqual(self._salary_rows(doc, employee), [(17600, None, None, 112, 11200)])

    def test_transfer_and_dismissal_in_one_month(self):
        employee = self._employee(dismissal="2026-03-20")
        self._transfer(employee, "2026-03-10", 22000)
        doc = self._fill()
        # 1–9 March: 6 weekdays (48 h); 10–19 March worked (the HR record of 20 March ends it): 8 weekdays (64 h)
        self.assertEqual(
            self._salary_rows(doc, employee),
            [(17600, "2026-03-01", "2026-03-09", 48, 4800), (22000, "2026-03-10", "2026-03-20", 64, 8000)],
        )

    def test_inactive_record_ends_the_salary(self):
        employee = self._employee()
        make_planned_earnings(employee=employee, earning_kind=self.salary, amount=0, is_active=0, period="2026-03-15")
        doc = self._fill()
        self.assertEqual(self._salary_rows(doc, employee), [(17600, "2026-03-01", "2026-03-14", 80, 8000)])

    def test_refill_keeps_the_periods_and_the_totals_sum_both_rows(self):
        from beeone_app.payroll.calc.pit import document_taxable
        from beeone_app.payroll.calc.ssc import document_ssc_base

        employee = self._employee()
        self._transfer(employee, "2026-03-15", 22000)
        doc = self._fill()
        fill_accruals(doc)
        self.assertEqual(len(self._salary_rows(doc, employee)), 2)
        self.assertEqual(float(document_taxable(doc, employee)), 20000)
        self.assertEqual(float(document_ssc_base(doc, employee)), 20000)
        movements = doc.make_movements()
        accrued = [r for r in movements["Payroll Register"] if r["employee"] == employee and r["earning_kind"] == self.salary]
        self.assertEqual(sorted(float(r["amount"]) for r in accrued), [8000, 12000])
