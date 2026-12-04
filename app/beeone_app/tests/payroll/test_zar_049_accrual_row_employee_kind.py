# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""ZAR-049: Payroll Accrual — table «Нарахування»: employee, earning kind, expense analytics.

Source of truth: docs/зарплата/нарахування-зарплати.md (Поведінка полів › ТЧ «Нарахування» › №, Співробітник,
Вид нарахування, Підрозділ витрат, Напрям діяльності / Стаття витрат).

Contract fixed by the tests (the docs are silent on the interface; Developer builds on it):
- the choices are registered with ``@choice("Payroll Accrual", "accruals.<field>")`` and are read through
  ``beeone_app.core.api.choice_filters(doc, "accruals.<field>")`` (the filters are applied with ``frappe.get_all``
  on the target DocType, the way ZAR-035 does it); the handler must work with ``row=None``;
- the reactions to the change of a column are ``@on_change("Payroll Accrual", "accruals.<field>")`` handlers,
  driven by ``beeone_app.tests.forms.change_row``;
- the service flag of the document is ``needs_recalc`` (a Check field of the header, not edited by the user): it is
  set by the change of ``employee`` (deductions and contributions of the employee need recalculation, D1) and by the
  change of ``department``, ``business_line``, ``income_expense_item`` (contributions are to be redistributed, A8 —
  ZAR-061, the redistribution itself is not checked here);
- ``payroll_accrual_form.visible_row_fields(doc, row)`` returns the set of visible columns among
  ``{"qty", "rate"}`` for the method of the kind of the row (as ``planned_earnings_form.visible_fields`` of ZAR-035);
- the server checks run on save and name the row by its number: «… (рядок {n})»; employees, kinds and
  units are named by their title (the employee — by its title «Іваненко П. О. (000000001)»).

Deferred without stubs (the objects they need do not exist yet):
- the business line from ``default_business_line``: BeeOne Settings has no such field yet (KOM-107, see
  test_kom_010_settings_structure.test_no_foreign_link_fields_yet) — the third part of
  test_employee_fills_analytics_from_hr_and_defaults;
- recalculation of ``qty`` and ``amount`` by the method of the kind (А2–А4: ZAR-050, ZAR-052…ZAR-056);
- the redistribution of the rows of contributions (А8, ZAR-061): only the flag is checked;
- the hidden/visible state of ``department`` (more than one unit) and ``business_line``: there is no form-metadata
  API for it (as in ZAR-048); the РНОКПП check of the employee belongs to the posting checks.
