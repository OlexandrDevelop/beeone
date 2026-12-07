# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""ZAR-077: Payroll Statement (Платіжна відомість) structure.

Source of truth: docs/зарплата/платіжна-відомість.md (sections: Види операцій, Нумерація і дата, Поля шапки,
Табличні частини, Підсумки документа, Ідентифікатор документа та структура рядків для інших документів,
Статуси, Форми, Права), docs/зарплата/перерахування.md and docs/компанія/нумерація.md.
Where the task text differs from the docs, the tests follow the docs:
- «Структурні одиниці» is the DocType ``Business Unit`` (not «Structural Unit»);
- the name carries the two-digit year of the document date (docs/компанія/нумерація.md, «Період скидання»):
  ПВ-26-0000001, not ПВ-0000001; the names are unique in the whole database, so another organization in the
  same test has another prefix;
- the original six columns count implicit № ``idx``; T-2590 adds two read-only bank-result fields;
- the docs name no ``cash_account_type`` field, the task text adds it to make ``cash_account`` a Dynamic Link
  (the composite type «Каси | Банківські рахунки»); the tests follow the task text here;
- the author is the standard ``owner``; the document is not submittable: «Затверджена» is the state ``approved``.
  The right «Затвердження відомостей» authorizes the approval command; direct state writes are ignored.
  The state field has its own permission level; the accountant may create and edit the document but cannot approve it;
- the title is «Платіжна відомість № {name} від {дд.мм.рррр}» (docs, «Ідентифікатор документа»).

Not covered here (behaviour belongs to ZAR-078…ZAR-086): the field behaviour, the filling, the state machine and
its checks, the payments and totals, the basis, the print forms, the list view. Not covered because the
registers and the payment documents are absent: ``payroll_sheet`` links of the money documents.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
from contextlib import contextmanager
from unittest.mock import patch
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Payroll Statement"
CHILD = "Payroll Statement Employee"
APP = Path(__file__).resolve().parents[2]
FOLDER = APP / "payroll" / "doctype" / "payroll_statement"
CONTROLLER = "beeone_app.payroll.doctype.payroll_statement.payroll_statement"

ACCOUNTANT = "Бухгалтер із зарплати"
HR = "Кадровик"
VIEW_RIGHT = "Бачити зарплату"
APPROVE_RIGHT = "Затвердження відомостей"

TOTALS = ("total_amount", "paid_amount")
EMPLOYEE_COLUMNS = {"employee", "balance", "amount", "iban", "paid", "bank_credit_status", "bank_rejection_reason"}
LAYOUT = ("Section Break", "Column Break", "Tab Break", "HTML", "Button")


def _meta(doctype=DOCTYPE):
    return frappe.get_meta(doctype)


def _fields(doctype=DOCTYPE):
    return {f.fieldname: f for f in _meta(doctype).fields if f.fieldname}


def _columns(doctype):
    return {f.fieldname for f in _meta(doctype).fields if f.fieldtype not in LAYOUT}


def _clean_copy(source):
    """A new unsaved document with the data of `source`; no_copy fields are copied too."""
    return frappe.copy_doc(source, ignore_no_copy=False)


def make_payroll_statement(**values):
    try:
        from beeone_app.tests.factories.payroll import make_payroll_statement as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_payroll_statement is missing") from exc
    return factory(**values)


def add_statement_row(doc, employee, amount, **values):
    try:
        from beeone_app.tests.factories.payroll import add_statement_row as helper
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Helper add_statement_row is missing") from exc
    return helper(doc, employee, amount, **values)


def _statement_with_row(**values):
    """A saved statement of a new organization with one row of an employee of that organization."""
    from beeone_app.tests.factories.payroll import make_employee

    doc = make_payroll_statement(**values)
    employee = make_employee(organization=doc.organization)
    add_statement_row(doc, employee.name, 1000)
    doc.save(ignore_permissions=True)
    return doc


@contextmanager
def _session_user(roles, user_permissions=()):
    """Switch the session to a fresh user with the roles and User Permissions given."""
    from beeone_app.tests.factories.company import make_user

    user = make_user(roles=list(roles))
    for allow, value in user_permissions:
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": allow, "for_value": value}
        ).insert(ignore_permissions=True)
    previous = frappe.session.user
    frappe.set_user(user.name)
    try:
        yield user.name
    finally:
        frappe.set_user(previous)


