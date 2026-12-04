# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for ZAR-063: Payroll Accrual — table «Внески» (``contributions``).

Source of truth: docs/зарплата/нарахування-зарплати.md (Поведінка полів › ТЧ «Внески»; Структура › Внески).
The spec has no differences from the docs.

Contract fixed by the tests (the docs and the spec are silent on the exact interface):
- the choices are ``@choice("Payroll Accrual", "contributions.<field>")`` handlers read through
  ``beeone_app.core.api.choice_filters(doc, "contributions.<field>")`` (they work with ``row=None``):
  ``employee`` — the employees of ``accruals``; ``earning_kind`` — the class «Внесок роботодавця»;
- the server checks run on save and name the row by its number; the messages are those of the docs;
- the columns ``department``, ``business_line``, ``income_expense_item`` are ``read_only`` in the DocType (filled by A8);
- the right «Змінювати утримання» is needed to change a saved row (the same rule as for «Утримання», ZAR-057): without
  it a change of ``base_amount``, ``rate_percent`` or ``amount`` of a saved row is rejected on save
  (``PermissionError`` or ``ValidationError``); saving unchanged rows needs no right;
- the reactions are ``@on_change("Payroll Accrual", "contributions.base_amount" / "contributions.rate_percent")``:
  ``amount = round(base_amount × rate_percent / 100, 2)`` (the distributed part follows its base proportionally);
  a change of ``contributions.amount`` keeps the amount as typed; in all cases ``total_ssc`` is the sum of the
  ``amount`` of the contributions (``@totals``).

Deferred without stubs (the objects they need do not exist yet):
- ``test_sum_mismatch_message_text`` — the check «Σ внесків співробітника = calc_ssc().amount» runs at posting
  (ZAR-068), which does not exist yet;