"""

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.core import api
from beeone_app.tests import forms as form_helpers
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Payroll Accrual"
KIND = "Earning Deduction Kind"
EMPLOYEE = "Employee"
ACCOUNTANT = "Бухгалтер із зарплати"
HR = "Кадровик"


def _kind_by_code(code):
    name = frappe.db.get_value(KIND, {"code": code}, "name")
    if not name:
        raise AssertionError(f"Predefined earning kind '{code}' is missing")
    return name


def _unit(unit_type="department"):
    from beeone_app.tests.factories.company import make_business_unit

    return make_business_unit(unit_type=unit_type)


def _worker(organization, hire="2026-01-01", dismissal=None, department=None):
    """An employee of the organization hired on ``hire`` (dismissed on ``dismissal``), recorded in Employee History."""
    from beeone_app.tests.factories.payroll import make_employee, make_employee_history

    data = {"organization": organization, "hire_date": hire}
    if dismissal:
        data["dismissal_date"] = dismissal
    employee = make_employee(**data).name
    history = {"employee": employee, "period": hire, "is_working": 1}
    if department:
        history["department"] = department
    make_employee_history(**history)
    if dismissal:
        make_employee_history(employee=employee, period=dismissal, is_working=0)
    return employee


def _title(doctype, name):
    return frappe.db.get_value(doctype, name, "title")


def _doc(organization, rows=None, **values):
    """An unsaved Payroll Accrual of March 2026 with the given rows (dicts) in «accruals»."""
    doc = form_helpers.new(
        DOCTYPE, organization=organization, pay_period="2026-03-01", posting_date="2026-03-31", **values
    )
    for row in rows or []:
        doc.append("accruals", row)
    return doc


def _analytics():
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

    return {
        "department": _unit().name,
        "business_line": make_business_line().name,
        "income_expense_item": make_income_expense_item().name,
    }


def _row(employee, kind, **values):
    row = {"employee": employee, "earning_kind": kind, "amount": 100, **_analytics()}
    row.update(values)
    return row


def _save(organization, rows):
    doc = frappe.get_doc(
        {
            "doctype": DOCTYPE,
            "organization": organization,
            "pay_period": "2026-03-01",
            "posting_date": "2026-03-31",
            "accruals": rows,
        }
    )
    doc.insert(ignore_permissions=True)
    return doc


class TestZar049AccrualRowEmployeeKind(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.addCleanup(setattr, frappe.local, "lang", previous_lang)
        self.addCleanup(clear_settings_cache)
        from beeone_app.tests.factories.company import make_currency, make_beeone_settings, make_organization
        from beeone_app.company.settings import get_setting

        # the accrual is available only with the option «Зарплата і персонал» (KOM-100)
        values = {"accounting_start_date": "2026-01-01", "use_payroll": 1}
        if not get_setting("accounting_currency"):
            values["accounting_currency"] = make_currency("UAH").name
        make_beeone_settings(**values)
        self.organization = make_organization().name
        self.kind = self._salary_kind()

    def _salary_kind(self):
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        return make_earning_deduction_kind(calc_method="salary").name

    def set_option(self, name, value):
        frappe.db.set_single_value("BeeOne Settings", name, value)
        clear_settings_cache()

    def assertRejected(self, fn, text=None):
        with self.assertRaises(frappe.ValidationError) as ctx:
            fn()
        if text:
            self.assertIn(text, str(ctx.exception))
        return ctx.exception

    def _allowed(self, doc, field, doctype, row_name=None):
        filters = api.choice_filters(doc, f"accruals.{field}", row_name)
        return set(frappe.get_all(doctype, filters=filters, pluck="name", limit_page_length=0))

    def _planned(self, employee, kind, period, amount, **analytics):
        from beeone_app.tests.factories.payroll import make_planned_earnings

        return make_planned_earnings(employee=employee, earning_kind=kind, period=period, amount=amount, **analytics)

    # ---------------------------------------------------------------- idx
    def test_idx_is_sequential(self):
        employee = _worker(self.organization)
        doc = _save(self.organization, [_row(employee, self.kind), _row(employee, self.kind)])
        self.assertEqual([row.idx for row in doc.accruals], [1, 2])

    # ---------------------------------------------------------------- employee choice
    def test_employee_choice_working_in_period(self):
        working = _worker(self.organization)
        dismissed_before = _worker(self.organization, hire="2026-01-01", dismissal="2026-02-15")
        hired_later = _worker(self.organization, hire="2026-04-10")
        from beeone_app.tests.factories.company import make_organization

        foreign = _worker(make_organization().name)
        allowed = self._allowed(_doc(self.organization), "employee", EMPLOYEE)
        self.assertIn(working, allowed)
        self.assertNotIn(dismissed_before, allowed)
        self.assertNotIn(hired_later, allowed)
        self.assertNotIn(foreign, allowed)

    def test_employee_not_working_rejected(self):
        employee = _worker(self.organization, hire="2026-01-01", dismissal="2026-02-15")
        text = f"Співробітник „{_title(EMPLOYEE, employee)}“ (рядок 1) не працював у 03.2026"
        self.assertRejected(lambda: _save(self.organization, [_row(employee, self.kind)]), text)

    def test_employee_partially_working_ok(self):
        employee = _worker(self.organization, hire="2026-03-20")
        doc = _save(self.organization, [_row(employee, self.kind)])
        self.assertTrue(doc.name)
        self.assertIn(employee, self._allowed(_doc(self.organization), "employee", EMPLOYEE))

    def test_employee_of_other_organization_rejected(self):
        from beeone_app.tests.factories.company import make_organization

        employee = _worker(make_organization().name)
        self.assertRejected(
            lambda: _save(self.organization, [_row(employee, self.kind)]),
            f"Співробітник „{_title(EMPLOYEE, employee)}“ (рядок 1) не працював у 03.2026",
        )

    # ---------------------------------------------------------------- employee change: analytics, rate
    def test_employee_fills_analytics_from_plan(self):
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

        employee = _worker(self.organization)
        d1, d2 = _unit(), _unit()
        l1, s1 = make_business_line(), make_income_expense_item()
        self._planned(
            employee, self.kind, "2026-01-01", 20000,
            cost_department=d2.name, business_line=l1.name, income_expense_item=s1.name,
        )
        doc = _doc(self.organization, [{"earning_kind": self.kind}])
        form_helpers.change_row(doc, "accruals", 0, "employee", employee)
        row = doc.accruals[0]
        self.assertEqual(row.department, d2.name)
        self.assertEqual(row.business_line, l1.name)
        self.assertEqual(row.income_expense_item, s1.name)
        self.assertNotEqual(row.department, d1.name)

    def test_employee_fills_analytics_from_hr_and_defaults(self):
        """No plan: the unit from the HR data on 2026-03-31 and the item of the kind (business line: deferred)."""
        from beeone_app.tests.factories.payroll import make_employee_history

        d_old, d_march, d_april = _unit(), _unit(), _unit()
        employee = _worker(self.organization, hire="2026-01-01", department=d_old.name)
        make_employee_history(employee=employee, period="2026-03-15", is_working=1, department=d_march.name)
        make_employee_history(employee=employee, period="2026-04-10", is_working=1, department=d_april.name)
        doc = _doc(self.organization, [{"earning_kind": self.kind}])
        form_helpers.change_row(doc, "accruals", 0, "employee", employee)
        row = doc.accruals[0]
        self.assertEqual(row.department, d_march.name)
        self.assertEqual(row.income_expense_item, frappe.db.get_value(KIND, self.kind, "income_expense_item"))

    def test_employee_fills_rate_from_plan(self):
        employee = _worker(self.organization)
        self._planned(employee, self.kind, "2026-01-01", 15000)
        self._planned(employee, self.kind, "2026-03-10", 20000)
        self._planned(employee, self.kind, "2026-04-01", 30000)
        doc = _doc(self.organization, [{"earning_kind": self.kind}])
        form_helpers.change_row(doc, "accruals", 0, "employee", employee)
        self.assertEqual(float(doc.accruals[0].rate), 20000)

    def test_employee_change_marks_recalc(self):
        employee = _worker(self.organization)
        doc = _doc(self.organization, [{"earning_kind": self.kind}])
        self.assertFalse(doc.get("needs_recalc"))
        form_helpers.change_row(doc, "accruals", 0, "employee", employee)
        self.assertTrue(doc.get("needs_recalc"))

    def test_needs_recalc_is_service_field(self):
        field = frappe.get_meta(DOCTYPE).get_field("needs_recalc")
        self.assertIsNotNone(field)
        self.assertEqual(field.fieldtype, "Check")
        self.assertTrue(field.read_only or field.hidden)

    # ---------------------------------------------------------------- earning kind
    def test_kind_choice_only_accruals(self):
        doc = _doc(self.organization)
        allowed = self._allowed(doc, "earning_kind", KIND)
        self.assertIn(self.kind, allowed)
        self.assertIn(_kind_by_code("salary"), allowed)
        self.assertNotIn(_kind_by_code("pit"), allowed)

    def test_kind_marked_for_deletion_not_offered(self):
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        marked = make_earning_deduction_kind(calc_method="salary", deletion_mark=1).name
        self.assertNotIn(marked, self._allowed(_doc(self.organization), "earning_kind", KIND))

    def test_kind_deduction_rejected_text(self):
        employee = _worker(self.organization)
        pit = _kind_by_code("pit")
        self.assertRejected(
            lambda: _save(self.organization, [_row(employee, pit)]),
            f"Вид „{_title(KIND, pit)}“ (рядок 1) не є нарахуванням",
        )

    def test_kind_hourly_requires_option(self):
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        self.set_option("use_time_tracking", 1)  # the kind itself needs the option to be saved
        hourly = make_earning_deduction_kind(calc_method="hourly").name
        doc = _doc(self.organization)
        self.set_option("use_time_tracking", 0)
        self.assertNotIn(hourly, self._allowed(doc, "earning_kind", KIND))
        self.set_option("use_time_tracking", 1)
        self.assertIn(hourly, self._allowed(doc, "earning_kind", KIND))

    def test_kind_piecework_requires_option(self):
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        self.set_option("use_piecework", 1)  # the kind itself needs the option to be saved
        piecework = make_earning_deduction_kind(calc_method="piecework").name
        doc = _doc(self.organization)
        self.set_option("use_piecework", 0)
        self.assertNotIn(piecework, self._allowed(doc, "earning_kind", KIND))
        self.set_option("use_piecework", 1)
        self.assertIn(piecework, self._allowed(doc, "earning_kind", KIND))

    def test_kind_change_resets_fields_by_method(self):
        salary, bonus = _kind_by_code("salary"), _kind_by_code("bonus")
        form = self._form()
        doc = _doc(self.organization, [{"earning_kind": salary, "rate": 20000, "qty": 160, "amount": 20000}])
        form_helpers.change_row(doc, "accruals", 0, "earning_kind", salary)
        visible = form.visible_row_fields(doc, doc.accruals[0])
        self.assertIn("rate", visible)
        self.assertIn("qty", visible)
        doc.accruals[0].earning_kind = bonus
        form_helpers.change_row(doc, "accruals", 0, "earning_kind", bonus)
        row = doc.accruals[0]
        self.assertFalse(row.rate, "the rate does not match the manual method: cleared")
        self.assertFalse(row.qty, "the quantity does not match the manual method: cleared")
        self.assertNotIn("qty", form.visible_row_fields(doc, row))

    def test_kind_fixed_hides_qty(self):
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        fixed = make_earning_deduction_kind(calc_method="fixed").name
        doc = _doc(self.organization, [{"earning_kind": fixed, "qty": 5, "amount": 300}])
        form_helpers.change_row(doc, "accruals", 0, "earning_kind", fixed)
        self.assertNotIn("qty", self._form().visible_row_fields(doc, doc.accruals[0]))
        self.assertFalse(doc.accruals[0].qty)

    def test_kind_change_sets_item_of_kind(self):
        from beeone_app.tests.factories.finance import make_income_expense_item
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        item = make_income_expense_item().name
        kind = make_earning_deduction_kind(calc_method="fixed", income_expense_item=item).name
        employee = _worker(self.organization)
        doc = _doc(self.organization, [{"employee": employee, "earning_kind": kind}])
        form_helpers.change_row(doc, "accruals", 0, "earning_kind", kind)
        self.assertEqual(doc.accruals[0].income_expense_item, item)

    def _form(self):
        from beeone_app.payroll.doctype.payroll_accrual import payroll_accrual_form

        return payroll_accrual_form

    # ---------------------------------------------------------------- department
    def test_department_choice_only_departments(self):
        department, warehouse = _unit(), _unit("warehouse")
        allowed = self._allowed(_doc(self.organization), "department", "Business Unit")
        self.assertIn(department.name, allowed)
        self.assertNotIn(warehouse.name, allowed)

    def test_department_must_be_department(self):
        employee = _worker(self.organization)
        warehouse = _unit("warehouse")
        self.assertRejected(
            lambda: _save(self.organization, [_row(employee, self.kind, department=warehouse.name)]),
            f"Структурна одиниця „{warehouse.title}“ не є підрозділом (рядок 1)",
        )

    def test_department_change_triggers_contributions_redistribution_flag(self):
        employee = _worker(self.organization)
        doc = _doc(self.organization, [_row(employee, self.kind)])
        doc.needs_recalc = 0
        new_department = _unit().name
        doc.accruals[0].department = new_department
        form_helpers.change_row(doc, "accruals", 0, "department", new_department)
        self.assertTrue(doc.get("needs_recalc"))

    def test_business_line_and_item_change_trigger_redistribution_flag(self):
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

        employee = _worker(self.organization)
        for column, value in (
            ("business_line", make_business_line().name),
            ("income_expense_item", make_income_expense_item().name),
        ):
            with self.subTest(column=column):
                doc = _doc(self.organization, [_row(employee, self.kind)])
                doc.needs_recalc = 0
                setattr(doc.accruals[0], column, value)
                form_helpers.change_row(doc, "accruals", 0, column, value)
                self.assertTrue(doc.get("needs_recalc"))

    # ---------------------------------------------------------------- expense item
    def test_item_choice_only_expense(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        expense = make_income_expense_item().name
        income = make_income_expense_item(item_kind="income", expense_class=None, expense_element=None).name
        allowed = self._allowed(_doc(self.organization), "income_expense_item", "Income Expense Item")
        self.assertIn(expense, allowed)
        self.assertNotIn(income, allowed)

    def test_item_must_be_expense(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        employee = _worker(self.organization)
        income = make_income_expense_item(
            title=f"Виручка {frappe.generate_hash(length=6)}", item_kind="income", expense_class=None, expense_element=None
        )
        self.assertRejected(
            lambda: _save(self.organization, [_row(employee, self.kind, income_expense_item=income.name)]),
            f"Стаття „{income.title}“ (рядок 1) не є статтею витрат",
        )

    def test_item_marked_for_deletion_rejected(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        employee = _worker(self.organization)
        marked = make_income_expense_item(deletion_mark=1).name
        self.assertRejected(
            lambda: _save(self.organization, [_row(employee, self.kind, income_expense_item=marked)]),
            "позначено на видалення",
        )

    # ---------------------------------------------------------------- required
    def test_analytics_required(self):
        employee = _worker(self.organization)
        for column, label in (
            ("department", "Підрозділ витрат"),
            ("business_line", "Напрям діяльності"),
            ("income_expense_item", "Стаття витрат"),
        ):
            with self.subTest(column=column):
                self.assertRejected(
                    lambda: _save(self.organization, [_row(employee, self.kind, **{column: None})]),
                    f"Не заповнено поле „{label}“ (рядок 1)",
                )

    # ---------------------------------------------------------------- roles (real actions)
    def test_accountant_saves_valid_row(self):
        employee = _worker(self.organization)
        rows = [_row(employee, self.kind)]
        with self.as_user([ACCOUNTANT]):
            doc = frappe.get_doc(
                {
                    "doctype": DOCTYPE,
                    "organization": self.organization,
                    "pay_period": "2026-03-01",
                    "posting_date": "2026-03-31",
                    "accruals": rows,
                }
            ).insert()
            self.assertTrue(doc.name)

    def test_accountant_bad_employee_rejected(self):
        employee = _worker(self.organization, dismissal="2026-02-15")
        rows = [_row(employee, self.kind)]
        with self.as_user([ACCOUNTANT]):
            self.assertRejected(
                lambda: frappe.get_doc(
                    {
                        "doctype": DOCTYPE,
                        "organization": self.organization,
                        "pay_period": "2026-03-01",
                        "posting_date": "2026-03-31",
                        "accruals": rows,
                    }
                ).insert(),
                "не працював у 03.2026",
            )

    def test_hr_cannot_create(self):
        employee = _worker(self.organization)
        rows = [_row(employee, self.kind)]
        with self.as_user([HR]):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(
                    {
                        "doctype": DOCTYPE,
                        "organization": self.organization,
                        "pay_period": "2026-03-01",
                        "posting_date": "2026-03-31",
                        "accruals": rows,
                    }
                ).insert()