class TestZar077PayrollStatementStructure(BeeOneTestCase):
    """Structure contract for the Payroll Statement document (ZAR-077)."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import enable_options

        # the statement is available only with the option «Зарплата і персонал» (KOM-100)
        enable_options("use_payroll")
        self.addCleanup(clear_settings_cache)

    def test_doctype_not_submittable(self):
        meta = _meta()
        self.assertEqual(meta.module, "Payroll")
        self.assertEqual(int(meta.is_submittable or 0), 0)
        self.assertFalse(meta.istable)
        self.assertEqual(meta.autoname, "numbering")
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.PayrollStatement, BeeOneDocument))
        # no operation kinds: the way of payment is the field payout_method
        self.assertNotIn("operation_kind", _fields())
        self.assertEqual(frappe.db.get_value("DocType", CHILD, "istable"), 1)
        self.assertEqual(frappe.db.get_value("DocType", CHILD, "module"), "Payroll")
        platform = importlib.import_module("beeone_app.payroll.platform")
        self.assertIn(DOCTYPE, desk_names(platform.DESK["payroll"]))
        for earlier in ("Employee", "Payroll Accrual"):
            with self.subTest(earlier=earlier):
                self.assertIn(earlier, desk_names(platform.DESK["payroll"]))
        # editable only until the approval: not in the list of editable posted documents
        self.assertNotIn(DOCTYPE, platform.POSTED_EDITABLE)
        # no movements and no postings
        self.assertEqual(_statement_with_row().make_movements(), {})

    def test_header_fields(self):
        fields = _fields()
        types = {
            "posting_date": "Date",
            "posting_time": "Time",
            "organization": "Link",
            "pay_period": "Date",
            "payout_method": "Select",
            "cash_account_type": "Select",
            "cash_account": "Dynamic Link",
            "department": "Link",
            "payroll_accrual": "Link",
            "state": "Select",
            "comment": "Text",
            "total_amount": "Currency",
            "paid_amount": "Currency",
            "employees": "Table",
        }
        links = {
            "organization": "Organization",
            "department": "Business Unit",
            "payroll_accrual": "Payroll Accrual",
            "cash_account": "cash_account_type",
            "employees": CHILD,
        }
        for fieldname, fieldtype in types.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].fieldtype, fieldtype)
        for fieldname, target in links.items():
            with self.subTest(link=fieldname):
                self.assertEqual(fields[fieldname].options, target)
        for fieldname in (
            "posting_date", "posting_time", "organization", "pay_period", "payout_method",
            "cash_account_type", "cash_account", "state",
        ):
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].reqd)
        for fieldname in ("department", "payroll_accrual", "comment", *TOTALS):
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].reqd)
        self.assertEqual(fields["payout_method"].options.split("\n"), ["cash", "card"])
        self.assertEqual(fields["state"].default, "draft")
        for fieldname in (*TOTALS, "state"):
            with self.subTest(readonly=fieldname):
                self.assertTrue(fields[fieldname].read_only)
        self.assertEqual({n for n, f in fields.items() if f.fieldtype == "Table"}, {"employees"})

    def test_required_header_enforced_on_save(self):
        template = make_payroll_statement()
        # positive control: the copy of the template is valid
        _clean_copy(template).insert(ignore_permissions=True)
        for omitted in ("organization", "pay_period", "payout_method", "cash_account", "posting_date"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaises(frappe.MandatoryError if omitted == "posting_date" else frappe.ValidationError):
                    doc.insert(ignore_permissions=True)

    def test_employees_columns(self):
        columns = _columns(CHILD)
        self.assertEqual(columns, EMPLOYEE_COLUMNS)
        self.assertEqual(len(columns) + 1, 8)  # implicit № plus two bank-result fields (docs, T-2590)
        fields = _fields(CHILD)
        self.assertEqual(fields["employee"].fieldtype, "Link")
        self.assertEqual(fields["employee"].options, "Employee")
        for fieldname in ("balance", "amount", "paid"):
            with self.subTest(currency=fieldname):
                self.assertEqual(fields[fieldname].fieldtype, "Currency")
        self.assertEqual(fields["iban"].fieldtype, "Data")
        self.assertEqual(int(fields["iban"].length), 29)
        self.assertEqual(fields["bank_credit_status"].fieldtype, "Data")
        self.assertEqual(fields["bank_rejection_reason"].fieldtype, "Small Text")
        for fieldname in ("balance", "paid", "bank_credit_status", "bank_rejection_reason"):
            with self.subTest(readonly=fieldname):
                self.assertTrue(fields[fieldname].read_only)
        for fieldname in ("employee", "amount", "iban"):
            with self.subTest(editable=fieldname):
                self.assertFalse(fields[fieldname].read_only)
        # employee and amount are mandatory; the IBAN only for payment to a card (checked by ZAR-083)
        for fieldname in columns:
            with self.subTest(required=fieldname):
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in ("employee", "amount"))

    def test_employee_row_required_columns_enforced(self):
        template = _statement_with_row()
        for omitted in ("employee", "amount"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.employees[0].set(omitted, None)
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)
        # the IBAN is optional at this level
        doc = _clean_copy(template)
        doc.employees[0].iban = None
        doc.insert(ignore_permissions=True)

    def test_cash_account_composite(self):
        from beeone_app.tests.factories.company import make_bank_account

        fields = _fields()
        self.assertEqual(set(fields["cash_account_type"].options.split("\n")), {"Cash Box", "Bank Account"})
        cash = make_payroll_statement()
        self.assertEqual(cash.cash_account_type, "Cash Box")
        self.assertEqual(frappe.db.get_value("Cash Box", cash.cash_account, "organization"), cash.organization)
        self.assertEqual(cash.payout_method, "cash")
        account = make_bank_account(owner=cash.organization)
        card = make_payroll_statement(
            organization=cash.organization,
            payout_method="card",
            cash_account_type="Bank Account",
            cash_account=account.name,
        )
        reloaded = frappe.get_doc(DOCTYPE, card.name)
        self.assertEqual((reloaded.cash_account_type, reloaded.cash_account), ("Bank Account", account.name))
        self.assertEqual(reloaded.payout_method, "card")

    def _rule(self, organization, prefix):
        from beeone_app.tests.factories.company import make_numbering_setting

        return make_numbering_setting(
            ref_doctype=DOCTYPE,
            scope=organization,
            scope_field="organization",
            date_field="posting_date",
            prefix=prefix,
            digits=7,
            scope_chars=0,
            reset="yearly",
        )

    def test_numbering_prefix(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        other = make_organization().name
        # Unique heads isolate persistent, nontransactional numbering sequences.
        prefix = "ПВ" + frappe.generate_hash(length=8)
        other_prefix = "ПВБ" + frappe.generate_hash(length=8)
        self._rule(organization, prefix)
        self._rule(other, other_prefix)
        first = make_payroll_statement(organization=organization)
        second = make_payroll_statement(organization=organization)
        self.assertEqual(first.name, f"{prefix}-0000001-26")
        self.assertEqual(second.name, f"{prefix}-0000002-26")
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, f"{prefix}-0000003-26")
        # the counter of another organization is its own
        self.assertEqual(make_payroll_statement(organization=other).name, f"{other_prefix}-0000001-26")
        # a new year restarts the counter
        next_year = make_payroll_statement(
            organization=organization, posting_date="2027-01-31", pay_period="2026-03-01"
        )
        self.assertEqual(next_year.name, f"{prefix}-0000001-27")

    def test_default_numbering_prefix_without_rule(self):
        doc = make_payroll_statement()
        self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_title_format(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        # Unique heads isolate persistent, nontransactional numbering sequences.
        prefix = "ПВ" + frappe.generate_hash(length=8)
        self._rule(organization, prefix)
        doc = make_payroll_statement(organization=organization, posting_date="2026-03-15")
        self.assertEqual(doc.name, f"{prefix}-0000001-26")
        expected = f"Платіжна відомість № {doc.name} від 15.03.2026"
        self.assertEqual(doc.get_title(), expected)
        self.assertEqual(frappe.get_doc(DOCTYPE, doc.name).get_title(), expected)
        # no separate code: the document is identified by the number and the date
        self.assertNotIn("code", _fields())

    def test_state_options(self):
        fields = _fields()
        self.assertEqual(fields["state"].options.split("\n"), ["draft", "approved", "partially_paid", "paid"])
        doc = make_payroll_statement()
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "state"), "draft")
        self.assertEqual(float(doc.total_amount or 0), 0.0)
        self.assertEqual(float(doc.paid_amount or 0), 0.0)

    def test_permissions(self):
        for role in (ACCOUNTANT, VIEW_RIGHT, APPROVE_RIGHT):
            with self.subTest(role=role):
                self.assertTrue(frappe.db.exists("Role", role), f"role {role} is missing")
        # data of the factories is created before the role is switched
        template = _statement_with_row()
        foreign = _statement_with_row()
        meta = _meta()
        state_level = int(meta.get_field("state").permlevel or 0)
        self.assertGreater(state_level, 0, "the state is written only by the right «Затвердження відомостей»")
        writers = {p.role for p in meta.permissions if int(p.permlevel or 0) == state_level and p.write}
        self.assertIn(APPROVE_RIGHT, writers)
        self.assertNotIn(ACCOUNTANT, writers)

        # the accountant creates and edits, but cannot approve
        with _session_user([ACCOUNTANT]):
            for ptype in ("read", "create", "write"):
                with self.subTest(accountant=ptype):
                    self.assertTrue(frappe.has_permission(DOCTYPE, ptype))
            self.assertFalse(frappe.has_permission(DOCTYPE, "submit"))
            self.assertNotIn(state_level, meta.get_permlevel_access("write"))
            own = _clean_copy(template)
            own.insert()
            self.assertEqual(own.owner, frappe.session.user)
            own.comment = "edited by the accountant"
            with self.assertRaises(frappe.PermissionError):
                own.approve()
            own.state = "approved"
            try:
                own.save()
            except frappe.PermissionError:
                pass
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "state"), "draft")
            attempt = _clean_copy(template)
            attempt.state = "approved"
            try:
                attempt.insert()
            except frappe.PermissionError:
                pass
            else:
                self.assertEqual(frappe.db.get_value(DOCTYPE, attempt.name, "state"), "draft")
            self.assertFalse(frappe.has_permission(DOCTYPE, "delete"))

        # Approval is a command; even an authorized direct state write is ignored.
        with _session_user([ACCOUNTANT, APPROVE_RIGHT]):
            self.assertIn(state_level, meta.get_permlevel_access("write"))
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.state = "approved"
            doc.save()
            self.assertEqual(frappe.db.get_value(DOCTYPE, foreign.name, "state"), "draft")
            # Isolate the permission contract from the debt register (covered by approval tests).
            with patch(f"{CONTROLLER}._balance", return_value=1000):
                self.assertEqual(doc.approve(), "approved")
            self.assertEqual(frappe.db.get_value(DOCTYPE, foreign.name, "state"), "approved")

        # the right alone gives the head of the organization the view of the statement
        with _session_user([APPROVE_RIGHT]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))

        # a role without rights on the document does not see it
        with _session_user(["Касир"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_list(DOCTYPE, pluck="name")
            with self.assertRaises(frappe.PermissionError):
                _clean_copy(template).insert()

    def test_totals_hidden_without_view_right(self):
        doc = _statement_with_row()
        for fieldname, value in zip(TOTALS, (1000, 400)):
            frappe.db.set_value(DOCTYPE, doc.name, fieldname, value, update_modified=False)
        meta = _meta()
        level = int(meta.get_field("total_amount").permlevel or 0)
        self.assertGreater(level, 0)
        self.assertEqual(int(meta.get_field("paid_amount").permlevel or 0), level)
        roles = {p.role for p in meta.permissions if int(p.permlevel or 0) == level and p.read}
        self.assertIn(VIEW_RIGHT, roles)
        self.assertNotIn(ACCOUNTANT, roles, "the accountant without the right must not see the amounts")

        # Frappe silently removes a permlevel field the user cannot read
        with _session_user([ACCOUNTANT]):
            rows = frappe.get_list(
                DOCTYPE, filters={"name": doc.name}, fields=["name", "total_amount", "paid_amount", "state"]
            )
            self.assertEqual([r.name for r in rows], [doc.name])
            self.assertNotIn("total_amount", rows[0])
            self.assertNotIn("paid_amount", rows[0])
            self.assertEqual(rows[0].state, "draft", "the state stays visible without the right")
            loaded = frappe.get_doc(DOCTYPE, doc.name)
            loaded.apply_fieldlevel_read_permissions()
            for fieldname in TOTALS:
                with self.subTest(hidden=fieldname):
                    self.assertIsNone(loaded.get(fieldname))
            self.assertNotIn(level, meta.get_permlevel_access("read"))

        with _session_user([ACCOUNTANT, VIEW_RIGHT]):
            rows = frappe.get_list(DOCTYPE, filters={"name": doc.name}, fields=["name", "total_amount", "paid_amount"])
            self.assertEqual(float(rows[0].total_amount), 1000.0)
            self.assertEqual(float(rows[0].paid_amount), 400.0)
            self.assertIn(level, meta.get_permlevel_access("read"))
            # the right to see does not give the right to change the computed totals
            self.assertNotIn(level, meta.get_permlevel_access("write"))

    def test_rls_organization(self):
        from beeone_app.tests.factories.company import make_organization

        org_a, org_b = make_organization().name, make_organization().name
        doc_a = make_payroll_statement(organization=org_a)
        doc_b = make_payroll_statement(organization=org_b)

        with _session_user([ACCOUNTANT], user_permissions=[("Organization", org_a)]) as user:
            names = frappe.get_list(DOCTYPE, pluck="name")
            self.assertIn(doc_a.name, names)
            self.assertNotIn(doc_b.name, names)
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=doc_b, user=user))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, doc_b.name).check_permission("read")

    def test_factory(self):
        from beeone_app.tests.factories.payroll import make_employee

        doc = make_payroll_statement()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertTrue(frappe.db.exists("Organization", doc.organization))
        self.assertEqual(str(doc.pay_period), "2026-03-01")
        self.assertEqual(str(doc.posting_date), "2026-03-31")
        self.assertEqual(doc.payout_method, "cash")
        self.assertEqual(doc.cash_account_type, "Cash Box")
        self.assertEqual(frappe.db.get_value("Cash Box", doc.cash_account, "organization"), doc.organization)
        self.assertEqual(doc.state, "draft")
        self.assertEqual(len(doc.employees), 0)
        # every call creates a new organization unless one is given
        self.assertNotEqual(make_payroll_statement().organization, doc.organization)

        employee = make_employee(organization=doc.organization)
        add_statement_row(doc, employee.name, 5000)
        doc.save(ignore_permissions=True)
        row = frappe.get_doc(DOCTYPE, doc.name).employees[0]
        self.assertEqual(row.employee, employee.name)
        self.assertEqual(float(row.amount), 5000.0)

        duplicate = _clean_copy(doc)
        add_statement_row(duplicate, employee.name, 100)
        with self.assertRaisesRegex(frappe.ValidationError, "повторюється"):
            duplicate.insert(ignore_permissions=True)

        # overrides of the row and of the header
        other_employee = make_employee(organization=doc.organization)
        add_statement_row(doc, other_employee.name, 100, iban="UA213223130000026007233566001")
        doc.save(ignore_permissions=True)
        self.assertEqual(frappe.get_doc(DOCTYPE, doc.name).employees[-1].iban, "UA213223130000026007233566001")
        custom = make_payroll_statement(organization=doc.organization, comment="override", pay_period="2026-04-01")
        self.assertEqual(custom.organization, doc.organization)
        self.assertEqual(frappe.db.get_value(DOCTYPE, custom.name, "comment"), "override")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, custom.name, "pay_period")), "2026-04-01")

    def test_owner_auto(self):
        template = make_payroll_statement()
        with _session_user([ACCOUNTANT]):
            doc = _clean_copy(template)
            doc.owner = "Administrator"
            doc.insert()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "owner"), frappe.session.user)

    def test_list_form_and_commands(self):
        fields = _fields()
        for fieldname in ("posting_date", "pay_period", "payout_method", "state", *TOTALS):
            with self.subTest(list_view=fieldname):
                self.assertTrue(fields[fieldname].in_list_view)
        self.assertTrue(fields["state"].in_standard_filter, "the list is filtered by the state")
        script = FOLDER / "payroll_statement.js"
        self.assertTrue(script.is_file(), "payroll_statement.js with the command buttons must exist")
        text = script.read_text(encoding="utf-8")
        for label in ("Затвердити", "Повернути в чернетку", "Створити виплату"):
            with self.subTest(button=label):
                self.assertIn(label, text)

    def test_translations(self):
        path = APP / "payroll" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        self.assertEqual(rows.get("Employee", [None, None])[1], "Співробітник", "existing rows must stay")
        for key in (DOCTYPE, CHILD):
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
        self.assertEqual(frappe._(DOCTYPE, lang="uk"), "Платіжна відомість")
        # every label of the document and its table is translated somewhere in the app
        known = set()
        for csv_path in APP.glob("*/translations/uk.csv"):
            with csv_path.open(encoding="utf-8", newline="") as stream:
                known.update(row[0] for row in csv.reader(stream) if len(row) >= 2 and row[1].strip())
        for doctype in (DOCTYPE, CHILD):
            for field in _meta(doctype).fields:
                if field.label and field.fieldtype != "Column Break":
                    with self.subTest(label=field.label):
                        self.assertIn(field.label, known)