- the analytics part ``production_order`` of the combination — the field is added by ZAR-066.
"""

from decimal import Decimal

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.core import api
from beeone_app.tests import forms as form_helpers
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Payroll Accrual"
CONTRIBUTION = "Payroll Accrual Contribution"
KIND = "Earning Deduction Kind"
ACCOUNTANT = "Бухгалтер із зарплати"
VIEW_RIGHT = "Бачити зарплату"
EDIT_DEDUCTIONS_RIGHT = "Змінювати утримання"
D = Decimal
ANALYTICS_FIELDS = ("department", "business_line", "income_expense_item")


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


class TestZar063AccrualContributionsTable(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.addCleanup(setattr, frappe.local, "lang", previous_lang)
        self.addCleanup(clear_settings_cache)
        from beeone_app.company.settings import get_setting
        from beeone_app.tests.factories.company import make_currency, make_beeone_settings, make_organization

        # the accrual is available only with the option «Зарплата і персонал» (KOM-100)
        values = {"accounting_start_date": "2026-01-01", "use_payroll": 1}
        if not get_setting("accounting_currency"):
            values["accounting_currency"] = make_currency("UAH").name
        make_beeone_settings(**values)
        clear_settings_cache()
        self.organization = make_organization().name
        self.employee = self._worker()
        self.salary = _kind()
        self.analytics = _analytics()
        self.ssc = frappe.db.get_value(KIND, {"code": "ssc"}, "name")

    def _worker(self):
        from beeone_app.tests.factories.payroll import make_employee, make_employee_history

        employee = make_employee(organization=self.organization, hire_date="2026-03-10").name
        make_employee_history(employee=employee, period="2026-03-10", is_working=1, employment_type="main")
        return employee

    def _accrual(self, analytics=None, employee=None, amount=10000):
        return {
            "employee": employee or self.employee,
            "earning_kind": self.salary,
            "amount": amount,
            **(analytics or self.analytics),
        }

    def _contribution(self, analytics=None, **values):
        row = {
            "employee": self.employee,
            "earning_kind": self.ssc,
            "base_amount": 10000,
            "rate_percent": 22,
            "amount": 2200,
            **(analytics or self.analytics),
        }
        row.update(values)
        return row

    def _values(self, accruals=None, contributions=None):
        return {
            "doctype": DOCTYPE,
            "organization": self.organization,
            "pay_period": "2026-03-01",
            "posting_date": "2026-03-31",
            "accruals": accruals if accruals is not None else [self._accrual()],
            "contributions": contributions if contributions is not None else [self._contribution()],
        }

    def _save(self, accruals=None, contributions=None):
        doc = frappe.get_doc(self._values(accruals, contributions))
        doc.insert(ignore_permissions=True)
        return doc

    def _unsaved(self, contributions=None):
        doc = form_helpers.new(
            DOCTYPE, organization=self.organization, pay_period="2026-03-01", posting_date="2026-03-31"
        )
        doc.append("accruals", self._accrual())
        for row in contributions or []:
            doc.append("contributions", row)
        return doc

    def assertRejected(self, fn, text=None):
        with self.assertRaises(frappe.ValidationError) as ctx:
            fn()
        if text:
            self.assertIn(text, str(ctx.exception))

    def _allowed(self, doc, field, doctype):
        filters = api.choice_filters(doc, f"contributions.{field}", None)
        return set(frappe.get_all(doctype, filters=filters, pluck="name", limit_page_length=0))

    # ---------------------------------------------------------------- employee, kind
    def test_idx_is_sequential(self):
        doc = self._save(contributions=[self._contribution(), self._contribution(rate_percent=22, amount=1)])
        self.assertEqual([row.idx for row in doc.contributions], [1, 2])

    def test_kind_must_be_contribution(self):
        title = frappe.db.get_value(KIND, self.salary, "title")
        self.assertRejected(
            lambda: self._save(contributions=[self._contribution(earning_kind=self.salary)]),
            f"Вид „{title}“ не є внеском роботодавця",
        )

    def test_kind_choice_only_contributions(self):
        allowed = self._allowed(self._unsaved(), "earning_kind", KIND)
        self.assertIn(self.ssc, allowed)
        self.assertNotIn(self.salary, allowed)

    def test_contribution_kind_accepted(self):
        doc = self._save()
        self.assertEqual(doc.contributions[0].earning_kind, self.ssc)

    def test_employee_must_be_in_accruals(self):
        other = self._worker()
        self.assertRejected(lambda: self._save(contributions=[self._contribution(employee=other)]))

    def test_employee_choice_from_accruals(self):
        other = self._worker()
        allowed = self._allowed(self._unsaved(), "employee", "Employee")
        self.assertIn(self.employee, allowed)
        self.assertNotIn(other, allowed)

    # ---------------------------------------------------------------- ranges
    def test_rate_range(self):
        self.assertRejected(
            lambda: self._save(contributions=[self._contribution(rate_percent=101)]),
            "База/ставка поза діапазоном (рядок 1)",
        )

    def test_rate_negative(self):
        self.assertRejected(
            lambda: self._save(contributions=[self._contribution(rate_percent=-1)]),
            "База/ставка поза діапазоном (рядок 1)",
        )

    def test_rate_bounds_accepted(self):
        doc = self._save(contributions=[self._contribution(rate_percent=100), self._contribution(rate_percent=0)])
        self.assertEqual(len(doc.contributions), 2)

    def test_base_negative(self):
        self.assertRejected(
            lambda: self._save(contributions=[self._contribution(base_amount=-0.01)]),
            "База/ставка поза діапазоном (рядок 1)",
        )

    def test_range_message_names_the_row(self):
        self.assertRejected(
            lambda: self._save(contributions=[self._contribution(), self._contribution(rate_percent=150)]),
            "База/ставка поза діапазоном (рядок 2)",
        )

    # ---------------------------------------------------------------- analytics
    def test_analytics_must_exist_in_accruals(self):
        foreign = {**self.analytics, "department": _analytics()["department"]}
        self.assertRejected(
            lambda: self._save(contributions=[self._contribution(analytics=foreign)]),
            "Аналітика внеску (рядок 1) відсутня серед нарахувань",
        )

    def test_analytics_combination_must_exist(self):
        # every value is present among the accruals, but not in one row
        first, second = _analytics(), _analytics()
        mixed = {**first, "income_expense_item": second["income_expense_item"]}
        self.assertRejected(
            lambda: self._save(
                accruals=[self._accrual(first), self._accrual(second)],
                contributions=[self._contribution(analytics=mixed)],
            ),
            "Аналітика внеску (рядок 1) відсутня серед нарахувань",
        )

    def test_analytics_of_other_employee_rejected(self):
        other = self._worker()
        theirs = _analytics()
        self.assertRejected(
            lambda: self._save(
                accruals=[self._accrual(), self._accrual(theirs, employee=other)],
                contributions=[self._contribution(analytics=theirs)],
            ),
            "Аналітика внеску (рядок 1) відсутня серед нарахувань",
        )

    def test_analytics_of_accrual_accepted(self):
        second = _analytics()
        doc = self._save(
            accruals=[self._accrual(), self._accrual(second)],
            contributions=[self._contribution(), self._contribution(analytics=second)],
        )
        self.assertEqual(len(doc.contributions), 2)

    def test_analytics_fields_readonly(self):
        meta = frappe.get_meta(CONTRIBUTION)
        for fieldname in ANALYTICS_FIELDS:
            self.assertTrue(meta.get_field(fieldname).read_only, fieldname)

    # ---------------------------------------------------------------- rights
    def _as(self, roles):
        from beeone_app.tests.factories.company import make_user

        previous = frappe.session.user
        frappe.set_user(make_user(roles=list(roles)).name)
        self.addCleanup(frappe.set_user, previous)

    def _change(self, name, **values):
        loaded = frappe.get_doc(DOCTYPE, name)
        loaded.contributions[0].update(values)
        loaded.save()
        return loaded

    def _stored(self, row, fieldname):
        return float(frappe.db.get_value(CONTRIBUTION, row, fieldname))

    def test_readonly_without_right(self):
        doc = self._save()
        row = doc.contributions[0].name
        self._as([ACCOUNTANT, VIEW_RIGHT])
        for fieldname, value in (("amount", 1500), ("base_amount", 5000), ("rate_percent", 10)):
            with self.subTest(fieldname):
                with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
                    self._change(doc.name, **{fieldname: value})
        self.assertEqual(self._stored(row, "amount"), 2200.0)
        self.assertEqual(self._stored(row, "base_amount"), 10000.0)
        self.assertEqual(self._stored(row, "rate_percent"), 22.0)

    def test_saving_unchanged_rows_needs_no_right(self):
        doc = self._save()
        self._as([ACCOUNTANT, VIEW_RIGHT])
        loaded = frappe.get_doc(DOCTYPE, doc.name)
        loaded.comment = "only the comment"
        loaded.save()
        self.assertEqual(self._stored(doc.contributions[0].name, "amount"), 2200.0)

    def test_manual_edit_with_right(self):
        doc = self._save()
        row = doc.contributions[0].name
        self._as([ACCOUNTANT, VIEW_RIGHT, EDIT_DEDUCTIONS_RIGHT])
        self._change(doc.name, amount=2100)
        self.assertEqual(self._stored(row, "amount"), 2100.0)

    # ---------------------------------------------------------------- reactions, totals
    def _distributed(self):
        """Two rows of one employee: base 12000 → 2640, base 8000 → 1760 (rate 22 %)."""
        first, second = _analytics(), _analytics()
        doc = form_helpers.new(
            DOCTYPE, organization=self.organization, pay_period="2026-03-01", posting_date="2026-03-31"
        )
        doc.append("accruals", self._accrual(first, amount=12000))
        doc.append("accruals", self._accrual(second, amount=8000))
        doc.append("contributions", self._contribution(first, base_amount=12000, amount=2640))
        doc.append("contributions", self._contribution(second, base_amount=8000, amount=1760))
        return doc

    def test_manual_amount_change_updates_total_ssc(self):
        doc = self._distributed()
        form_helpers.change_row(doc, "contributions", 0, "amount", 2000)
        self.assertEqual(D(str(doc.contributions[0].amount)), D("2000"))
        self.assertEqual(D(str(frappe.utils.flt(doc.total_ssc, 2))), D("3760"))

    def test_total_ssc_recalculated(self):
        doc = self._distributed()
        form_helpers.change_row(doc, "contributions", 1, "amount", 1000)
        form_helpers.change_row(doc, "contributions", 0, "amount", 500)
        self.assertEqual(D(str(frappe.utils.flt(doc.total_ssc, 2))), D("1500"))

    def test_proportional_recalc_of_distributed_part(self):
        doc = self._distributed()
        form_helpers.change_row(doc, "contributions", 0, "base_amount", 6000)
        self.assertEqual(D(str(doc.contributions[0].amount)), D("1320.00"))
        self.assertEqual(D(str(doc.contributions[1].amount)), D("1760.00"))
        self.assertEqual(D(str(frappe.utils.flt(doc.total_ssc, 2))), D("3080.00"))

    def test_proportional_recalc_rounds_to_kopecks(self):
        doc = self._distributed()
        form_helpers.change_row(doc, "contributions", 0, "base_amount", "1000.01")
        self.assertEqual(D(str(doc.contributions[0].amount)), D("220.00"))

    def test_rate_change_recalculates_amount(self):
        doc = self._distributed()
        form_helpers.change_row(doc, "contributions", 0, "rate_percent", 10)
        # row 0: the helper resolves an int as a row idx (1-based) first, and 0 falls back to the list position
        self.assertEqual(D(str(doc.contributions[0].amount)), D("1200.00"))
        self.assertEqual(D(str(doc.contributions[1].amount)), D("1760"))
        self.assertEqual(D(str(frappe.utils.flt(doc.total_ssc, 2))), D("2960.00"))
