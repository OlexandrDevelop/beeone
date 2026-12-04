# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""ZAR-050: Payroll Accrual — table «Нарахування»: quantity, rate, amount, «Вручну змінено».

Source of truth: docs/зарплата/нарахування-зарплати.md (Поведінка полів › ТЧ «Нарахування» › Кількість (qty),
Ставка / оклад (rate), Сума (amount), Вручну змінено (is_manual)).

Contract fixed by the tests (the docs are silent on the interface; Developer builds on it):
- the reactions are the ``@on_change("Payroll Accrual", "accruals.<field>")`` handlers, driven by
  ``beeone_app.tests.forms.change_row``; they set ``is_manual`` of the row, recalculate ``amount`` and set the
  service flag ``needs_recalc`` of the document (as in ZAR-049);
- the totals are counted by ``@totals`` (``forms.recalculate_totals``): ``total_accrued`` is the sum of ``amount``
  of the rows (the full set of totals is ZAR-064);
- the rights are the roles «Бачити зарплату» and «Змінювати нарахування» (ZAR-047): the amount of a row with a
  method other than ``manual``/``fixed`` is changed on save only by a user with the role «Змінювати нарахування»
  (the docs give no message, so a ``PermissionError`` or a ``ValidationError`` is accepted); the column ``rate`` of
  the table is a permlevel > 0 field: read with «Бачити зарплату», written with «Змінювати нарахування»;
- the server checks run on save and name the row by its number.

Deferred without stubs (the objects they need do not exist yet):
- recalculation of ``amount`` for ``salary`` (А2), ``sales_percent`` and ``percent_of_base`` (ZAR-052…ZAR-056),
  ``piecework`` (the amount comes from the work orders): the formulas are not part of this task;
