"""T-2589 source contract: full months, compensation exclusion and safe openings.

Synthetic populated PostgreSQL cases are independent of the private 1C dump.
"""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import frappe

from beeone_app.migration.utp import payroll, payroll_history as migration
from beeone_app.payroll import absences
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.payroll import (
    make_employee, make_employee_history, make_payroll_accrual, make_work_schedule,
)


class TestUTPHistory(HiveFirmTestCase):
    def context(self, employee, records=None, accrual=None):
        return SimpleNamespace(
            pkg=SimpleNamespace(records=lambda kind: iter(records or []) if kind == payroll.VACATION else iter([{"Ссылка": {"ref": "employee"}}])),
            ref=lambda value, kind: employee if kind == "Employee" else accrual,
        )

    def test_complete_working_year_including_leap_day_is_24_days(self):
        for start, end in (("2024-01-01", "2024-12-31"), ("2025-02-14", "2026-02-13")):
            self.assertEqual(migration.earned_days(set(absences.days_between(start, end))), Decimal(24))
        self.assertEqual(migration.earned_days(set()), 0)
        self.assertEqual(migration.earned_days(set(absences.days_between("2026-01-01", "2026-01-31"))), Decimal("2.04"))

    def test_midmonth_hire_does_not_enter_vacation_average(self):
        employee = make_employee()
        make_employee_history(employee=employee.name, period="2026-07-15")
        doc = frappe._dict(employee=employee.name, organization=employee.organization, date_from="2026-09-10", earnings=[])
        with patch.object(absences, "_month_earnings", return_value=(Decimal(10000), True)):
            rows = absences.earnings_rows(doc)
        self.assertEqual([str(r["month"]) for r in rows], ["2026-08-01"])
        self.assertEqual((rows[0]["days"], rows[0]["counted"]), (31, Decimal(10000)))

    def test_hire_on_first_scheduled_workday_includes_month(self):
        employee = make_employee()
        schedule = make_work_schedule()
        # August 1, 2026 is Saturday, first scheduled day Monday August 3.
        make_employee_history(employee=employee.name, period="2026-08-03", work_schedule=schedule.name)
        doc = frappe._dict(employee=employee.name, organization=employee.organization, date_from="2026-09-10", earnings=[])
        with patch.object(absences, "_month_earnings", return_value=(Decimal(10000), True)):
            rows = absences.earnings_rows(doc)
        self.assertEqual([str(r["month"]) for r in rows], ["2026-08-01"])
        # The entire qualified month is the calculation period (№100 п.2).
        self.assertEqual(rows[0]["days"], 31)

    def test_compensation_repair_is_idempotent_and_preserves_money_and_references(self):
        employee = make_employee()
        accrual = make_payroll_accrual(organization=employee.organization)
        row = frappe.get_doc({"doctype": "Payroll Accrual Item", "parent": accrual.name, "parenttype": "Payroll Accrual",
                              "parentfield": "accruals", "employee": employee.name, "earning_kind": "vacation_pay", "amount": 1956.5, "qty": 10})
        row.db_insert()
        source = {"Ссылка": {"ref": "compensation"}, "ВидДокументаОтпуск": {"value": "КомпенсацияОтпуска"},
                  "Начисления": [{"Сотрудник": {"ref": "employee"}, "Результат": 1956.5, "ОплаченоДнейЧасов": 10}]}
        ctx = self.context(employee.name, [source], accrual.name)
        self.assertEqual(migration.correct_compensation(ctx), [row.name])
        self.assertEqual(migration.correct_compensation(ctx), [])
        saved = frappe.get_doc("Payroll Accrual Item", row.name)
        self.assertEqual((saved.parent, saved.employee, saved.amount, saved.qty, saved.earning_kind),
                         (accrual.name, employee.name, 1956.5, 10, "vacation_comp"))
        # Imported money remains accessible, but compensation is not average-pay income.
        frappe.db.set_value("Payroll Accrual", accrual.name, "docstatus", 1)
        self.assertEqual(absences._month_earnings(employee.organization, employee.name, date(2026, 3, 1), False), (Decimal(0), False))
        source["Начисления"][0]["Результат"] = 999
        with self.assertRaisesRegex(ValueError, "compensation .* conflict"):
            migration.correct_compensation(ctx)
        self.assertEqual(frappe.db.get_value("Payroll Accrual Item", row.name, "amount"), 1956.5)

    def test_opening_rerun_preserves_accountants_change(self):
        employee = make_employee()
        make_employee_history(employee=employee.name, period="2025-11-19")
        ctx = self.context(employee.name)
        rows = migration.opening_balances(ctx)
        self.assertEqual((rows[0]["earned"], rows[0]["balance"]), (24, 24))
        self.assertEqual(str(frappe.db.get_value("Employee", employee.name, "vacation_opening_date")), "2026-11-19")
        frappe.db.set_value("Employee", employee.name, "vacation_opening_days", 17)
        self.assertEqual(migration.opening_balances(ctx)[0]["status"], "preserved")
        self.assertEqual(frappe.db.get_value("Employee", employee.name, "vacation_opening_days"), 17)

    def test_ambiguous_register_dates_fail_without_replacing_document(self):
        employee = make_employee()
        accrual = make_payroll_accrual(organization=employee.organization)
        ctx = self.context(employee.name, accrual=accrual.name)
        src = SimpleNamespace(employees={"source": [{"Период": "2026-03-01T00:00:00"}, {"Период": "2026-03-31T00:00:00"}]})
        with self.assertRaisesRegex(ValueError, "multiple source movement periods"):
            migration.sync_accrual_dates(ctx, src, {"Ссылка": {"ref": "source"}})
        self.assertTrue(frappe.db.exists("Payroll Accrual", accrual.name))

    def test_statutory_calendar_is_not_reduced_to_match_source_average(self):
        employee = make_employee()
        make_employee_history(employee=employee.name, period="2025-10-15")
        doc = frappe._dict(employee=employee.name, organization=employee.organization, date_from="2026-04-28", earnings=[])
        with patch.object(absences, "_month_earnings", return_value=(Decimal(12500), True)):
            rows = absences.earnings_rows(doc)
        self.assertEqual(len(rows), 5)
        self.assertEqual(sum(r["days"] for r in rows), 151)
        # 1C control uses 150 days and 416.67, but that must remain a reported
        # discrepancy rather than an assertion weakened to accept that calendar.
        self.assertEqual(migration.money(sum(r["counted"] for r in rows) / 151), Decimal("413.91"))
