# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for ZAR-062: Payroll Accrual — table «Утримання» (``deductions``).

Source of truth: docs/зарплата/нарахування-зарплати.md (Поведінка полів › ТЧ «Утримання»; Структура › Утримання;
Підсумки документа) and docs/зарплата/планові-нарахування.md. The spec has no differences from the docs.

Contract fixed by the tests (the docs and the spec are silent on the exact interface):
- the choices are ``@choice("Payroll Accrual", "deductions.<field>")`` handlers read through
  ``beeone_app.core.api.choice_filters(doc, "deductions.<field>")`` (they work with ``row=None``): ``employee`` — the
  employees of ``accruals``; ``earning_kind`` — the class «Утримання» (``deduction``);
- the server checks run on save and name the row by its number; employees and kinds are named in the messages by their
  titles (the employee — «Іваненко П. О. (000000001)»);
- the reactions are ``@on_change("Payroll Accrual", "deductions.employee" / "deductions.earning_kind")``: they fill
  ``base_amount``, ``rate_percent``, ``amount`` by the calculation method of the kind (``pit`` — ``calc_pit``,
  ``military_levy`` — ``calc_military_levy``, ``percent_of_base`` — the sum of the accruals of the employee whose kind
  is in ``base_kinds`` × the ``percent`` of the planned record, ``fixed`` — the ``amount`` of the planned record
  valid at the end of the month, ``manual`` — zero);
- ``beeone_app.payroll.calc.other_deductions.planned_deductions(employee, date)`` returns a list of dicts with at least
  ``earning_kind``, ``calc_method``, ``amount``, ``percent`` — the active planned records (``planned_on``) whose kind is
  of the class ``deduction`` and of the method ``fixed`` or ``percent_of_base`` (a ``manual`` kind cannot be planned);
- ``payroll_accrual_form.visible_deduction_fields(doc, row)`` returns the set of the columns among ``{"rate"}`` that are
  shown: ``rate`` for ``pit``, ``military_levy``, ``percent_of_base``; the columns ``base_amount``, ``rate_percent``,
  ``amount`` of the table are closed by a permission level (the right «Бачити зарплату»), as ``rate`` of «Нарахування»;
- the right «Змінювати утримання» is needed to change the ``amount`` of a saved row of the method ``pit`` or
  ``military_levy`` (``PermissionError`` or ``ValidationError``); the ``amount`` of the other methods is free;
- the totals: ``total_withheld`` = Σ ``deductions.amount``; ``total_net`` = ``total_accrued − total_withheld``;
  ``employee_totals`` rows (``employee``, ``accrued``, ``withheld``, ``net_pay``) follow (``@totals``).

