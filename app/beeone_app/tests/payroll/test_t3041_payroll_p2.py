# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3041: the base of the writ deductions without the severance pay (AC2); the one-off holiday bonus is not in the average
of a vacation and the PSP limit counts the vacation pay by the months of its days (AC3).

Source of truth: docs/зарплата/виконавчі-документи.md, відпустка.md, нарахування-зарплати.md.
"""

from decimal import Decimal

import frappe

from beeone_app.payroll import absences, writs
from beeone_app.payroll.accrual_calc import recalc_deductions
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.payroll import add_accrual_row
from beeone_app.tests.payroll import test_t2584_writs as t2584
from beeone_app.tests.payroll import test_t2830_pit_ssc as t2830
from beeone_app.tests.payroll.test_t2829_absences import EMP, ORG, _accrual, _vacation

D = Decimal


class TestSeveranceNotInWritBase(t2584.TestWrits):
    # the fixtures of T-2584 are reused; its own tests are not run again here
    locals().update({name: None for name in dir(t2584.TestWrits) if name.startswith("test_")})

    def _held(self, period="2026-03-01", severance=0):
        rows = [dict(employee=self.employee, earning_kind=self.kind, amount=10000, **self.analytics)]
        if severance:
            rows.append(dict(employee=self.employee, earning_kind="severance_pay", amount=severance, **self.analytics))
        doc = frappe.get_doc(dict(doctype="Payroll Accrual", organization=self.org, reflect_in_ledger=1, pay_period=period,
                                  posting_date=str(frappe.utils.get_last_day(period)), accruals=rows))
        recalc_deductions(doc)
        row = next(r for r in doc.deductions if r.earning_kind == writs.KIND)
        return row.amount, row.base_amount

    def test_alimony_25_percent_ignores_the_severance_pay(self):
        self.writ(writ_kind="alimony_percent", rate_percent=25, total_debt=0)
        without = self._held()
        # salary 10 000 − ПДФО 1 800 − ВЗ 500 = 7 700; 25 % = 1 925
        self.assertEqual(without, (D("1925.00"), D("7700.00")))
        # + severance 30 000 (ПДФО 5 400, ВЗ 1 500): the base is the same, the net severance 23 100 is no base
        self.assertEqual(self._held(severance=30000), without)


class TestAverageWithoutHolidayBonus(BeeOneTestCase):
    def test_one_off_bonus_is_not_in_the_average(self):
        from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds

        ensure_predefined_kinds()
        _accrual("2026-03-01", [("salary", 10000), ("holiday_bonus", 5000)])
        # ПКМУ № 100, п. 3: the pay of the month is 10 000, the bonus of 5 000 does not raise it
        self.assertEqual(absences._month_earnings(ORG, EMP, "2026-03-01", sick=False), (D(10000), True))
        self.assertIn("holiday_bonus", absences.AVERAGE_EXCLUDED)

    def test_the_patch_sets_the_flag(self):
        from beeone_app.patches import t3041_holiday_bonus_average as patch
        from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds

        ensure_predefined_kinds()
        frappe.db.set_value("Earning Deduction Kind", "holiday_bonus", "average_excluded", 0)
        patch.execute()
        self.assertEqual(frappe.db.get_value("Earning Deduction Kind", "holiday_bonus", "average_excluded"), 1)


class TestPspWithVacationOfNextMonth(t2830.PayrollCase):
    """ПКУ пп. 169.4.1 абз. 3: «перехідні» відпускні — до місяця, за який нараховано. 2026: PSP 1 664, limit 4 660."""

    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.payroll import make_individual

        person = make_individual(psp_applications=[{"category": "base", "children": 0, "valid_from": "2026-01-01", "valid_to": None}]).name
        self.employee_name = self.employee(individual=person)

    def _pit(self, period, rows):
        doc = self.doc(period)
        for kind, amount in rows:
            add_accrual_row(doc, self.employee_name, kind, amount, department=self.department)
        return t2830.calc_pit(doc, self.employee_name)["amount"]

    def test_vacation_pay_for_december_days_keeps_the_psp_in_november(self):
        vacation = _vacation("2026-12-01", "2026-12-10", "2026-11-01", [("2026-12-01", 10, 2500)])
        vacation.db_set("employee", self.employee_name, update_modified=False)
        vacation.db_set("organization", self.org, update_modified=False)
        # November: salary 3 000 + vacation pay 2 500 for December: the limit base 5 500 − 2 500 = 3 000 ≤ 4 660 → PSP 1 664;
        # PIT = (5 500 − 1 664) × 18 % = 690.48 (without the rule the base 5 500 > 4 660 would lose the PSP: 990.00)
        self.assertEqual(self._pit("2026-11-01", [("salary", 3000), ("vacation_pay", 2500)]), D("690.48"))

    def test_without_vacation_over_the_limit_psp_is_lost(self):
        self.assertEqual(self._pit("2026-11-01", [("salary", 5500)]), D("990.00"))
