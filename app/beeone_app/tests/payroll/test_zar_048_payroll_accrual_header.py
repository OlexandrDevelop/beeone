# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""ZAR-048: Payroll Accrual (Нарахування зарплати) — header behaviour.

Source of truth: docs/зарплата/нарахування-зарплати.md (Поведінка полів › Шапка: Номер, Дата, Організація, Місяць
нарахування, Підрозділ, Відповідальний/Автор/Коментар, Підсумки), docs/зарплата/нарахування-зарплати.md (Права).

Choices fixed by the tests (the docs are silent or ambiguous):
- a confirmation («Таблиці будуть очищені») is asked only when a table has rows; with empty tables the change goes
  through silently. The test answers it with the key the exception carries, the text is checked;
- «закритий місяць» is a Period Lock of the organization whose lock date is not before the last day of the month;
  the rejected save carries «Місяць {мм.рррр} закрито»;
- the read-only month after the first save is enforced by the server: saving a changed ``pay_period`` is rejected;
- «співробітники організації, діючі на дату» — employees of the document organization that are not dismissed
  before ``posting_date``; the server rejects a ``responsible`` outside of it;
- the message about the type of ``department`` names the unit by its title or its code.

Deferred without stubs (the objects they need do not exist yet):
- the timesheet (Табель) document: the month, the organization, the department and the end-of-month date «на підставі
  табеля» (test_posting_date_default_end_of_month_on_basis);
- the unit has no organization (Business Unit has no such field), so «department очищується, якщо не належить»
  cannot be checked; the clearing of the tables on the change of the organization is;
- the refill of the tables by А1 after the change of the month/department (ZAR-051): only the confirmation is checked;
- the hidden/visible state of ``organization`` (use_multiple_organizations) and ``department`` (more than one unit):
  there is no form-metadata API for it (test_organization_hidden_in_single_org_mode);
