# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Contract tests for T-2258: posting of Payroll Accrual and Timesheet.

Source of truth: docs/зарплата/нарахування-зарплати.md (Рухи по регістрах) and docs/зарплата/табель.md
(Рухи по регістрах: «Рухів по регістрах немає»).

Contract fixed by the tests:
- the registers written by Payroll Accrual (Payroll Register, Payroll Settlements, Income Expense, Work In Progress)
  are declared in Document Movements by `ensure_movement_registers`, which is connected in `core/registration.py`;
- a posted accrual writes «Нарахування і утримання» by the three tables, the debt to the employee by `net_pay`
  (the employer SSC is not in it) and the expense (the resource `expense`, positive; negative means storno) of the rows without a production order;
  cancelling removes them;
- a posted Timesheet writes nothing (the docs: the accrual reads the posted timesheet directly); the Worked Time
  Register is written only by Time Sheet Entry.
"""

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tests.base import BeeOneTestCase

ACCRUAL = "Payroll Accrual"
REGISTERS = ["Payroll Register", "Payroll Settlements", "Income Expense", "Work In Progress"]


def _rows(register, doc):
    return frappe.get_all(
        register,
        filters={"registrar_type": doc.doctype, "registrar": doc.name},
        fields=["*"],
        order_by="creation, name",
    )


class TestT2258PayrollMovements(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.addCleanup(setattr, frappe.local, "lang", previous_lang)
        self.addCleanup(clear_settings_cache)
        from beeone_app.company.settings import get_setting
        from beeone_app.tests.factories.company import (
            make_business_unit,
            make_currency,
            make_organization,
        )
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        self.organization = make_organization().name
        # a fresh database has none of the defaults of the settings; they are written without the form checks
        values = {"accounting_start_date": "2026-01-01", "default_organization": self.organization, "use_payroll": 1}
        if not get_setting("accounting_currency"):
            values["accounting_currency"] = make_currency("UAH").name
        if not get_setting("default_business_line"):
            values["default_business_line"] = make_business_line().name
        for fieldname, value in values.items():
            frappe.db.set_single_value("BeeOne Settings", fieldname, value)
        clear_settings_cache()
        self.analytics = {
            "department": make_business_unit(unit_type="department").name,
            "business_line": make_business_line().name,
            "income_expense_item": make_income_expense_item().name,
        }
        self.salary = make_earning_deduction_kind(calc_method="manual").name
        self.pit = frappe.db.get_value("Earning Deduction Kind", {"code": "pit"}, "name")
        self.ssc = frappe.db.get_value("Earning Deduction Kind", {"code": "ssc"}, "name")
        self.employee = self._worker()

    def _worker(self):
        from beeone_app.tests.factories.payroll import make_employee, make_employee_history

        employee = make_employee(organization=self.organization, hire_date="2026-01-01").name
        make_employee_history(employee=employee, period="2026-01-01", is_working=1, employment_type="main")
        return employee

    def _accrual(self, accrued=20000, **row):
        """Accrual of one salary row; withholdings and contributions are calculated by the document's own command."""
        from beeone_app.payroll.accrual_calc import recalc_deductions

        doc = frappe.get_doc(
            {
                "doctype": ACCRUAL,
                "organization": self.organization,
                "pay_period": "2026-03-01",
                "posting_date": "2026-03-31",
                "accruals": [
                    {"employee": self.employee, "earning_kind": self.salary, "amount": accrued, **self.analytics, **row}
                ],
            }
        )
        recalc_deductions(doc)
        doc.insert(ignore_permissions=True)
        self.assertTrue(doc.deductions and doc.contributions, "the calculation gives PIT and SSC")
        return doc

    # ------------------------------------------------------------ declaration
    def test_registers_declared_for_accrual(self):
        from frappe.beeone.registers import meta

        # + Ledger Entry: ЗП-1 … ЗП-5 («Бухгалтерський», docs/зарплата/нарахування-зарплати.md); + Management Entry: УП-НЗ-1…3 (T-2840)
        self.assertEqual(sorted(meta.movement_registers(ACCRUAL)), sorted(REGISTERS + ["Ledger Entry", "Management Entry"]))

    def test_declaration_connected_in_registration(self):
        from beeone_app.core import registration

        self.assertIn(
            "beeone_app.payroll.doctype.payroll_accrual.payroll_accrual.ensure_movement_registers", registration.DOCUMENTS
        )

    def test_declaration_idempotent(self):
        from frappe.beeone.registers import meta

        from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual import ensure_movement_registers

        before = meta.movement_registers(ACCRUAL)
        ensure_movement_registers()
        self.assertEqual(meta.movement_registers(ACCRUAL), before)

    # ---------------------------------------------------------------- accrual
    def test_payroll_register_rows_by_tables(self):
        doc = self._accrual()
        doc.submit()
        rows = _rows("Payroll Register", doc)
        expected = [("accrued", r.amount) for r in doc.accruals]
        expected += [("withheld", r.amount) for r in doc.deductions]
        expected += [("employer_contribution", r.amount) for r in doc.contributions]
        self.assertEqual(sorted((r.record_kind, r.amount) for r in rows), sorted(expected))
        self.assertEqual({r.record_kind for r in rows}, {"accrued", "withheld", "employer_contribution"})
        for row in rows:
            self.assertEqual(row.employee, self.employee)
            self.assertEqual(str(row.pay_period), "2026-03-01")
            self.assertEqual(row.direction, "receipt")

    def test_settlements_debt_is_net_pay_without_employer_ssc(self):
        doc = self._accrual()
        doc.submit()
        rows = _rows("Payroll Settlements", doc)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].employee, rows[0].direction), (self.employee, "receipt"))
        withheld = sum(r.amount for r in doc.deductions)
        self.assertEqual(rows[0].amount, 20000 - withheld)
        self.assertEqual(rows[0].amount, doc.total_net)
        self.assertLess(rows[0].amount, 20000)

    def test_income_expense_is_expense_of_accruals_and_contributions(self):
        doc = self._accrual()
        doc.submit()
        rows = _rows("Income Expense", doc)
        expected = [r.amount for r in doc.accruals] + [r.amount for r in doc.contributions]
        self.assertEqual(sorted(float(r.expense) for r in rows), sorted(float(x) for x in expected))
        self.assertEqual({float(r.income) for r in rows}, {0.0})
        self.assertEqual({r.direction for r in rows}, {"expense"})
        self.assertEqual({r.department for r in rows}, {self.analytics["department"]})
        self.assertEqual(_rows("Work In Progress", doc), [])

    def test_cancel_removes_movements(self):
        doc = self._accrual()
        doc.submit()
        doc.cancel()
        for register in REGISTERS:
            self.assertEqual(_rows(register, doc), [], register)

    # ---------------------------------------------------------------- timesheet
    def test_timesheet_writes_no_movements(self):
        from beeone_app.payroll.doctype.timesheet.timesheet import Timesheet

        self.assertEqual(Timesheet.make_movements(Timesheet.__new__(Timesheet)), {})

    def test_timesheet_not_declared_as_writer(self):
        from frappe.beeone.registers import meta

        self.assertEqual(meta.movement_registers("Timesheet"), [])