- the icon of ``is_manual`` and the re-fill that keeps manual rows (ZAR-051): no form-metadata API;
- «автоматично перед проведенням» recalculation of deductions (ZAR-058…ZAR-062): only the flag is checked.
"""

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.core import forms
from beeone_app.tests import forms as form_helpers
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Payroll Accrual"
ITEM = "Payroll Accrual Item"
ACCOUNTANT = "Бухгалтер із зарплати"
VIEW_RIGHT = "Бачити зарплату"
EDIT_RIGHT = "Змінювати нарахування"


def _worker(organization):
    from beeone_app.tests.factories.payroll import make_employee, make_employee_history

    employee = make_employee(organization=organization, hire_date="2026-01-01").name
    make_employee_history(employee=employee, period="2026-01-01", is_working=1)
    return employee


def _analytics():
    from beeone_app.tests.factories.company import make_business_unit
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

    return {
        "department": make_business_unit(unit_type="department").name,
        "business_line": make_business_line().name,
        "income_expense_item": make_income_expense_item().name,
    }


def _kind(method, **values):
    from beeone_app.tests.factories.payroll import make_earning_deduction_kind

    return make_earning_deduction_kind(calc_method=method, **values).name


def _row(employee, kind, **values):
    row = {"employee": employee, "earning_kind": kind, **_analytics()}
    row.update(values)
    return row


def _doc_values(organization, rows):
    return {
        "doctype": DOCTYPE,
        "organization": organization,
        "pay_period": "2026-03-01",
        "posting_date": "2026-03-31",
        "accruals": rows,
    }


def _save(organization, rows):
    doc = frappe.get_doc(_doc_values(organization, rows))
    doc.insert()
    return doc


def _form_doc(organization, rows):
    doc = form_helpers.new(
        DOCTYPE, organization=organization, pay_period="2026-03-01", posting_date="2026-03-31"
    )
    for row in rows:
        doc.append("accruals", row)
    return doc


class _SessionUser:
    def __init__(self, roles):
        self.roles = roles

    def __enter__(self):
        from beeone_app.tests.factories.company import make_user

        self.previous = frappe.session.user
        user = make_user(roles=list(self.roles))
        frappe.set_user(user.name)
        return user.name

    def __exit__(self, *exc):
        frappe.set_user(self.previous)


class TestZar050AccrualRowAmounts(HiveFirmTestCase):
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
        frappe.db.set_single_value("BeeOne Settings", "use_time_tracking", 1)
        clear_settings_cache()
        self.organization = make_organization().name
        self.employee = _worker(self.organization)
        self.hourly = _kind("hourly")
        self.fixed = _kind("fixed")
        self.salary = _kind("salary")
        self.bonus = _kind("manual")

    def _form(self):
        from beeone_app.payroll.doctype.payroll_accrual import payroll_accrual_form

        return payroll_accrual_form

    def assertRejected(self, fn, text):
        with self.assertRaises(frappe.ValidationError) as ctx:
            fn()
        self.assertIn(text, str(ctx.exception))

    def assertForbidden(self, fn):
        with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
            fn()

    def _row_doc(self, kind, **values):
        return _form_doc(self.organization, [_row(self.employee, kind, **values)])

    # ---------------------------------------------------------------- qty / rate signs
    def test_qty_negative_rejected(self):
        rows = [_row(self.employee, self.hourly, qty=-1, rate=150, amount=100)]
        self.assertRejected(lambda: _save(self.organization, rows), "Кількість не може бути від'ємною (рядок 1)")

    def test_qty_negative_names_row_number(self):
        rows = [
            _row(self.employee, self.hourly, qty=1, rate=150, amount=150),
            _row(self.employee, self.hourly, qty=-2, rate=150, amount=100),
        ]
        self.assertRejected(lambda: _save(self.organization, rows), "Кількість не може бути від'ємною (рядок 2)")

    def test_rate_negative_rejected(self):
        rows = [_row(self.employee, self.hourly, qty=1, rate=-10, amount=100)]
        self.assertRejected(lambda: _save(self.organization, rows), "Ставка не може бути від'ємною")

    def test_zero_qty_and_rate_accepted(self):
        rows = [_row(self.employee, self.hourly, qty=0, rate=0, amount=100)]
        self.assertTrue(_save(self.organization, rows).name)

    # ---------------------------------------------------------------- recalculation
    def test_hourly_qty_change_recalculates_amount(self):
        doc = self._row_doc(self.hourly, rate=150, qty=0, amount=0)
        form_helpers.change_row(doc, "accruals", 0, "qty", 10.5)
        self.assertEqual(float(doc.accruals[0].amount), 1575.00)
        self.assertEqual(int(doc.accruals[0].is_manual or 0), 1)
        form_helpers.change_row(doc, "accruals", 0, "qty", 8)
        self.assertEqual(float(doc.accruals[0].amount), 1200.00)
        self.assertEqual(int(doc.accruals[0].is_manual or 0), 1)

    def test_amount_is_rounded_to_cents(self):
        doc = self._row_doc(self.hourly, rate=100.55, qty=0, amount=0)
        form_helpers.change_row(doc, "accruals", 0, "qty", 3.333)
        self.assertEqual(float(doc.accruals[0].amount), round(3.333 * 100.55, 2))

    def test_hourly_rate_change_recalculates_amount(self):
        from unittest.mock import patch

        doc = self._row_doc(self.hourly, rate=150, qty=10, amount=1500)
        # ZAR-053: a rate change takes the hours of the month from «Відпрацьований час» (10 h here)
        with patch("beeone_app.payroll.calc.hourly.hourly_qty", return_value=10):
            form_helpers.change_row(doc, "accruals", 0, "rate", 200)
        self.assertEqual(float(doc.accruals[0].amount), 2000.00)
        self.assertEqual(int(doc.accruals[0].is_manual or 0), 1)

    def test_fixed_rate_equals_amount(self):
        doc = self._row_doc(self.fixed, rate=0, amount=0)
        form_helpers.change_row(doc, "accruals", 0, "rate", 1000)
        self.assertEqual(float(doc.accruals[0].amount), 1000.00)
        self.assertEqual(int(doc.accruals[0].is_manual or 0), 1)

    def test_manual_kind_amount_default_zero_and_manual_flag(self):
        row = {"employee": self.employee, **_analytics()}
        doc = _form_doc(self.organization, [row])
        form_helpers.change_row(doc, "accruals", 0, "earning_kind", self.bonus)
        self.assertEqual(float(doc.accruals[0].amount or 0), 0.0)
        self.assertEqual(int(doc.accruals[0].is_manual or 0), 1)

    def test_amount_change_sets_manual_and_marks_recalc(self):
        doc = self._row_doc(self.bonus, amount=100)
        doc.needs_recalc = 0
        self.assertFalse(int(doc.accruals[0].is_manual or 0))
        form_helpers.change_row(doc, "accruals", 0, "amount", 250)
        self.assertEqual(float(doc.accruals[0].amount), 250.0)
        self.assertEqual(int(doc.accruals[0].is_manual or 0), 1)
        self.assertEqual(int(doc.needs_recalc or 0), 1)

    def test_totals_updated_after_amount_change(self):
        doc = self._row_doc(self.bonus, amount=100)
        doc.append("accruals", _row(self.employee, self.bonus, amount=50))
        forms.recalculate_totals(doc)
        self.assertEqual(float(doc.total_accrued or 0), 150.0)
        form_helpers.change_row(doc, "accruals", 0, "amount", 400)
        forms.recalculate_totals(doc)
        self.assertEqual(float(doc.total_accrued or 0), 450.0)

    # ---------------------------------------------------------------- visibility
    def test_qty_hidden_for_fixed_and_manual(self):
        form = self._form()
        for kind, method in ((self.fixed, "fixed"), (self.bonus, "manual")):
            with self.subTest(method=method):
                doc = self._row_doc(kind)
                self.assertNotIn("qty", form.visible_row_fields(doc, doc.accruals[0]))
        doc = self._row_doc(self.hourly)
        self.assertIn("qty", form.visible_row_fields(doc, doc.accruals[0]))

    def test_rate_hidden_without_view_salary_right(self):
        doc = _save(self.organization, [_row(self.employee, self.hourly, qty=2, rate=150, amount=300)])
        level = int(frappe.get_meta(ITEM).get_field("rate").permlevel or 0)
        self.assertGreater(level, 0, "the column «Ставка» is closed by a permission level")
        meta = frappe.get_meta(DOCTYPE)
        with _SessionUser([ACCOUNTANT]):
            self.assertNotIn(level, meta.get_permlevel_access("read"))
            loaded = frappe.get_doc(DOCTYPE, doc.name)
            loaded.apply_fieldlevel_read_permissions()
            self.assertFalse(loaded.accruals[0].get("rate"))
        with _SessionUser([ACCOUNTANT, VIEW_RIGHT]):
            self.assertIn(level, meta.get_permlevel_access("read"))
            self.assertNotIn(level, meta.get_permlevel_access("write"))
            loaded = frappe.get_doc(DOCTYPE, doc.name)
            loaded.apply_fieldlevel_read_permissions()
            self.assertEqual(float(loaded.accruals[0].rate), 150.0)
        with _SessionUser([ACCOUNTANT, VIEW_RIGHT, EDIT_RIGHT]):
            self.assertIn(level, meta.get_permlevel_access("write"))

    def test_is_manual_readonly(self):
        field = frappe.get_meta(ITEM).get_field("is_manual")
        self.assertEqual(field.fieldtype, "Check")
        self.assertTrue(int(field.read_only))

    # ---------------------------------------------------------------- rights to change the amount
    def _saved(self):
        return _save(
            self.organization,
            [
                _row(self.employee, self.salary, qty=160, rate=20000, amount=20000),
                _row(self.employee, self.bonus, amount=500),
                _row(self.employee, self.fixed, rate=300, amount=300),
            ],
        )

    def _change_amount(self, name, idx, amount):
        loaded = frappe.get_doc(DOCTYPE, name)
        loaded.accruals[idx].amount = amount
        loaded.save()
        return loaded

    def test_amount_edit_requires_right_for_salary_kind(self):
        doc = self._saved()
        with _SessionUser([ACCOUNTANT, VIEW_RIGHT]):
            self.assertForbidden(lambda: self._change_amount(doc.name, 0, 19000))
            self.assertEqual(float(frappe.db.get_value(ITEM, doc.accruals[0].name, "amount")), 20000.0)
            # «Вручну» and «Фіксована сума» are edited without the right
            self.assertEqual(float(self._change_amount(doc.name, 1, 700).accruals[1].amount), 700.0)
            self.assertEqual(float(self._change_amount(doc.name, 2, 350).accruals[2].amount), 350.0)

    def test_amount_edit_allowed_with_right_and_marks_manual(self):
        doc = self._saved()
        with _SessionUser([ACCOUNTANT, VIEW_RIGHT, EDIT_RIGHT]):
            loaded = self._change_amount(doc.name, 0, 19000)
        self.assertEqual(float(frappe.db.get_value(ITEM, doc.accruals[0].name, "amount")), 19000.0)
        self.assertEqual(int(frappe.db.get_value(ITEM, doc.accruals[0].name, "is_manual")), 1)
        self.assertEqual(loaded.accruals[0].idx, 1)

    def test_saving_salary_row_unchanged_needs_no_right(self):
        doc = self._saved()
        with _SessionUser([ACCOUNTANT, VIEW_RIGHT]):
            loaded = frappe.get_doc(DOCTYPE, doc.name)
            loaded.comment = "only the comment"
            loaded.save()
        self.assertEqual(float(frappe.db.get_value(ITEM, doc.accruals[0].name, "amount")), 20000.0)

    # ---------------------------------------------------------------- amount checks
    def test_zero_amount_rejected(self):
        rows = [_row(self.employee, self.bonus, amount=0)]
        self.assertRejected(lambda: _save(self.organization, rows), "Нульова сума в рядку 1")

    def test_zero_amount_names_row_number(self):
        rows = [_row(self.employee, self.bonus, amount=10), _row(self.employee, self.bonus, amount=0)]
        self.assertRejected(lambda: _save(self.organization, rows), "Нульова сума в рядку 2")

    def test_negative_amount_without_right(self):
        rows = [_row(self.employee, self.bonus, amount=-500)]
        with _SessionUser([ACCOUNTANT, VIEW_RIGHT]):
            self.assertRejected(lambda: _save(self.organization, rows), "Від'ємна сума в рядку 1")
        with _SessionUser([ACCOUNTANT, VIEW_RIGHT, EDIT_RIGHT]):
            doc = _save(self.organization, rows)
        self.assertEqual(float(doc.accruals[0].amount), -500.0)

    def test_positive_amount_without_right_accepted(self):
        rows = [_row(self.employee, self.bonus, amount=500)]
        with _SessionUser([ACCOUNTANT, VIEW_RIGHT]):
            doc = _save(self.organization, rows)
        self.assertEqual(float(doc.accruals[0].amount), 500.0)
