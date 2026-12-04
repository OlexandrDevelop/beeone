# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for ZAR-057: Payroll Accrual — A5 «ПДФО» (base, 18 % rate, cumulative total for the month).

Source of truth: docs/зарплата/нарахування-зарплати.md (Алгоритми › А5; Поведінка полів › ТЧ «Утримання» › База,
Ставка, Сума) and docs/зарплата/регістр-нарахування-і-утримання.md. The spec has no differences from the docs
except the points below (the docs win; PSP is ZAR-058, so the tests use employees without `social_benefit`).

Contract fixed by the tests (the docs and the spec are silent on the exact interface):
- ``beeone_app.payroll.calc.month_totals.posted_month_totals(organization, employee, pay_period, exclude_document=None)``
  returns Decimal values by the keys taxable / ssc_base / pit / military_levy / ssc, summed from «Payroll Register»;
  ``pit`` / ``military_levy`` / ``ssc`` are the sums of ``withheld`` / ``employer_contribution`` rows of the
  predefined kinds «pit» / «military_levy» / «ssc» (ZAR-033); ``exclude_document`` is the registrar name of the
  movements that are left out;
- ``beeone_app.payroll.calc.pit.calc_pit(doc, employee)`` takes the (unsaved) Payroll Accrual and the Employee name and
  returns ``{"base_amount", "rate_percent", "amount"}`` (Decimal); when the employee has no taxable accrual rows in
  the document it returns ``None`` (no row is created);
- the kind of the deduction is the predefined «pit» (rate 18 % from 2026-01-01); the tests add rates to it inside
  the rolled-back transaction;
- the form reaction on ``deductions.base_amount`` / ``deductions.rate_percent`` is an ``@on_change`` handler, the
  right of ``amount`` is checked on save («Змінювати утримання», ``PermissionError`` or ``ValidationError``).

