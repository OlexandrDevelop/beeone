"""T-2560: the annual vacation days (earned, used, compensated, balance) and the compensation at a dismissal.

Source of truth: docs/зарплата/залишки-відпусток.md (А1–А6), кадрове-переміщення.md («Компенсація при звільненні»),
графік-відпусток.md.
"""

from datetime import date
from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.payroll import absences, vacation_balance as vb
from beeone_app.tests.base import BeeOneTestCase

M = "beeone_app.payroll.vacation_balance"


def _all_days(employee, start, end):
    return set(absences.days_between(start, end))


class TestVacationBalance(BeeOneTestCase):
    def _balance(self, on_date, start=date(2026, 1, 1), opening=Decimal(0), per_year=24, annual=(), not_counted=(), compensated=()):
        def vacations(employee, kinds, first, last):
            # T-2829: the unpaid vacations by agreement are asked separately (15 days a working year count)
            source = annual if kinds == [vb.ANNUAL] else not_counted if tuple(kinds) == vb.NOT_COUNTED else ()
            return [frappe._dict(date_from=a, date_to=b) for a, b in source]

        with mock.patch(f"{M}.days_per_year", return_value=per_year), \
                mock.patch(f"{M}._start", return_value=(start, opening)), \
                mock.patch("beeone_app.payroll.absences.employment_days", side_effect=_all_days), \
                mock.patch(f"{M}._vacations", side_effect=vacations), \
                mock.patch(f"{M}.frappe.get_all", side_effect=lambda doctype, **kw: list(compensated) if doctype != "Hire Transfer Dismissal" else (["X"] if compensated else [])):
            return vb.balance("EMP", on_date)

    def test_days_are_earned_in_proportion_to_the_working_year(self):
        result = self._balance(date(2026, 12, 31))
        self.assertEqual((result["earned"], result["balance"]), (24.0, 24.0))
        half = self._balance(date(2026, 7, 2))  # 183 days
        self.assertEqual(half["earned"], 12.03)

    def test_used_and_compensated_days_lower_the_balance(self):
        result = self._balance(date(2026, 12, 31), annual=[(date(2026, 6, 1), date(2026, 6, 14))], compensated=[3.5])
        self.assertEqual((result["used"], result["compensated"], result["balance"]), (14.0, 3.5, 6.5))

    def test_childcare_days_are_not_days_of_the_working_year(self):
        result = self._balance(date(2026, 12, 31), not_counted=[(date(2026, 3, 1), date(2026, 3, 31))])
        self.assertEqual(result["earned"], round(24 * 334 / 365, 2))

    def test_the_opening_balance_and_the_days_of_the_employee(self):
        result = self._balance(date(2026, 12, 31), opening=Decimal("10.5"), per_year=31)
        self.assertEqual(result["earned"], 41.5)

    def test_days_per_year_fall_back_to_the_position_and_to_24(self):
        with mock.patch(f"{M}.frappe.db.get_value", side_effect=[(None, "POS"), 28]):
            self.assertEqual(vb.days_per_year("EMP"), 28)
        with mock.patch(f"{M}.frappe.db.get_value", side_effect=[(None, None)]):
            self.assertEqual(vb.days_per_year("EMP"), 24)

    def test_compensation_is_the_average_by_the_days(self):
        rows = [{"counted": Decimal(12000), "days": 30}] * 12
        with mock.patch(f"{M}.absences.earnings_rows", return_value=rows):
            self.assertEqual(vb.compensation("ORG", "EMP", date(2026, 12, 10), Decimal("10.5")), (400.0, 4200.0))

    def test_the_schedule_checks_the_year_and_the_overlaps(self):
        doc = frappe.get_doc({"doctype": "Vacation Schedule", "organization": "ORG", "year": 2027, "rows": [
            {"employee": "EMP", "date_from": "2027-06-01", "date_to": "2027-06-14"},
            {"employee": "EMP", "date_from": "2027-06-10", "date_to": "2027-06-20"},
        ]})
        with mock.patch("beeone_app.payroll.doctype.vacation_schedule.vacation_schedule.frappe.db.get_value", return_value="EMP"):
            with self.assertRaises(frappe.ValidationError):
                doc.validate()
        doc.rows[1].date_from, doc.rows[1].date_to = "2028-01-01", "2028-01-05"
        with self.assertRaises(frappe.ValidationError):
            doc.validate()
        doc.rows.pop()
        doc.validate()
        self.assertEqual(doc.rows[0].days, 14)
