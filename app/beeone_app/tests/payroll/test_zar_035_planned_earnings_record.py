# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for ZAR-035: the record form of Planned Earnings (period, employee, earning kind, «Діє»).

Source of truth: docs/зарплата/планові-нарахування.md («Хто пише», «Форма запису: поведінка полів» › Дата;
Співробітник, Вид нарахування / утримання; Діє). Where the task text and the docs leave room (decisions):
- D1 Work periods come from Employee History (ZAR-014 ``state_on``/``history``): hire = first record with
  ``is_working = 1`` (the test sets the same ``hire_date``/``dismissal_date`` on the Employee too), dismissal =
  later record with ``is_working = 0``. An employee with NO history record is not restricted (ZAR-034 factory
  ``make_planned_earnings`` creates a bare employee and must keep working).
- D2 Form context of the employee form is ``doc.flags.create_context = {"employee": <name>}`` (``forms.new(...,
  context=...)``); the HR document context is ``{"employee": ..., "effective_date": "YYYY-MM-DD"}``.
- D3 ``planned_earnings_form.read_only_fields(doc)`` returns the field names that are read only in the form
  (``employee`` in the employee-form context, otherwise nothing) and
  ``planned_earnings_form.visible_fields(doc)`` returns the set of visible value fields among
  ``amount``/``percent`` for the calculation method of the chosen kind.
- D4 The earning-kind choice filter is the registered ``@choice`` of ``Planned Earnings.earning_kind`` seen
  through ``beeone_app.core.api.choice_filters``; it is applied with ``frappe.get_all`` on Earning Deduction Kind.
- D5 The choice is also enforced on save; the text for a forbidden kind uses the kind TITLE.