Deferred without stubs: the button «Розрахувати утримання» that calls ``calc_pit`` for every employee (ZAR-061/067),
PSP (ZAR-058), writing the register by the posting (ZAR-069).
"""

from decimal import Decimal

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tests import forms as form_helpers
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Payroll Accrual"
ACCOUNTANT = "Бухгалтер із зарплати"
VIEW_RIGHT = "Бачити зарплату"
EDIT_ACCRUALS_RIGHT = "Змінювати нарахування"
EDIT_DEDUCTIONS_RIGHT = "Змінювати утримання"
D = Decimal
KEYS_057 = ("taxable", "ssc_base", "pit", "military_levy", "ssc")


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


class TestZar057AccrualPit(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.addCleanup(setattr, frappe.local, "lang", previous_lang)
        self.addCleanup(clear_settings_cache)
        from beeone_app.company.settings import get_setting
        from beeone_app.tests.factories.company import make_currency, make_beeone_settings, make_organization

        values = {"accounting_start_date": "2026-01-01", "use_payroll": 1}
        if not get_setting("accounting_currency"):
            values["accounting_currency"] = make_currency("UAH").name
        make_beeone_settings(**values)
        clear_settings_cache()
        self.organization = make_organization().name
        self.employee = self._worker()
        self.salary = _kind()
        self.taxable = _kind()
        self.exempt = _kind(is_taxable=0)

    def _worker(self):
        from beeone_app.tests.factories.payroll import make_employee, make_employee_history

        employee = make_employee(organization=self.organization, hire_date="2026-01-01").name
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
        from beeone_app.payroll.calc.pit import calc_pit

        return calc_pit(doc, employee or self.employee)

    def _post_pit(self, taxable, withheld, **values):
        _post(self.organization, self.employee, self.taxable, "accrued", taxable, **values)
        _post(self.organization, self.employee, "pit", "withheld", withheld, **values)

    def assertResult(self, result, base, rate, amount):
        self.assertIsNotNone(result, "a pit row is expected")
        self.assertEqual(D(str(result["base_amount"])), D(str(base)))
        self.assertEqual(D(str(result["rate_percent"])), D(str(rate)))
        self.assertEqual(D(str(result["amount"])), D(str(amount)))

    # ---------------------------------------------------------------- calc_pit
    def test_pit_18_percent(self):
        result = self._calc(self._doc([(self.taxable, 20000)]))
        self.assertResult(result, "20000", "18", "3600.00")

    def test_pit_only_taxable_rows(self):
        result = self._calc(self._doc([(self.taxable, 20000), (self.exempt, 3000)]))
        self.assertResult(result, "20000", "18", "3600.00")

    def test_pit_cumulative_second_document(self):
        self._post_pit(8000, 1440)
        result = self._calc(self._doc([(self.taxable, 12000)]))
        self.assertResult(result, "12000", "18", "2160.00")

    def test_pit_third_document(self):
        self._post_pit(8000, 1440)
        self._post_pit(12000, 2160)
        result = self._calc(self._doc([(self.taxable, 5000)]))
        self.assertResult(result, "5000", "18", "900.00")
        # pit_month = round((8000 + 12000 + 5000) × 18 %) = 4500 = 1440 + 2160 + 900
        self.assertEqual(D(str(result["amount"])) + D("1440") + D("2160"), D("4500"))

    def test_pit_storno_negative(self):
        self._post_pit(10000, 1800)
        result = self._calc(self._doc([(self.taxable, -2000)]))
        self.assertResult(result, "-2000", "18", "-360.00")

    def test_pit_storno_in_register_counts_with_sign(self):
        self._post_pit(10000, 1800)
        _post(self.organization, self.employee, self.taxable, "accrued", -2000)
        _post(self.organization, self.employee, "pit", "withheld", -360)
        result = self._calc(self._doc([(self.taxable, 500)]))
        # base_month = 10000 - 2000 + 500 = 8500 → 1530; already withheld 1800 - 360 = 1440
        self.assertResult(result, "500", "18", "90.00")

    def test_pit_rounding(self):
        result = self._calc(self._doc([(self.taxable, "3333.33")]))
        self.assertResult(result, "3333.33", "18", "600.00")

    def test_pit_month_base_never_negative(self):
        result = self._calc(self._doc([(self.taxable, -1000)]))
        self.assertEqual(D(str(result["amount"])), D("0.00"))

    def test_pit_other_month_not_cumulated(self):
        self._post_pit(8000, 1440, period="2026-03-01", date="2026-03-31")
        result = self._calc(self._doc([(self.taxable, 12000)], period="2026-04-01"))
        self.assertResult(result, "12000", "18", "2160.00")

    def test_pit_other_employee_not_cumulated(self):
        other = self._worker()
        _post(self.organization, other, self.taxable, "accrued", 8000)
        _post(self.organization, other, "pit", "withheld", 1440)
        result = self._calc(self._doc([(self.taxable, 12000)]))
        self.assertResult(result, "12000", "18", "2160.00")

    def test_pit_other_employee_rows_not_in_base(self):
        other = self._worker()
        doc = self._doc([(self.taxable, 12000)])
        doc.append(
            "accruals", {"employee": other, "earning_kind": self.taxable, "amount": 5000, **_analytics()}
        )
        self.assertResult(self._calc(doc), "12000", "18", "2160.00")
        self.assertResult(self._calc(doc, other), "5000", "18", "900.00")

    def test_pit_rate_from_rates_on_month_end(self):
        frappe.get_doc(
            {
                "doctype": "Earning Deduction Rate",
                "parent": "pit",
                "parenttype": "Earning Deduction Kind",
                "parentfield": "rates",
                "valid_from": "2026-03-20",
                "rate_percent": 19,
            }
        ).insert(ignore_permissions=True)
        self.assertResult(self._calc(self._doc([(self.taxable, 10000)])), "10000", "19", "1900.00")
        # February is still on the old rate
        self.assertResult(
            self._calc(self._doc([(self.taxable, 10000)], period="2026-02-01")), "10000", "18", "1800.00"
        )

    def test_pit_no_taxable_no_row(self):
        self.assertIsNone(self._calc(self._doc([(self.exempt, 3000)])))

    def test_pit_no_taxable_no_row_even_with_posted_taxable(self):
        self._post_pit(8000, 1440)
        self.assertIsNone(self._calc(self._doc([(self.exempt, 3000)])))

    # ---------------------------------------------------------------- manual changes
    def _pit_doc(self, base=0, rate=18, amount=0):
        doc = self._doc([(self.taxable, 10000)])
        doc.append(
            "deductions",
            {"employee": self.employee, "earning_kind": "pit", "base_amount": base, "rate_percent": rate, "amount": amount},
        )
        return doc

    def test_manual_base_change_recalculates_amount(self):
        doc = self._pit_doc()
        form_helpers.change_row(doc, "deductions", 0, "base_amount", 10000)
        self.assertEqual(D(str(doc.deductions[0].amount)), D("1800.00"))

    def test_manual_rate_change_recalculates_amount(self):
        doc = self._pit_doc(base=10000, rate=18, amount=1800)
        form_helpers.change_row(doc, "deductions", 0, "rate_percent", 10)
        self.assertEqual(D(str(doc.deductions[0].amount)), D("1000.00"))

    def test_manual_base_change_rounds_amount(self):
        doc = self._pit_doc()
        form_helpers.change_row(doc, "deductions", 0, "base_amount", "3333.33")
        self.assertEqual(D(str(doc.deductions[0].amount)), D("600.00"))

    def _saved(self):
        doc = self._pit_doc(base=10000, rate=18, amount=1800)
        doc.insert(ignore_permissions=True)
        return doc

    def _change_amount(self, name, amount):
        loaded = frappe.get_doc(DOCTYPE, name)
        loaded.deductions[0].amount = amount
        loaded.save()
        return loaded

    def _as(self, roles):
        from beeone_app.tests.factories.company import make_user

        previous = frappe.session.user
        frappe.set_user(make_user(roles=list(roles)).name)
        self.addCleanup(frappe.set_user, previous)

    def test_manual_amount_requires_right(self):
        doc = self._saved()
        row = doc.deductions[0].name
        self._as([ACCOUNTANT, VIEW_RIGHT, EDIT_ACCRUALS_RIGHT])
        with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
            self._change_amount(doc.name, 1500)
        self.assertEqual(float(frappe.db.get_value("Payroll Accrual Deduction", row, "amount")), 1800.0)

    def test_manual_amount_allowed_with_right(self):
        doc = self._saved()
        row = doc.deductions[0].name
        self._as([ACCOUNTANT, VIEW_RIGHT, EDIT_DEDUCTIONS_RIGHT])
        self._change_amount(doc.name, 1500)
        self.assertEqual(float(frappe.db.get_value("Payroll Accrual Deduction", row, "amount")), 1500.0)

    def test_saving_unchanged_amount_needs_no_right(self):
        doc = self._saved()
        self._as([ACCOUNTANT, VIEW_RIGHT])
        loaded = frappe.get_doc(DOCTYPE, doc.name)
        loaded.comment = "only the comment"
        loaded.save()
        self.assertEqual(float(frappe.get_doc(DOCTYPE, doc.name).deductions[0].amount), 1800.0)

    # ---------------------------------------------------------------- posted_month_totals
    def _totals(self, **values):
        from beeone_app.payroll.calc.month_totals import posted_month_totals

        return posted_month_totals(self.organization, self.employee, "2026-03-01", **values)

    def test_posted_month_totals_reads_register(self):
        no_ssc = _kind(in_ssc_base=0)
        no_tax = _kind(is_taxable=0, in_ssc_base=1)
        _post(self.organization, self.employee, self.taxable, "accrued", 5000)
        _post(self.organization, self.employee, no_tax, "accrued", 2000)
        _post(self.organization, self.employee, no_ssc, "accrued", 1000)
        _post(self.organization, self.employee, "pit", "withheld", 1080)
        _post(self.organization, self.employee, "military_levy", "withheld", 300)
        _post(self.organization, self.employee, "ssc", "employer_contribution", 1540)
        # not counted: another month, another employee
        _post(self.organization, self.employee, self.taxable, "accrued", 777, period="2026-04-01", date="2026-04-30")
        _post(self.organization, self._worker(), self.taxable, "accrued", 999)
        totals = self._totals()
        self.assertEqual(
            {key: D(str(totals[key])) for key in KEYS_057},
            {
                "taxable": D("6000"),
                "ssc_base": D("7000"),
                "pit": D("1080"),
                "military_levy": D("300"),
                "ssc": D("1540"),
            },
        )
        for value in totals.values():
            self.assertIsInstance(value, D)

    def test_posted_month_totals_empty(self):
        self.assertEqual(
            {key: D(str(self._totals()[key])) for key in KEYS_057}, dict.fromkeys(KEYS_057, D(0))
        )

    def test_posted_month_totals_storno_with_sign(self):
        _post(self.organization, self.employee, self.taxable, "accrued", 5000)
        _post(self.organization, self.employee, self.taxable, "accrued", -1000)
        _post(self.organization, self.employee, "pit", "withheld", 900)
        _post(self.organization, self.employee, "pit", "withheld", -180)
        totals = self._totals()
        self.assertEqual(D(str(totals["taxable"])), D("4000"))
        self.assertEqual(D(str(totals["pit"])), D("720"))

    def test_current_document_excluded_from_posted_totals(self):
        _post(self.organization, self.employee, self.taxable, "accrued", 8000)
        _post(self.organization, self.employee, "pit", "withheld", 1440)
        own = _post(self.organization, self.employee, self.taxable, "accrued", 12000)
        _post(self.organization, self.employee, "pit", "withheld", 2160)
        self.assertEqual(D(str(self._totals()["taxable"])), D("20000"))
        totals = self._totals(exclude_document=own.name)
        self.assertEqual(D(str(totals["taxable"])), D("8000"))