- the totals calculation itself (ZAR-064): only the rule «the values of the form are ignored» is checked;
- the uniqueness of the number per organization and year is covered by ZAR-047.
"""

import frappe

from beeone_app.core import api
from beeone_app.core.choice import choice_filters  # noqa: F401  (the choice registry must be importable)
from beeone_app.core.forms import NeedConfirmation
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.forms import change, copy, new

DOCTYPE = "Payroll Accrual"
ACCOUNTANT = "Бухгалтер із зарплати"
HR = "Кадровик"

CLEAR_TEXT = "Таблиці будуть очищені"
TOTALS = ("total_accrued", "total_withheld", "total_net", "total_ssc")


def _tag():
    from beeone_app.tests.factories import make_tag

    return make_tag()


def _settings(**values):
    """Set BeeOne Settings constants; the cache is cleared after the test."""
    from beeone_app.company.settings import get_setting
    from beeone_app.tests.factories.company import make_currency, make_beeone_settings

    if not get_setting("accounting_currency"):
        values.setdefault("accounting_currency", make_currency("UAH").name)
    make_beeone_settings(**values)


def _user_with_organization(roles=(ACCOUNTANT,)):
    """(user, organization): a new user whose User Default organization is a new organization."""
    from beeone_app.tests.factories.company import make_organization, make_user, make_user_default

    organization = make_organization().name
    user = make_user(roles=list(roles)).name
    make_user_default(user=user, organization=organization)
    return user, organization


def _confirmed(doc, fieldname, value):
    """Change a field and answer every confirmation the handlers ask; returns the asked texts."""
    asked, keys = [], []
    for _ in range(6):
        try:
            if keys:
                api.field_changed(doc, fieldname, confirmed=list(keys))
            else:
                change(doc, fieldname, value)
            return asked
        except NeedConfirmation as ex:
            asked.append(ex.text)
            keys.append(ex.key)
    raise AssertionError(f"the confirmations of {fieldname} do not end: {asked}")


def _with_row(doc):
    """Append one accrual row of a new employee of the document organization."""
    from beeone_app.tests.factories.payroll import add_accrual_row, make_earning_deduction_kind, make_employee

    employee = make_employee(organization=doc.organization)
    kind = make_earning_deduction_kind()
    add_accrual_row(doc, employee.name, kind.name, 100)
    return doc


def _draft(**values):
    """An unsaved document of the form (new with the on_create handlers) of March 2026 and a new organization."""
    from beeone_app.tests.factories.company import make_organization

    data = {"pay_period": "2026-03-01", "posting_date": "2026-03-31"}
    if "organization" not in values:
        data["organization"] = make_organization().name
    data.update(values)
    return new(DOCTYPE, **data)


class TestZar048PayrollAccrualHeader(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        previous_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.addCleanup(setattr, frappe.local, "lang", previous_lang)
        from beeone_app.company.settings import clear_settings_cache

        self.addCleanup(clear_settings_cache)
        # the accrual is available only with the option «Зарплата і персонал» (KOM-100)
        _settings(accounting_start_date="2026-01-01", use_payroll=1)

    def assertRejected(self, fn, text=None):
        with self.assertRaises(frappe.ValidationError) as ctx:
            fn()
        if text:
            self.assertIn(text, str(ctx.exception))
        return ctx.exception

    def _new_as(self, user, **values):
        """new() as `user`, the way the form opens."""
        previous = frappe.session.user
        frappe.set_user(user)
        try:
            return new(DOCTYPE, **values)
        finally:
            frappe.set_user(previous)

    # ------------------------------------------------------------ pay_period default
    def test_pay_period_default_before_15th(self):
        with self.on_date("2026-04-10"):
            doc = new(DOCTYPE)
        self.assertEqual(str(doc.pay_period), "2026-03-01")

    def test_pay_period_default_after_15th(self):
        with self.on_date("2026-04-16"):
            doc = new(DOCTYPE)
        self.assertEqual(str(doc.pay_period), "2026-04-01")

    def test_pay_period_on_15th(self):
        with self.on_date("2026-04-15"):
            doc = new(DOCTYPE)
        self.assertEqual(str(doc.pay_period), "2026-03-01")

    def test_pay_period_default_in_january_is_previous_december(self):
        with self.on_date("2026-01-05"):
            doc = new(DOCTYPE)
        self.assertEqual(str(doc.pay_period), "2025-12-01")

    # ------------------------------------------------------------ pay_period change
    def test_pay_period_normalized_and_posting_date_follows(self):
        doc = _draft()
        change(doc, "pay_period", "2026-02-17")
        self.assertEqual(str(doc.pay_period), "2026-02-01")
        self.assertEqual(str(doc.posting_date), "2026-02-28")

    def test_pay_period_change_keeps_custom_posting_date(self):
        doc = _draft(posting_date="2026-03-20")
        change(doc, "pay_period", "2026-02-01")
        self.assertEqual(str(doc.posting_date), "2026-03-20")

    def test_pay_period_change_clears_tables_with_confirmation(self):
        doc = _with_row(_draft())
        self.assertEqual(len(doc.accruals), 1)
        with self.assertRaises(NeedConfirmation) as ctx:
            change(doc, "pay_period", "2026-02-01")
        self.assertIn(CLEAR_TEXT, ctx.exception.text)
        asked = _confirmed(_with_row(_draft()), "pay_period", "2026-02-01")
        self.assertTrue(any(CLEAR_TEXT in text for text in asked), asked)
        confirmed = _with_row(_draft())
        _confirmed(confirmed, "pay_period", "2026-02-01")
        for table in ("accruals", "deductions", "contributions", "employee_totals"):
            self.assertEqual(len(confirmed.get(table) or []), 0, table)

    def test_pay_period_change_without_rows_needs_no_confirmation(self):
        doc = _draft()
        self.assertEqual(_confirmed(doc, "pay_period", "2026-02-01"), [])

    # ------------------------------------------------------------ pay_period checks
    def test_pay_period_not_after_next_month(self):
        organization = _draft().organization
        with self.on_date("2026-03-15"):
            self.assertRejected(
                lambda: frappe.get_doc(
                    {"doctype": DOCTYPE, "organization": organization, "pay_period": "2026-05-01",
                     "posting_date": "2026-05-31"}
                ).insert(ignore_permissions=True)
            )
            doc = frappe.get_doc(
                {"doctype": DOCTYPE, "organization": organization, "pay_period": "2026-04-01",
                 "posting_date": "2026-04-30"}
            ).insert(ignore_permissions=True)
        self.assertEqual(str(doc.pay_period), "2026-04-01")

    def test_pay_period_before_accounting_start(self):
        _settings(accounting_start_date="2026-03-01")
        organization = _draft().organization
        self.assertRejected(
            lambda: frappe.get_doc(
                {"doctype": DOCTYPE, "organization": organization, "pay_period": "2026-02-01",
                 "posting_date": "2026-02-28"}
            ).insert(ignore_permissions=True)
        )
        doc = frappe.get_doc(
            {"doctype": DOCTYPE, "organization": organization, "pay_period": "2026-03-01",
             "posting_date": "2026-03-31"}
        ).insert(ignore_permissions=True)
        self.assertTrue(doc.name)

    def test_pay_period_closed_month(self):
        from beeone_app.tests.factories.finance import make_period_lock

        organization = _draft().organization
        make_period_lock(organization=organization, lock_date="2026-02-28")
        self.assertRejected(
            lambda: frappe.get_doc(
                {"doctype": DOCTYPE, "organization": organization, "pay_period": "2026-02-01",
                 "posting_date": "2026-02-28"}
            ).insert(ignore_permissions=True),
            "Місяць 02.2026 закрито",
        )
        doc = frappe.get_doc(
            {"doctype": DOCTYPE, "organization": organization, "pay_period": "2026-03-01",
             "posting_date": "2026-03-31"}
        ).insert(ignore_permissions=True)
        self.assertTrue(doc.name)

    def test_pay_period_readonly_after_save(self):
        from beeone_app.tests.factories.payroll import make_payroll_accrual

        doc = make_payroll_accrual()
        doc.pay_period = "2026-02-01"
        self.assertRejected(lambda: doc.save(ignore_permissions=True))
        saved = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(str(saved.pay_period), "2026-03-01")

    # ------------------------------------------------------------ posting date
    def test_posting_date_default_is_today(self):
        with self.on_date("2026-04-10"):
            doc = new(DOCTYPE)
        self.assertEqual(str(doc.posting_date), "2026-04-10")
        self.assertTrue(doc.posting_time)

    # ------------------------------------------------------------ organization
    def test_organization_default_is_users(self):
        user, organization = _user_with_organization()
        doc = self._new_as(user)
        self.assertEqual(doc.organization, organization)
        self.assertFalse(doc.department)

    def test_organization_change_clears_tables_with_confirmation(self):
        from beeone_app.tests.factories.company import make_organization

        doc = _with_row(_draft())
        other = make_organization().name
        with self.assertRaises(NeedConfirmation) as ctx:
            change(doc, "organization", other)
        self.assertIn(CLEAR_TEXT, ctx.exception.text)
        confirmed = _with_row(_draft())
        _confirmed(confirmed, "organization", other)
        self.assertEqual(confirmed.organization, other)
        self.assertEqual(len(confirmed.accruals or []), 0)

    # ------------------------------------------------------------ department
    def test_department_default_empty(self):
        doc = new(DOCTYPE)
        self.assertFalse(doc.department)

    def test_department_choice_type(self):
        from beeone_app.tests.factories.company import make_business_unit
        from beeone_app.tests.factories.payroll import make_payroll_accrual

        store = make_business_unit(unit_type="warehouse", title=f"Склад Центральний {_tag()}")
        organization = _draft().organization
        error = self.assertRejected(lambda: make_payroll_accrual(organization=organization, department=store.name))
        text = str(error)
        self.assertIn("Структурна одиниця „", text)
        self.assertIn("не є підрозділом", text)
        self.assertTrue(f"„{store.title}“" in text or f"„{store.name}“" in text, text)
        department = make_business_unit(unit_type="department")
        doc = make_payroll_accrual(organization=organization, department=department.name)
        self.assertEqual(doc.department, department.name)

    def test_department_change_refills_with_confirm(self):
        from beeone_app.tests.factories.company import make_business_unit

        department = make_business_unit(unit_type="department").name
        doc = _with_row(_draft())
        with self.assertRaises(NeedConfirmation):
            change(doc, "department", department)
        empty = _draft()
        self.assertEqual(_confirmed(empty, "department", department), [])
        self.assertEqual(empty.department, department)

    # ------------------------------------------------------------ responsible
    def test_responsible_default_and_choice(self):
        from beeone_app.tests.factories.company import make_organization, make_user, make_user_default
        from beeone_app.tests.factories.payroll import make_employee, make_payroll_accrual

        organization = make_organization().name
        user = make_user(roles=[ACCOUNTANT]).name
        make_user_default(user=user, organization=organization)
        mine = make_employee(organization=organization, user=user)
        colleague = make_employee(organization=organization)
        stranger = make_employee(organization=make_organization().name)

        doc = self._new_as(user)
        self.assertEqual(doc.responsible, mine.name)
        self.assertFalse(doc.comment)

        saved = make_payroll_accrual(organization=organization, responsible=colleague.name)
        self.assertEqual(saved.responsible, colleague.name)
        self.assertRejected(lambda: make_payroll_accrual(organization=organization, responsible=stranger.name))

    def test_responsible_dismissed_before_date_rejected(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.payroll.employee_history import refresh_current_fields
        from beeone_app.tests.factories.payroll import make_employee_history, make_payroll_accrual, make_working_employee

        organization = make_organization().name
        # the dismissal date of the card comes from the personnel history (ZAR-011), not from the caller
        gone = make_working_employee(hire="2024-01-01", organization=organization)
        make_employee_history(employee=gone.name, period="2026-01-31", is_working=0, employment_type=gone.employment_type)
        refresh_current_fields(gone.name)
        self.assertEqual(str(frappe.db.get_value("Employee", gone.name, "dismissal_date")), "2026-01-31")
        self.assertRejected(lambda: make_payroll_accrual(organization=organization, responsible=gone.name))

    # ------------------------------------------------------------ number, author, copy
    def test_copy_new_number_owner_cleared(self):
        from beeone_app.tests.factories.payroll import make_payroll_accrual

        original = make_payroll_accrual()
        other = frappe.get_doc(
            {"doctype": "User", "email": f"owner-{_tag()}@example.test", "first_name": "Інший", "last_name": "Автор", "send_welcome_email": 0}
        ).insert(ignore_permissions=True)
        frappe.db.set_value(DOCTYPE, original.name, "owner", other.name)
        original = frappe.get_doc(DOCTYPE, original.name)

        duplicate = copy(original)
        self.assertFalse(duplicate.name)
        self.assertNotEqual(duplicate.owner, other.name)
        saved = duplicate.insert(ignore_permissions=True)
        self.assertNotEqual(saved.name, original.name)
        self.assertEqual(saved.owner, frappe.session.user)

    def test_owner_is_session_user_not_the_caller_value(self):
        user, organization = _user_with_organization()
        previous = frappe.session.user
        frappe.set_user(user)
        try:
            doc = frappe.get_doc(
                {"doctype": DOCTYPE, "organization": organization, "pay_period": "2026-03-01",
                 "posting_date": "2026-03-31", "owner": "Administrator"}
            ).insert()
        finally:
            frappe.set_user(previous)
        self.assertEqual(doc.owner, user)

    def test_hr_cannot_create(self):
        user, organization = _user_with_organization(roles=(HR,))
        previous = frappe.session.user
        frappe.set_user(user)
        try:
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(
                    {"doctype": DOCTYPE, "organization": organization, "pay_period": "2026-03-01",
                     "posting_date": "2026-03-31"}
                ).insert()
        finally:
            frappe.set_user(previous)

    # ------------------------------------------------------------ totals
    def test_totals_ignored_from_form(self):
        from beeone_app.tests.factories.payroll import make_payroll_accrual

        values = {name: 999 for name in TOTALS}
        doc = make_payroll_accrual(**values)
        saved = frappe.get_doc(DOCTYPE, doc.name)
        for name in TOTALS:
            self.assertEqual(float(saved.get(name) or 0), 0, name)
