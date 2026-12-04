# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for ZAR-060: Payroll Accrual — A7 «ЄСВ» (22 %, minimum and maximum base, cumulative total).

Source of truth: docs/зарплата/нарахування-зарплати.md (Алгоритми › А7; Відкриті питання › пільговий тариф ЄСВ;
Поведінка полів › ТЧ «Внески») and docs/зарплата/співробітники.md (ЦПХ: мінімальна база не застосовується).
The spec has no differences from the docs.

Contract fixed by the tests (the docs and the spec are silent on the exact interface):
- ``beeone_app.payroll.calc.ssc.calc_ssc(doc, employee, kind="ssc")`` takes the (unsaved) Payroll Accrual and the
  Employee name and returns ``{"base_amount", "rate_percent", "amount", "effective_base_month"}`` (Decimal-comparable);
  ``kind`` is the contribution kind whose ``rates`` are used (default the predefined «ssc», ZAR-033); the preferential
  tariff is a separate kind with its own rates (docs, «Відкриті питання»);
- ``posted_month_totals(...)`` (ZAR-057) also returns ``ssc_base_effective`` — the sum of ``base_amount`` of the
  ``employer_contribution`` register rows of the kind «ssc» for the month. This adds a key to the dict, so the two
  exact-dict assertions of test_zar_057_accrual_pit.py are relaxed to the five original keys;
- the minimum base applies only when the history of the employee says: working on the first and on the last day of
  the month, the same employment type ``main`` on every record of the month, and the employee is not ``civil_contract``.

Deferred without stubs: the timesheet checks (``sick`` / ``absent`` days switch the minimum base off) — the payroll
timesheet (ZAR-037…042) does not exist yet; the button «Розрахувати утримання» that writes the contribution rows
(ZAR-061/067); distribution by analytics (ZAR-061, A8); writing the register by the posting (ZAR-069).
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


def _post(organization, employee, kind, record_kind, amount, base_amount=0, period="2026-03-01", date="2026-03-31"):
    """Post one movement of «Payroll Register»; a negative amount is a storno (expense)."""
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
        base_amount=base_amount,
        qty=0,
    )


