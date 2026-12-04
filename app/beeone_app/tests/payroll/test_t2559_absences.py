"""T-2559: Vacation and Sick Leave — the average pay, the amounts by months, the employer's days and the Pension Fund part.

Source of truth: docs/зарплата/відпустка.md and docs/зарплата/лікарняний.md (Алгоритми А1–А7).
"""

from datetime import date
from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.payroll import absences
from beeone_app.tests.base import HiveFirmTestCase

A = "beeone_app.payroll.absences"


def _whole_months(employee, start, end):
    """Every day of the dates is a working day."""
    return set(absences.days_between(start, end))


class TestAbsences(HiveFirmTestCase):
    def _doc(self, doctype, **values):
        doc = frappe.get_doc({"doctype": doctype, "organization": "ORG", "employee": "EMP", **values})
        doc.name = None
        return doc

    def _calc(self, doc, earnings=Decimal(10000), found=True, cap=Decimal(0), unpaid=()):
        with mock.patch(f"{A}.employment_days", side_effect=_whole_months), \
                mock.patch(f"{A}._month_earnings", return_value=(earnings, found)), \
                mock.patch(f"{A}._max_base", return_value=cap), \
                mock.patch(f"{A}.unpaid_days", return_value=set(unpaid)), \
                mock.patch(f"{A}._posted", return_value=[]):
            if doc.doctype == "Vacation":
                absences.calculate_vacation(doc)
            else:
                absences.calculate_sick(doc)
        return doc

    def test_vacation_pay_by_the_average_and_split_by_months(self):
        # 12 months before December 2026 (Dec 2025 … Nov 2026) = 365 days, 10 000 a month
        doc = self._calc(self._doc("Vacation", vacation_kind="annual_main", date_from="2026-12-28", date_to="2027-01-10"))
        self.assertEqual((doc.days, doc.total_days, doc.total_earnings), (14, 365, 120000))
        self.assertEqual(doc.average_daily, 328.77)  # 120 000 / 365
        self.assertEqual(doc.amount, 4602.78)  # 328.77 × 14
        rows = [(str(r.month), r.earning_kind, r.days, r.amount) for r in doc.distribution]
        self.assertEqual(rows, [("2026-12-01", "vacation_pay", 4, 1315.08), ("2027-01-01", "vacation_pay", 10, 3287.7)])
        self.assertEqual(round(sum(r.amount for r in doc.distribution), 2), doc.amount)

    def test_unpaid_vacation_has_no_amount(self):
        doc = self._calc(self._doc("Vacation", vacation_kind="unpaid", date_from="2026-12-01", date_to="2026-12-05"))
        self.assertEqual((doc.days, doc.amount, len(doc.distribution), len(doc.earnings)), (5, 0, 0, 0))

    def test_month_without_data_is_marked_and_does_not_lower_the_average(self):
        doc = self._calc(self._doc("Vacation", vacation_kind="annual_main", date_from="2026-12-01", date_to="2026-12-10"),
                         earnings=Decimal(0), found=False)
        self.assertTrue(all(r.note == absences.NO_DATA and r.days == 0 for r in doc.earnings))
        self.assertEqual(len(absences.missing_months(doc)), 12)
        self.assertEqual(doc.average_daily, 0)

    def test_manual_month_is_kept(self):
        doc = self._doc("Vacation", vacation_kind="annual_main", date_from="2026-12-01", date_to="2026-12-10")
        doc.append("earnings", {"month": "2026-11-01", "earnings": 30000, "days": 30, "is_manual": 1})
        self._calc(doc)
        november = next(r for r in doc.earnings if str(r.month) == "2026-11-01")
        self.assertEqual((november.earnings, november.days, november.is_manual), (30000, 30, 1))

    def test_unpaid_days_are_not_days_of_the_period(self):
        doc = self._calc(self._doc("Vacation", vacation_kind="annual_main", date_from="2026-12-01", date_to="2026-12-10"),
                         unpaid=[date(2026, 6, 1), date(2026, 6, 2)])
        # two days of June without pay
        self.assertEqual(doc.total_days, 365 - 2)

    def test_sick_percent_by_insured_years(self):
        cases = [("illness", 2, 50), ("illness", 3, 60), ("injury", 5, 70), ("illness", 8, 100), ("work_injury", 1, 100),
                 ("maternity", 0, 100)]
        for kind, years, percent in cases:
            self.assertEqual(absences.sick_percent(kind, years), percent, (kind, years))

    def test_sick_leave_employer_five_days_and_the_fund(self):
        doc = self._calc(self._doc("Sick Leave", sick_kind="illness", insurance_years=6, date_from="2026-12-01", date_to="2026-12-10"))
        self.assertEqual((doc.days, doc.employer_days, doc.fund_days, doc.percent), (10, 5, 5, 70))
        daily = Decimal("328.77") * 70 / 100
        self.assertEqual(doc.employer_amount, float((daily * 5).quantize(Decimal("0.01"))))
        self.assertEqual(doc.amount, round(doc.employer_amount + doc.fund_amount, 2))
        self.assertEqual({r.earning_kind for r in doc.distribution}, {"sick_pay", "sick_pay_fund"})

    def test_sick_leave_counts_the_pay_within_the_maximum_base(self):
        doc = self._calc(self._doc("Sick Leave", sick_kind="illness", insurance_years=10, date_from="2026-12-01", date_to="2026-12-03"),
                         earnings=Decimal(200000), cap=Decimal(129705))
        self.assertTrue(all(r.counted == 129705 for r in doc.earnings))
        self.assertEqual(doc.total_earnings, 129705 * 12)

    def test_maternity_is_paid_by_the_fund_only(self):
        doc = self._calc(self._doc("Sick Leave", sick_kind="maternity", date_from="2026-12-01", date_to="2026-12-31"))
        self.assertEqual((doc.employer_days, doc.fund_days, doc.employer_amount), (0, 31, 0))
        self.assertEqual({r.earning_kind for r in doc.distribution}, {"maternity_pay"})

    def test_sick_leave_over_two_months_splits_both_parts(self):
        doc = self._calc(self._doc("Sick Leave", sick_kind="illness", insurance_years=10, date_from="2026-11-28", date_to="2026-12-04"))
        rows = [(str(r.month), r.earning_kind, r.days) for r in doc.distribution]
        self.assertEqual(rows, [("2026-11-01", "sick_pay", 3), ("2026-12-01", "sick_pay", 2), ("2026-12-01", "sick_pay_fund", 2)])

    def test_business_trip_pays_its_working_days_by_the_average_of_two_months(self):
        # T-2561 (відрядження.md, А1–А5): weekdays are the working days of the schedule
        def weekdays(employee, days):
            return [d for d in days if d.isoweekday() < 6]

        doc = self._doc("Business Trip", destination="Львів", purpose="Переговори", date_from="2026-11-30", date_to="2026-12-04")
        with mock.patch(f"{A}.schedule_days", side_effect=weekdays), \
                mock.patch(f"{A}.absence_marks", return_value={}):
            self._calc_trip(doc)
        self.assertEqual([str(r.month) for r in doc.earnings], ["2026-09-01", "2026-10-01"])
        self.assertEqual((doc.days, doc.working_days, doc.total_days), (5, 5, 44))  # 22 + 22 weekdays
        self.assertEqual(doc.average_daily, 454.55)  # 20 000 / 44
        rows = [(str(r.month), r.earning_kind, r.days, r.amount) for r in doc.distribution]
        self.assertEqual(rows, [("2026-11-01", "business_trip_pay", 1, 454.55), ("2026-12-01", "business_trip_pay", 4, 1818.2)])

    def _calc_trip(self, doc):
        with mock.patch(f"{A}.employment_days", side_effect=_whole_months), \
                mock.patch(f"{A}._month_earnings", return_value=(Decimal(10000), True)), \
                mock.patch(f"{A}._posted", return_value=[]):
            absences.calculate_trip(doc)
