"""T-3031: the unused vacation days of the Vacation Reserve Inventory come from payroll/vacation_balance.

Source of truth: docs/зарплата/інвентаризація-резерву-відпусток.md, залишки-відпусток.md (ЗУ «Про відпустки» ст. 6, 9;
НП(С)БО 11 п. 13).
"""

from datetime import date
from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.payroll import absences, vacation_balance as vb
from beeone_app.payroll.doctype.vacation_reserve_inventory.vacation_reserve_inventory import row_amount, unused_days
from beeone_app.tests.base import BeeOneTestCase

M = "beeone_app.payroll.vacation_balance"


class TestReserveInventoryDays(BeeOneTestCase):
    def _unused(self, vacations, opening_date, opening, per_year=24, compensated=(), on_date=date(2026, 12, 31)):
        """vacations: (kind, from, to) of the posted Vacation documents; the rest of vacation_balance is real."""

        def get_vacations(employee, kinds, first, last):
            return [
                frappe._dict(date_from=a, date_to=b)
                for kind, a, b in vacations
                if kind in kinds and a <= last and b >= first
            ]

        with mock.patch(f"{M}.days_per_year", return_value=per_year), \
                mock.patch(f"{M}._start", return_value=(opening_date, Decimal(str(opening)))), \
                mock.patch(f"{M}._hire_date", return_value=date(2015, 3, 1)), \
                mock.patch("beeone_app.payroll.absences.employment_days", side_effect=lambda e, s, f: set(absences.days_between(s, f))), \
                mock.patch(f"{M}._vacations", side_effect=get_vacations), \
                mock.patch(f"{M}.frappe.get_all", side_effect=lambda doctype, **kw: list(compensated) if doctype != "Hire Transfer Dismissal" else (["X"] if compensated else [])):
            return unused_days("EMP", "ORG", on_date)

    def test_opening_balance_from_1c_gives_the_expected_reserve(self):
        # employee hired in 2015, moved from 1С on 2026-01-01 with 10.5 days: 10.5 + 24 (365 days of 2026) = 34.5,
        # annual main vacation 14 days used -> 20.5 unused (not ~280 days counted from the hire date)
        days = self._unused([("annual_main", date(2026, 6, 1), date(2026, 6, 14))], date(2026, 1, 1), "10.5")
        self.assertEqual(days, Decimal("20.5"))
        # 20.5 × 328.77 × 1.22 = 8 222.54
        self.assertEqual(row_amount(days, "328.77", 22), Decimal("8222.54"))

    def test_additional_and_study_vacations_do_not_lower_the_annual_balance(self):
        days = self._unused(
            [
                ("annual_main", date(2026, 6, 1), date(2026, 6, 14)),
                ("annual_additional", date(2026, 7, 1), date(2026, 7, 7)),
                ("study", date(2026, 9, 1), date(2026, 9, 10)),
            ],
            date(2026, 1, 1),
            "10.5",
        )
        self.assertEqual(days, Decimal("20.5"))

    def test_own_duration_childcare_and_compensated_days(self):
        # 28 days a year, childcare 31 days of March do not count: 28 × 334 / 365 = 25.62; compensated 3.5 -> 22.12
        days = self._unused(
            [("childcare", date(2026, 3, 1), date(2026, 3, 31))], date(2026, 1, 1), 0, per_year=28, compensated=[3.5]
        )
        self.assertEqual(days, Decimal("22.12"))

    def test_negative_balance_gives_no_reserve(self):
        days = self._unused([("annual_main", date(2026, 1, 5), date(2026, 3, 5))], date(2026, 1, 1), 0)
        self.assertEqual(days, Decimal(0))