class TestZar060AccrualSsc(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.payroll.setup.earning_kinds import add_missing_rates, ensure_predefined_kinds

        ensure_predefined_kinds()
        add_missing_rates()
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
        self.salary = _kind()
        self.no_base = _kind(in_ssc_base=0)

    def _worker(self, employment_type="main", hire_date="2026-02-01", history=None):
        """Employee working from `hire_date`; `history` is extra (period, is_working, employment_type) records."""
        from beeone_app.tests.factories.payroll import make_employee, make_employee_history

        employee = make_employee(
            organization=self.organization, hire_date=hire_date, employment_type=employment_type
        ).name
        make_employee_history(
            employee=employee, period=hire_date, is_working=1, employment_type=employment_type
        )
        for period, is_working, kind in history or ():
            make_employee_history(employee=employee, period=period, is_working=is_working, employment_type=kind)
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

    def _calc(self, doc, employee=None, **values):
        from beeone_app.payroll.calc.ssc import calc_ssc

        return calc_ssc(doc, employee or self.employee, **values)

    def _post_ssc(self, base, effective, amount, employee=None):
        """A posted document: accrual `base` in the ssc base and the contribution row."""
        employee = employee or self.employee
        _post(self.organization, employee, self.salary, "accrued", base)
        _post(self.organization, employee, "ssc", "employer_contribution", amount, base_amount=effective)

    def assertResult(self, result, base, rate, amount, effective_month):
        self.assertIsNotNone(result, "a contribution row is expected")
        self.assertEqual(D(str(result["base_amount"])), D(str(base)))
        self.assertEqual(D(str(result["rate_percent"])), D(str(rate)))
        self.assertEqual(D(str(result["amount"])), D(str(amount)))
        self.assertEqual(D(str(result["effective_base_month"])), D(str(effective_month)))

    # ---------------------------------------------------------------- rate, min, max
    def test_ssc_22_percent(self):
        result = self._calc(self._doc([(self.salary, 20000)]))
        self.assertResult(result, "20000", "22", "4400.00", "20000")

    def test_ssc_min_base_applied_for_full_month_main(self):
        result = self._calc(self._doc([(self.salary, 5000)]))
        self.assertResult(result, "8647", "22", "1902.34", "8647")

    def test_ssc_min_not_applied_part_time(self):
        employee = self._worker(employment_type="part_time")
        result = self._calc(self._doc([(self.salary, 5000)], employee=employee), employee)
        self.assertResult(result, "5000", "22", "1100.00", "5000")

    def test_ssc_min_not_applied_civil_contract(self):
        employee = self._worker(employment_type="civil_contract")
        result = self._calc(self._doc([(self.salary, 5000)], employee=employee), employee)
        self.assertResult(result, "5000", "22", "1100.00", "5000")

    def test_ssc_min_not_applied_hired_mid_month(self):
        employee = self._worker(hire_date="2026-03-10")
        result = self._calc(self._doc([(self.salary, 5000)], employee=employee), employee)
        self.assertResult(result, "5000", "22", "1100.00", "5000")

    def test_ssc_min_applied_hired_on_first_day(self):
        employee = self._worker(hire_date="2026-03-01")
        result = self._calc(self._doc([(self.salary, 5000)], employee=employee), employee)
        self.assertResult(result, "8647", "22", "1902.34", "8647")

    def test_ssc_min_not_applied_dismissed_mid_month(self):
        employee = self._worker(history=[("2026-03-20", 0, "main")])
        result = self._calc(self._doc([(self.salary, 5000)], employee=employee), employee)
        self.assertResult(result, "5000", "22", "1100.00", "5000")

    def test_ssc_min_not_applied_moved_to_part_time_mid_month(self):
        employee = self._worker(history=[("2026-03-15", 1, "part_time")])
        result = self._calc(self._doc([(self.salary, 5000)], employee=employee), employee)
        self.assertResult(result, "5000", "22", "1100.00", "5000")

    def test_ssc_min_applied_when_dismissed_in_next_month(self):
        employee = self._worker(history=[("2026-04-05", 0, "main")])
        result = self._calc(self._doc([(self.salary, 5000)], employee=employee), employee)
        self.assertResult(result, "8647", "22", "1902.34", "8647")

    def test_ssc_max_base_cap(self):
        result = self._calc(self._doc([(self.salary, 200000)]))
        self.assertResult(result, "172940", "22", "38046.80", "172940")

    def test_ssc_max_base_cap_for_part_time(self):
        employee = self._worker(employment_type="part_time")
        result = self._calc(self._doc([(self.salary, 200000)], employee=employee), employee)
        self.assertResult(result, "172940", "22", "38046.80", "172940")

    # ---------------------------------------------------------------- cumulative total
    def test_ssc_cumulative_below_min(self):
        self._post_ssc(5000, 8647, 1902.34)
        result = self._calc(self._doc([(self.salary, 5000)]))
        # base_month = 10000 → ssc_month = 2200.00; the document base = 10000 - 8647
        self.assertResult(result, "1353", "22", "297.66", "10000")

    def test_ssc_cumulative_hits_max(self):
        self._post_ssc(100000, 100000, 22000.00)
        result = self._calc(self._doc([(self.salary, 100000)]))
        self.assertResult(result, "72940", "22", "16046.80", "172940")

    def test_ssc_cumulative_above_max_adds_nothing(self):
        self._post_ssc(172940, 172940, 38046.80)
        result = self._calc(self._doc([(self.salary, 10000)]))
        self.assertResult(result, "0", "22", "0.00", "172940")

    def test_ssc_document_base_never_negative(self):
        employee = self._worker(employment_type="part_time")
        self._post_ssc(10000, 10000, 2200.00, employee=employee)
        result = self._calc(self._doc([(self.salary, -3000)], employee=employee), employee)
        # base_month = 7000 → ssc_month = 1540.00; the base row is 0, the amount is the difference
        self.assertResult(result, "0", "22", "-660.00", "7000")

    def test_ssc_other_month_not_cumulated(self):
        _post(self.organization, self.employee, self.salary, "accrued", 20000, period="2026-02-01", date="2026-02-28")
        _post(
            self.organization, self.employee, "ssc", "employer_contribution", 4400, base_amount=20000,
            period="2026-02-01", date="2026-02-28",
        )
        result = self._calc(self._doc([(self.salary, 5000)]))
        self.assertResult(result, "8647", "22", "1902.34", "8647")

    def test_ssc_other_employee_not_cumulated(self):
        other = self._worker()
        self._post_ssc(20000, 20000, 4400.00, employee=other)
        result = self._calc(self._doc([(self.salary, 5000)]))
        self.assertResult(result, "8647", "22", "1902.34", "8647")

    def test_ssc_posted_accruals_outside_base_not_cumulated(self):
        _post(self.organization, self.employee, self.no_base, "accrued", 30000)
        result = self._calc(self._doc([(self.salary, 20000)]))
        self.assertResult(result, "20000", "22", "4400.00", "20000")

    # ---------------------------------------------------------------- base rows
    def test_ssc_only_in_ssc_base_rows(self):
        result = self._calc(self._doc([(self.salary, 20000), (self.no_base, 3000)]))
        self.assertResult(result, "20000", "22", "4400.00", "20000")

    def test_ssc_includes_sick_pay(self):
        result = self._calc(self._doc([(self.salary, 17000), ("sick_pay", 3000)]))
        self.assertResult(result, "20000", "22", "4400.00", "20000")

    def test_ssc_sums_several_rows(self):
        result = self._calc(self._doc([(self.salary, 10000), (self.salary, 7000), (self.no_base, 1)]))
        self.assertResult(result, "17000", "22", "3740.00", "17000")

    def test_ssc_other_employee_rows_not_in_base(self):
        other = self._worker(employment_type="part_time")
        doc = self._doc([(self.salary, 20000)])
        doc.append("accruals", {"employee": other, "earning_kind": self.salary, "amount": 5000, **_analytics()})
        self.assertResult(self._calc(doc), "20000", "22", "4400.00", "20000")
        self.assertResult(self._calc(doc, other), "5000", "22", "1100.00", "5000")

    def test_ssc_rounding(self):
        employee = self._worker(employment_type="part_time")
        result = self._calc(self._doc([(self.salary, "3333.33")], employee=employee), employee)
        # 3333.33 × 22 % = 733.3326
        self.assertResult(result, "3333.33", "22", "733.33", "3333.33")

    # ---------------------------------------------------------------- rates
    def test_ssc_rate_and_bases_from_rates_on_month_end(self):
        frappe.get_doc(
            {
                "doctype": "Earning Deduction Rate",
                "parent": "ssc",
                "parenttype": "Earning Deduction Kind",
                "parentfield": "rates",
                "valid_from": "2026-03-20",
                "rate_percent": 21,
                "min_base": 9000,
                "max_base": 100000,
            }
        ).insert(ignore_permissions=True)
        self.assertResult(self._calc(self._doc([(self.salary, 5000)])), "9000", "21", "1890.00", "9000")
        self.assertResult(self._calc(self._doc([(self.salary, 150000)])), "100000", "21", "21000.00", "100000")
        # February is still on the old rate and bases
        self.assertResult(
            self._calc(self._doc([(self.salary, 5000)], period="2026-02-01")), "8647", "22", "1902.34", "8647"
        )

    def test_ssc_preferential_kind_uses_own_rates(self):
        kind = _kind(
            title="ЄСВ (пільговий)",
            earning_class="employer_contribution",
            calc_method="ssc",
            is_taxable=0,
            in_ssc_base=0,
            tax="ssc",
            rates=[{"valid_from": "2026-01-01", "rate_percent": "8.41", "min_base": 8647, "max_base": 172940}],
        )
        employee = self._worker(employment_type="part_time")
        result = self._calc(self._doc([(self.salary, 10000)], employee=employee), employee, kind=kind)
        self.assertResult(result, "10000", "8.41", "841.00", "10000")
        # the default kind is still 22 %
        self.assertResult(self._calc(self._doc([(self.salary, 10000)], employee=employee), employee),
                          "10000", "22", "2200.00", "10000")

    # ---------------------------------------------------------------- net pay and document
    def test_ssc_does_not_reduce_net_pay(self):
        doc = self._doc([(self.salary, 20000)])
        doc.append("deductions", {"employee": self.employee, "earning_kind": "pit", "base_amount": 20000,
                                  "rate_percent": 18, "amount": 3600})

        def net():
            return sum(D(str(r.amount)) for r in doc.accruals) - sum(D(str(r.amount)) for r in doc.deductions)

        before = net()
        result = self._calc(doc)
        self.assertEqual(D(str(result["amount"])), D("4400.00"))
        self.assertEqual(net(), before)
        self.assertEqual(before, D("16400"))
        self.assertEqual(len(doc.contributions), 0, "calc_ssc only calculates; it does not write rows")

    # ---------------------------------------------------------------- posted_month_totals
    def _totals(self, **values):
        from beeone_app.payroll.calc.month_totals import posted_month_totals

        return posted_month_totals(self.organization, self.employee, "2026-03-01", **values)

    def test_posted_month_totals_has_ssc_base_effective(self):
        _post(self.organization, self.employee, "ssc", "employer_contribution", 1902.34, base_amount=8647)
        _post(self.organization, self.employee, "ssc", "employer_contribution", 297.66, base_amount=1353)
        totals = self._totals()
        self.assertEqual(D(str(totals["ssc_base_effective"])), D("10000"))
        self.assertEqual(D(str(totals["ssc"])), D("2200.00"))
        self.assertIsInstance(totals["ssc_base_effective"], D)

    def test_posted_month_totals_ssc_base_effective_empty(self):
        self.assertEqual(D(str(self._totals()["ssc_base_effective"])), D(0))

    def test_posted_month_totals_ssc_base_effective_other_month(self):
        _post(self.organization, self.employee, "ssc", "employer_contribution", 4400, base_amount=20000)
        _post(
            self.organization, self.employee, "ssc", "employer_contribution", 999, base_amount=999,
            period="2026-04-01", date="2026-04-30",
        )
        self.assertEqual(D(str(self._totals()["ssc_base_effective"])), D("20000"))
