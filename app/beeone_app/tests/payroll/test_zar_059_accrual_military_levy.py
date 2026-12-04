# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for ZAR-059: Payroll Accrual — A6 «Військовий збір» (base, 5 % rate, no PSP, cumulative total).

Source of truth: docs/зарплата/нарахування-зарплати.md (Алгоритми › А6: the same as А5 but without PSP; base is
the sum of the taxable accruals; the rate is of the kind «Військовий збір») and the spec ZAR-059. No differences
from the docs, except the points below (the docs win).

Contract fixed by the tests (the docs and the spec are silent on the exact interface):
- ``beeone_app.payroll.calc.military_levy.calc_military_levy(doc, employee)`` takes the (unsaved) Payroll Accrual and the
  Employee name and returns ``{"base_amount", "rate_percent", "amount"}`` (Decimal); without taxable accrual rows of
  the employee in the document it returns ``None`` (no row is created);
- ``levy_month = round(max(0, taxable posted + base_doc) × rate / 100, 2)``; ``amount = levy_month`` minus the
  «military_levy» already withheld in the month (``posted_month_totals``, ZAR-057);
- the kind is the predefined «military_levy» (rate 5 % from 2026-01-01); the tests add rates to it inside the
  rolled-back transaction.

Deferred without stubs: the PIT figure of the PSP case (ZAR-058), the button «Розрахувати утримання» (ZAR-065/067),
writing the register by the posting (ZAR-069).
"""

from decimal import Decimal

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tests import forms as form_helpers
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Payroll Accrual"
D = Decimal


def _analytics():
    from beeone_app.tests.factories.company import make_business_unit
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

    return {
        "department": make_business_unit(unit_type="department").name,
        "business_line": make_business_line().name,
        "income_expense_item": make_income_expense_item().name,
    }


def _kind(**values):
    from beeone_app.tests.factories.payroll import make_earning_deduction_kind

    values.setdefault("calc_method", "manual")
    return make_earning_deduction_kind(**values).name


def _post(organization, employee, kind, record_kind, amount, period="2026-03-01", date="2026-03-31"):
    """Post one movement of «Payroll Register»; a negative amount is a storno (expense); returns the registrar."""
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.utils import get_datetime, getdate

    from beeone_app.tests.factories.inventory import put_record

    day = getdate(date)
    return put_record(
        "Payroll Register",
        "receipt" if amount >= 0 else "expense",
        moment=Moment(day, timedelta(0), get_datetime(day), ""),
        organization=organization,
        employee=employee,
        earning_kind=kind,
        pay_period=period,
        record_kind=record_kind,
        amount=abs(amount),
        base_amount=0,
        qty=0,
    )


class TestZar059AccrualMilitaryLevy(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.addCleanup(setattr, frappe.local, "lang", previous_lang)
        self.addCleanup(clear_settings_cache)
        from beeone_app.company.settings import get_setting
        from beeone_app.tests.factories.company import make_currency, make_beeone_settings, make_organization

        values = {"accounting_start_date": "2026-01-01"}
        if not get_setting("accounting_currency"):
            values["accounting_currency"] = make_currency("UAH").name
        make_beeone_settings(**values)
        clear_settings_cache()
        self.organization = make_organization().name
        self.employee = self._worker()
        self.taxable = _kind()
        self.exempt = _kind(is_taxable=0)

    def _worker(self, employment_type="main", social_benefit=0):
        from beeone_app.tests.factories.payroll import make_employee, make_employee_history, make_individual

        individual = make_individual(social_benefit=social_benefit).name
        employee = make_employee(
            organization=self.organization,
            individual=individual,
            employment_type=employment_type,
            hire_date="2026-01-01",
        ).name
        make_employee_history(employee=employee, period="2026-01-01", is_working=1)
        return employee

    def _doc(self, rows, period="2026-03-01", employee=None):
        """Unsaved document; rows are (kind, amount) of `employee`."""
        employee = employee or self.employee
        doc = form_helpers.new(
            DOCTYPE,
            organization=self.organization,
            pay_period=period,
            posting_date=frappe.utils.get_last_day(period).isoformat(),
        )
        for kind, amount in rows:
            doc.append("accruals", {"employee": employee, "earning_kind": kind, "amount": amount, **_analytics()})
        return doc

    def _calc(self, doc, employee=None):
        from beeone_app.payroll.calc.military_levy import calc_military_levy

        return calc_military_levy(doc, employee or self.employee)

    def _post_levy(self, taxable, withheld, employee=None, **values):
        employee = employee or self.employee
        _post(self.organization, employee, self.taxable, "accrued", taxable, **values)
        _post(self.organization, employee, "military_levy", "withheld", withheld, **values)

    def assertResult(self, result, base, rate, amount):
        self.assertIsNotNone(result, "a military_levy row is expected")
        self.assertEqual(D(str(result["base_amount"])), D(str(base)))
        self.assertEqual(D(str(result["rate_percent"])), D(str(rate)))
        self.assertEqual(D(str(result["amount"])), D(str(amount)))

    def test_levy_5_percent(self):
        self.assertResult(self._calc(self._doc([(self.taxable, 20000)])), "20000", "5", "1000.00")

    def test_levy_psp_ignored(self):
        employee = self._worker(social_benefit=1)
        result = self._calc(self._doc([(self.taxable, 4000)], employee=employee), employee)
        self.assertResult(result, "4000", "5", "200.00")

    def test_levy_cumulative(self):
        first = self._calc(self._doc([(self.taxable, 8000)]))
        self.assertResult(first, "8000", "5", "400.00")
        self._post_levy(8000, 400)
        self.assertResult(self._calc(self._doc([(self.taxable, 12000)])), "12000", "5", "600.00")

    def test_levy_third_document(self):
        self._post_levy(8000, 400)
        self._post_levy(12000, 600)
        result = self._calc(self._doc([(self.taxable, 5000)]))
        self.assertResult(result, "5000", "5", "250.00")

    def test_levy_only_taxable_rows(self):
        result = self._calc(self._doc([(self.taxable, 20000), (self.exempt, 3000)]))
        self.assertResult(result, "20000", "5", "1000.00")

    def test_levy_storno(self):
        self._post_levy(10000, 500)
        self.assertResult(self._calc(self._doc([(self.taxable, -2000)])), "-2000", "5", "-100.00")

    def test_levy_storno_in_register_counts_with_sign(self):
        self._post_levy(10000, 500)
        _post(self.organization, self.employee, self.taxable, "accrued", -2000)
        _post(self.organization, self.employee, "military_levy", "withheld", -100)
        # base_month = 10000 - 2000 + 500 = 8500 → 425; already withheld 500 - 100 = 400
        self.assertResult(self._calc(self._doc([(self.taxable, 500)])), "500", "5", "25.00")

    def test_levy_rounding(self):
        # 3333.33 × 5 % = 166.6665
        self.assertResult(self._calc(self._doc([(self.taxable, "3333.33")])), "3333.33", "5", "166.67")

    def test_levy_month_base_never_negative(self):
        self.assertEqual(D(str(self._calc(self._doc([(self.taxable, -1000)]))["amount"])), D("0.00"))

    def test_levy_other_month_not_cumulated(self):
        self._post_levy(8000, 400, period="2026-03-01", date="2026-03-31")
        result = self._calc(self._doc([(self.taxable, 12000)], period="2026-04-01"))
        self.assertResult(result, "12000", "5", "600.00")

    def test_levy_other_employee_not_cumulated(self):
        other = self._worker()
        self._post_levy(8000, 400, employee=other)
        self.assertResult(self._calc(self._doc([(self.taxable, 12000)])), "12000", "5", "600.00")

    def test_levy_other_employee_rows_not_in_base(self):
        other = self._worker()
        doc = self._doc([(self.taxable, 12000)])
        doc.append("accruals", {"employee": other, "earning_kind": self.taxable, "amount": 5000, **_analytics()})
        self.assertResult(self._calc(doc), "12000", "5", "600.00")
        self.assertResult(self._calc(doc, other), "5000", "5", "250.00")

    def test_levy_part_time_and_civil_contract_also_taxed(self):
        for employment_type in ("part_time", "civil_contract"):
            employee = self._worker(employment_type=employment_type)
            result = self._calc(self._doc([(self.taxable, 10000)], employee=employee), employee)
            self.assertResult(result, "10000", "5", "500.00")

    def test_levy_rate_from_rates(self):
        frappe.get_doc(
            {
                "doctype": "Earning Deduction Rate",
                "parent": "military_levy",
                "parenttype": "Earning Deduction Kind",
                "parentfield": "rates",
                "valid_from": "2026-03-20",
                "rate_percent": 6,
            }
        ).insert(ignore_permissions=True)
        self.assertResult(self._calc(self._doc([(self.taxable, 10000)])), "10000", "6", "600.00")
        # February is still on the old rate
        self.assertResult(
            self._calc(self._doc([(self.taxable, 10000)], period="2026-02-01")), "10000", "5", "500.00"
        )

    def test_levy_no_row_without_taxable(self):
        self.assertIsNone(self._calc(self._doc([(self.exempt, 3000)])))

    def test_levy_no_row_without_taxable_even_with_posted_taxable(self):
        self._post_levy(8000, 400)
        self.assertIsNone(self._calc(self._doc([(self.exempt, 3000)])))