Deferred without stubs (the objects they need do not exist yet):
- ``test_excess_message_text`` — the check «Σ утримань співробітника ≤ Σ його нарахувань» runs at posting (ZAR-068);
- the addition of the rows of ``planned_deductions`` by the button «Розрахувати утримання» (ZAR-065);
- the payee of the deduction (a column of the kind, not of the row): its posting to 685 is the accounting subsystem.
"""

from decimal import Decimal

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.core import api
from beeone_app.tests import forms as form_helpers
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Payroll Accrual"
DEDUCTION = "Payroll Accrual Deduction"
KIND = "Earning Deduction Kind"
ACCOUNTANT = "Бухгалтер із зарплати"
VIEW_RIGHT = "Бачити зарплату"
EDIT_DEDUCTIONS_RIGHT = "Змінювати утримання"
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


def _deduction_kind(method, **values):
    values.setdefault("is_taxable", 0)
    values.setdefault("in_ssc_base", 0)
    values.setdefault("calc_order", 100)
    values["income_expense_item"] = None
    if "payee" not in values:
        from beeone_app.tests.factories.counterparties import make_counterparty

        values["payee"] = make_counterparty().name
    return _kind(earning_class="deduction", calc_method=method, **values)


class TestZar062AccrualDeductionsTable(HiveFirmTestCase):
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
        self.salary = _kind(calc_method="salary")
        self.bonus = _kind()
        self.manual = _deduction_kind("manual")

    # ---------------------------------------------------------------- helpers
    def _worker(self):
        from beeone_app.tests.factories.payroll import make_employee, make_employee_history

        employee = make_employee(organization=self.organization, hire_date="2026-01-01").name
        make_employee_history(employee=employee, period="2026-01-01", is_working=1, employment_type="main")
        return employee

    def _title(self, doctype, name):
        return frappe.db.get_value(doctype, name, "title")

    def _plan(self, kind, employee=None, period="2026-03-01", **values):
        from beeone_app.tests.factories.payroll import make_planned_earnings

        return make_planned_earnings(
            employee=employee or self.employee, earning_kind=kind, period=period, **values
        )

    def _accrual(self, amount=20000, kind=None, employee=None, analytics=None):
        return {
            "employee": employee or self.employee,
            "earning_kind": kind or self.salary,
            "amount": amount,
            **(analytics or _analytics()),
        }

    def _deduction(self, kind=None, **values):
        row = {
            "employee": self.employee,
            "earning_kind": kind or self.manual,
            "base_amount": 0,
            "rate_percent": 0,
            "amount": 100,
        }
        row.update(values)
        return row

    def _values(self, accruals=None, deductions=None):
        return {
            "doctype": DOCTYPE,
            "organization": self.organization,
            "pay_period": "2026-03-01",
            "posting_date": "2026-03-31",
            "accruals": accruals if accruals is not None else [self._accrual()],
            "deductions": deductions if deductions is not None else [self._deduction()],
        }

    def _save(self, accruals=None, deductions=None):
        doc = frappe.get_doc(self._values(accruals, deductions))
        doc.insert(ignore_permissions=True)
        return doc

    def _unsaved(self, deductions=None, accruals=None):
        doc = form_helpers.new(
            DOCTYPE, organization=self.organization, pay_period="2026-03-01", posting_date="2026-03-31"
        )
        for row in accruals if accruals is not None else [self._accrual()]:
            doc.append("accruals", row)
        for row in deductions or []:
            doc.append("deductions", row)
        return doc

    def assertRejected(self, fn, text=None):
        with self.assertRaises(frappe.ValidationError) as ctx:
            fn()
        if text:
            self.assertIn(text, str(ctx.exception))

    def _allowed(self, doc, field, doctype):
        filters = api.choice_filters(doc, f"deductions.{field}", None)
        return set(frappe.get_all(doctype, filters=filters, pluck="name", limit_page_length=0))

    def _row(self, doc, index=0):
        return doc.deductions[index]

    def _money(self, value):
        return D(str(frappe.utils.flt(value, 2)))

    # ---------------------------------------------------------------- employee, kind
    def test_idx_is_sequential(self):
        other = _deduction_kind("manual")
        doc = self._save(deductions=[self._deduction(), self._deduction(kind=other)])
        self.assertEqual([row.idx for row in doc.deductions], [1, 2])

    def test_employee_must_be_in_accruals(self):
        other = self._worker()
        title = self._title("Employee", other)
        self.assertRejected(
            lambda: self._save(deductions=[self._deduction(employee=other)]),
            f"Співробітника „{title}“ немає в нарахуваннях (рядок 1)",
        )

    def test_employee_choice_from_accruals(self):
        other = self._worker()
        allowed = self._allowed(self._unsaved(), "employee", "Employee")
        self.assertIn(self.employee, allowed)
        self.assertNotIn(other, allowed)

    def test_kind_must_be_deduction(self):
        title = self._title(KIND, self.salary)
        self.assertRejected(
            lambda: self._save(deductions=[self._deduction(kind=self.salary)]), f"Вид „{title}“ не є утриманням"
        )

    def test_kind_choice_only_deduction_class(self):
        allowed = self._allowed(self._unsaved(), "earning_kind", KIND)
        self.assertIn(self.manual, allowed)
        self.assertIn("pit", allowed)
        self.assertNotIn(self.salary, allowed)
        self.assertNotIn(frappe.db.get_value(KIND, {"code": "ssc"}, "name"), allowed)

    def test_duplicate_pair_rejected(self):
        title, employee_title = self._title(KIND, self.manual), self._title("Employee", self.employee)
        self.assertRejected(
            lambda: self._save(deductions=[self._deduction(), self._deduction(amount=50)]),
            f"Утримання „{title}“ співробітника „{employee_title}“ повторюється (рядок 2)",
        )

    def test_same_kind_of_other_employee_accepted(self):
        other = self._worker()
        doc = self._save(
            accruals=[self._accrual(), self._accrual(employee=other)],
            deductions=[self._deduction(), self._deduction(employee=other)],
        )
        self.assertEqual(len(doc.deductions), 2)

    # ---------------------------------------------------------------- reactions by the calculation method
    def _percent_kind(self, base_kind=None):
        return _deduction_kind("percent_of_base", base_kinds=[{"base_kind": base_kind or self.salary}])

    def test_percent_of_base_deduction(self):
        union = self._percent_kind()
        self._plan(union, percent=1, amount=0)
        doc = self._unsaved([self._deduction(kind=union, amount=0)], [self._accrual(20000), self._accrual(5000, self.bonus)])
        form_helpers.change_row(doc, "deductions", 0, "earning_kind", union)
        row = self._row(doc)
        self.assertEqual(self._money(row.base_amount), D("20000.00"))
        self.assertEqual(D(str(row.rate_percent)), D("1"))
        self.assertEqual(self._money(row.amount), D("200.00"))
        self.assertTrue(frappe.db.get_value(KIND, union, "payee"))

    def test_percent_of_base_sums_only_base_kinds_of_the_employee(self):
        other = self._worker()
        union = self._percent_kind()
        self._plan(union, percent=2, amount=0)
        doc = self._unsaved(
            [self._deduction(kind=union, amount=0)],
            [self._accrual(10000), self._accrual(4000), self._accrual(3000, self.bonus), self._accrual(7000, employee=other)],
        )
        form_helpers.change_row(doc, "deductions", 0, "employee", self.employee)
        row = self._row(doc)
        self.assertEqual(self._money(row.base_amount), D("14000.00"))
        self.assertEqual(self._money(row.amount), D("280.00"))

    def test_fixed_deduction_from_plan(self):
        alimony = _deduction_kind("fixed")
        self._plan(alimony, amount=1500)
        doc = self._unsaved([self._deduction(kind=alimony, amount=0)])
        form_helpers.change_row(doc, "deductions", 0, "earning_kind", alimony)
        self.assertEqual(self._money(self._row(doc).amount), D("1500.00"))

    def test_manual_deduction_zero_default(self):
        doc = self._unsaved([self._deduction(kind=self.manual, amount=777, base_amount=5, rate_percent=3)])
        form_helpers.change_row(doc, "deductions", 0, "earning_kind", self.manual)
        self.assertEqual(self._money(self._row(doc).amount), D("0.00"))

    def test_pit_filled_on_kind_change(self):
        doc = self._unsaved([self._deduction(kind="pit", amount=0)])
        form_helpers.change_row(doc, "deductions", 0, "earning_kind", "pit")
        row = self._row(doc)
        self.assertEqual(self._money(row.base_amount), D("20000.00"))
        self.assertEqual(D(str(row.rate_percent)), D("18"))
        self.assertEqual(self._money(row.amount), D("3600.00"))

    def test_military_levy_filled_on_kind_change(self):
        doc = self._unsaved([self._deduction(kind="military_levy", amount=0)])
        form_helpers.change_row(doc, "deductions", 0, "earning_kind", "military_levy")
        row = self._row(doc)
        self.assertEqual(self._money(row.base_amount), D("20000.00"))
        self.assertEqual(D(str(row.rate_percent)), D("5"))
        self.assertEqual(self._money(row.amount), D("1000.00"))

    # ---------------------------------------------------------------- ranges
    def test_base_negative_rejected(self):
        self.assertRejected(
            lambda: self._save(deductions=[self._deduction(base_amount=-0.01)]), "База/ставка поза діапазоном (рядок 1)"
        )

    def test_rate_above_100_rejected(self):
        self.assertRejected(
            lambda: self._save(deductions=[self._deduction(rate_percent=101)]), "База/ставка поза діапазоном (рядок 1)"
        )

    def test_rate_negative_rejected(self):
        self.assertRejected(
            lambda: self._save(deductions=[self._deduction(rate_percent=-1)]), "База/ставка поза діапазоном (рядок 1)"
        )

    def test_range_message_names_the_row(self):
        other = _deduction_kind("manual")
        self.assertRejected(
            lambda: self._save(deductions=[self._deduction(), self._deduction(kind=other, rate_percent=150)]),
            "База/ставка поза діапазоном (рядок 2)",
        )

    def test_range_bounds_accepted(self):
        other = _deduction_kind("manual")
        doc = self._save(
            deductions=[self._deduction(rate_percent=100, base_amount=0), self._deduction(kind=other, rate_percent=0)]
        )
        self.assertEqual(len(doc.deductions), 2)

    def test_change_of_base_recalculates_amount(self):
        union = self._percent_kind()
        doc = self._unsaved([self._deduction(kind=union, base_amount=20000, rate_percent=5, amount=1000)])
        form_helpers.change_row(doc, "deductions", 0, "base_amount", 10000)
        self.assertEqual(self._money(self._row(doc).amount), D("500.00"))

    # ---------------------------------------------------------------- rights
    def _as(self, roles):
        from beeone_app.tests.factories.company import make_user

        previous = frappe.session.user
        self.addCleanup(frappe.set_user, previous)
        frappe.set_user("Administrator")
        frappe.set_user(make_user(roles=list(roles)).name)

    def _change_amount(self, name, value):
        loaded = frappe.get_doc(DOCTYPE, name)
        loaded.deductions[0].amount = value
        loaded.save()

    def _stored(self, row):
        return float(frappe.db.get_value(DEDUCTION, row, "amount"))

    def test_pit_amount_edit_requires_right(self):
        doc = self._save(deductions=[self._deduction(kind="pit", base_amount=20000, rate_percent=18, amount=3600)])
        row = doc.deductions[0].name
        self._as([ACCOUNTANT, VIEW_RIGHT])
        with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
            self._change_amount(doc.name, 3000)
        self.assertEqual(self._stored(row), 3600.0)
        self._as([ACCOUNTANT, VIEW_RIGHT, EDIT_DEDUCTIONS_RIGHT])
        self._change_amount(doc.name, 3000)
        self.assertEqual(self._stored(row), 3000.0)

    def test_military_levy_amount_edit_requires_right(self):
        doc = self._save(
            deductions=[self._deduction(kind="military_levy", base_amount=20000, rate_percent=5, amount=1000)]
        )
        row = doc.deductions[0].name
        self._as([ACCOUNTANT, VIEW_RIGHT])
        with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
            self._change_amount(doc.name, 900)
        self.assertEqual(self._stored(row), 1000.0)

    def test_other_deduction_amount_edit_is_free(self):
        doc = self._save(deductions=[self._deduction(amount=100)])
        row = doc.deductions[0].name
        self._as([ACCOUNTANT, VIEW_RIGHT])
        self._change_amount(doc.name, 250)
        self.assertEqual(self._stored(row), 250.0)

    def test_amounts_hidden_without_view_salary_right(self):
        doc = self._save()
        meta = frappe.get_meta(DOCTYPE)
        for fieldname in ("base_amount", "rate_percent", "amount"):
            level = int(frappe.get_meta(DEDUCTION).get_field(fieldname).permlevel or 0)
            self.assertGreater(level, 0, f"the column «{fieldname}» is closed by a permission level")
        level = int(frappe.get_meta(DEDUCTION).get_field("amount").permlevel or 0)
        self._as([ACCOUNTANT])
        self.assertNotIn(level, meta.get_permlevel_access("read"))
        loaded = frappe.get_doc(DOCTYPE, doc.name)
        loaded.apply_fieldlevel_read_permissions()
        self.assertFalse(loaded.deductions[0].get("amount"))
        self._as([ACCOUNTANT, VIEW_RIGHT])
        self.assertIn(level, meta.get_permlevel_access("read"))
        loaded = frappe.get_doc(DOCTYPE, doc.name)
        loaded.apply_fieldlevel_read_permissions()
        self.assertEqual(float(loaded.deductions[0].amount), 100.0)

    # ---------------------------------------------------------------- visibility
    def _form(self):
        from beeone_app.payroll.doctype.payroll_accrual import payroll_accrual_form

        return payroll_accrual_form

    def test_rate_hidden_for_fixed_kind(self):
        fixed = _deduction_kind("fixed")
        doc = self._unsaved([self._deduction(kind=fixed)])
        self.assertNotIn("rate", self._form().visible_deduction_fields(doc, self._row(doc)))

    def test_rate_hidden_for_manual_kind(self):
        doc = self._unsaved([self._deduction(kind=self.manual)])
        self.assertNotIn("rate", self._form().visible_deduction_fields(doc, self._row(doc)))

    def test_rate_visible_for_rate_methods(self):
        for kind in ("pit", "military_levy", self._percent_kind()):
            with self.subTest(kind=kind):
                doc = self._unsaved([self._deduction(kind=kind)])
                self.assertIn("rate", self._form().visible_deduction_fields(doc, self._row(doc)))

    # ---------------------------------------------------------------- planned_deductions
    def _planned(self):
        from beeone_app.payroll.calc import other_deductions

        return other_deductions.planned_deductions

    def test_planned_deductions_listed(self):
        fixed, percent = _deduction_kind("fixed"), self._percent_kind()
        inactive = _deduction_kind("fixed")
        later = _deduction_kind("fixed")
        self._plan(fixed, amount=1500)
        self._plan(percent, percent=1, amount=0)
        self._plan(inactive, amount=100, period="2026-01-01")
        self._plan(inactive, amount=0, is_active=0, period="2026-02-01")
        self._plan(later, amount=300, period="2026-04-01")
        self._plan(self.salary, amount=20000)
        rows = self._planned()(self.employee, "2026-03-31")
        self.assertEqual({row["earning_kind"] for row in rows}, {fixed, percent})
        by_kind = {row["earning_kind"]: row for row in rows}
        self.assertEqual(by_kind[fixed]["calc_method"], "fixed")
        self.assertEqual(D(str(by_kind[fixed]["amount"])), D("1500"))
        self.assertEqual(by_kind[percent]["calc_method"], "percent_of_base")
        self.assertEqual(D(str(by_kind[percent]["percent"])), D("1"))

    def test_planned_deductions_of_other_employee_not_listed(self):
        other = self._worker()
        fixed = _deduction_kind("fixed")
        self._plan(fixed, employee=other, amount=700)
        self.assertEqual(self._planned()(self.employee, "2026-03-31"), [])

    # ---------------------------------------------------------------- totals
    def test_totals_updated_on_amount_change(self):
        other = _deduction_kind("manual")
        doc = self._unsaved([self._deduction(amount=100), self._deduction(kind=other, amount=200)])
        form_helpers.change_row(doc, "deductions", 0, "amount", 1500)
        self.assertEqual(self._money(doc.total_withheld), D("1700.00"))
        self.assertEqual(self._money(doc.total_net), D("18300.00"))
        totals = {row.employee: row for row in doc.employee_totals}
        self.assertEqual(self._money(totals[self.employee].accrued), D("20000.00"))
        self.assertEqual(self._money(totals[self.employee].withheld), D("1700.00"))
        self.assertEqual(self._money(totals[self.employee].net_pay), D("18300.00"))