Deferred (no stubs; the objects belong to other tasks): amount/percent checks, expense attributes, slices
(ZAR-036); the HR document command «Планові нарахування» (ZAR-016+).
"""

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.core import api
from beeone_app.tests import forms as form_helpers
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.payroll import (
    make_earning_deduction_kind,
    make_employee,
    make_employee_history,
    make_planned_earnings,
)

DOCTYPE = "Planned Earnings"
KIND = "Earning Deduction Kind"
RANGE_ERROR = "Дата запису поза періодом роботи співробітника"
UNIQUE_ERROR = "На цю дату вже є запис"


def _kind_by_code(code):
    name = frappe.db.get_value(KIND, {"code": code}, "name")
    if not name:
        raise AssertionError(f"Predefined earning kind '{code}' is missing")
    return name


def _worker(hire="2026-02-01", dismissal=None):
    """An employee hired on ``hire`` (and dismissed on ``dismissal``), recorded in Employee History."""
    data = {"hire_date": hire}
    if dismissal:
        data["dismissal_date"] = dismissal
    employee = make_employee(**data).name
    make_employee_history(employee=employee, period=hire, is_working=1)
    if dismissal:
        make_employee_history(employee=employee, period=dismissal, is_working=0)
    return employee


def _record(**values):
    return make_planned_earnings(**values)


class TestZar035PlannedEarningsRecord(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.addCleanup(setattr, frappe.local, "lang", previous_lang)
        self.addCleanup(clear_settings_cache)

    def set_option(self, name, value):
        frappe.db.set_single_value("BeeOne Settings", name, value)
        clear_settings_cache()

    def assertRejected(self, fn, text=None):
        with self.assertRaises(frappe.ValidationError) as ctx:
            fn()
        if text:
            self.assertIn(text, str(ctx.exception))

    def _form(self):
        from beeone_app.payroll.doctype.planned_earnings import planned_earnings_form

        return planned_earnings_form

    def _allowed_kinds(self, employee=None):
        """Names of the earning kinds the form offers for the earning_kind field."""
        doc = form_helpers.new(DOCTYPE, context={"employee": employee} if employee else None)
        if employee:
            doc.employee = employee
        filters = api.choice_filters(doc, "earning_kind")
        return set(frappe.get_all(KIND, filters=filters, pluck="name", limit_page_length=0))

    # ------------------------------------------------------------------ period
    def test_period_default_first_of_month(self):
        with self.on_date("2026-03-15"):
            doc = form_helpers.new(DOCTYPE)
        self.assertEqual(str(doc.period), "2026-03-01")

    def test_period_from_hr_document_effective_date(self):
        doc = form_helpers.new(DOCTYPE, context={"effective_date": "2026-04-10"})
        self.assertEqual(str(doc.period), "2026-04-10")

    def test_period_before_hire_rejected(self):
        employee = _worker(hire="2026-02-01")
        self.assertRejected(lambda: _record(employee=employee, period="2026-01-31"), RANGE_ERROR)

    def test_period_after_dismissal_rejected(self):
        employee = _worker(hire="2026-02-01", dismissal="2026-03-10")
        self.assertRejected(lambda: _record(employee=employee, period="2026-03-11"), RANGE_ERROR)

    def test_period_on_hire_date_ok(self):
        employee = _worker(hire="2026-02-01")
        doc = _record(employee=employee, period="2026-02-01")
        self.assertEqual(str(doc.period), "2026-02-01")
        self.assertTrue(doc.name)

    def test_unique_per_date(self):
        employee = _worker()
        kind = make_earning_deduction_kind(calc_method="salary").name
        _record(employee=employee, earning_kind=kind, period="2026-03-01")
        self.assertRejected(lambda: _record(employee=employee, earning_kind=kind, period="2026-03-01"), UNIQUE_ERROR)

    def test_same_kind_other_date_ok(self):
        employee = _worker()
        kind = make_earning_deduction_kind(calc_method="salary").name
        _record(employee=employee, earning_kind=kind, period="2026-03-01")
        second = _record(employee=employee, earning_kind=kind, period="2026-04-01")
        self.assertTrue(second.name)

    # ---------------------------------------------------------------- employee
    def test_employee_must_be_working_on_period(self):
        employee = _worker(hire="2026-02-01", dismissal="2026-03-10")
        self.assertRejected(lambda: _record(employee=employee, period="2026-03-20"))
        self.assertTrue(_record(employee=employee, period="2026-03-05").name)

    def test_employee_required(self):
        doc = frappe.get_doc(
            {
                "doctype": DOCTYPE,
                "earning_kind": make_earning_deduction_kind(calc_method="salary").name,
                "period": "2026-03-01",
                "amount": 100,
            }
        )
        with self.assertRaises(frappe.MandatoryError):
            doc.insert(ignore_permissions=True)

    def test_employee_readonly_in_employee_form(self):
        employee = _worker()
        in_employee_form = form_helpers.new(DOCTYPE, context={"employee": employee})
        self.assertEqual(in_employee_form.employee, employee)
        self.assertIn("employee", self._form().read_only_fields(in_employee_form))
        standalone = form_helpers.new(DOCTYPE)
        self.assertNotIn("employee", self._form().read_only_fields(standalone))

    # ------------------------------------------------------------------- kinds
    def test_kind_choice_excludes_taxes_and_manual(self):
        allowed = self._allowed_kinds()
        self.assertIn(_kind_by_code("salary"), allowed)
        self.assertIn(_kind_by_code("sales_bonus"), allowed)
        for code in ("pit", "military_levy", "ssc", "bonus"):
            self.assertNotIn(_kind_by_code(code), allowed, code)
        fixed = make_earning_deduction_kind(calc_method="fixed").name
        self.assertIn(fixed, self._allowed_kinds())

    def test_kind_choice_hourly_piecework_need_options(self):
        hourly, piecework = _kind_by_code("hourly_pay"), _kind_by_code("piecework_pay")
        self.set_option("use_time_tracking", 0)
        self.set_option("use_piecework", 0)
        allowed = self._allowed_kinds()
        self.assertNotIn(hourly, allowed)
        self.assertNotIn(piecework, allowed)
        self.set_option("use_time_tracking", 1)
        self.set_option("use_piecework", 1)
        allowed = self._allowed_kinds()
        self.assertIn(hourly, allowed)
        self.assertIn(piecework, allowed)

    def test_kind_pit_rejected_text(self):
        employee = _worker()
        self.assertRejected(
            lambda: _record(employee=employee, earning_kind=_kind_by_code("pit"), amount=0, period="2026-03-01"),
            "Вид „ПДФО“ не може бути плановим нарахуванням",
        )

    def test_kind_piecework_requires_option(self):
        employee = _worker()
        self.set_option("use_piecework", 0)
        self.assertRejected(
            lambda: _record(
                employee=employee, earning_kind=_kind_by_code("piecework_pay"), amount=10, period="2026-03-01"
            ),
            "Вид „Відрядна оплата“ не може бути плановим нарахуванням",
        )
        self.set_option("use_piecework", 1)
        self.assertTrue(
            _record(employee=employee, earning_kind=_kind_by_code("piecework_pay"), amount=10, period="2026-03-01").name
        )

    def test_kind_change_toggles_visibility_and_clears(self):
        form = self._form()
        doc = form_helpers.new(DOCTYPE, earning_kind=_kind_by_code("salary"), amount=20000, percent=0)
        form_helpers.change(doc, "earning_kind", _kind_by_code("salary"))
        visible = form.visible_fields(doc)
        self.assertIn("amount", visible)
        self.assertNotIn("percent", visible)
        doc.percent = 5
        form_helpers.change(doc, "earning_kind", _kind_by_code("sales_bonus"))
        visible = form.visible_fields(doc)
        self.assertIn("percent", visible)
        self.assertNotIn("amount", visible)
        self.assertEqual(doc.amount or 0, 0, "the hidden amount is cleared")
        self.assertEqual(doc.percent, 5, "the visible percent is kept")
        form_helpers.change(doc, "earning_kind", _kind_by_code("salary"))
        self.assertEqual(doc.percent or 0, 0, "the percent hidden by the salary kind is cleared")

    # --------------------------------------------------------------- is_active
    def test_is_active_default_true(self):
        self.assertEqual(form_helpers.new(DOCTYPE).is_active, 1)

    def test_is_active_false_clears_values(self):
        doc = form_helpers.new(
            DOCTYPE, earning_kind=_kind_by_code("salary"), is_active=1, amount=20000, percent=0
        )
        doc.percent = 7
        form_helpers.change(doc, "is_active", 0)
        self.assertEqual(doc.amount or 0, 0)
        self.assertEqual(doc.percent or 0, 0)
        self.assertNotIn("amount", self._form().visible_fields(doc))
        self.assertNotIn("percent", self._form().visible_fields(doc))

    def test_is_active_false_clears_values_on_save(self):
        employee = _worker()
        doc = _record(employee=employee, period="2026-03-01", amount=20000, is_active=0)
        doc.reload()
        self.assertEqual(doc.is_active, 0)
        self.assertEqual(doc.amount or 0, 0)
        self.assertEqual(doc.percent or 0, 0)
