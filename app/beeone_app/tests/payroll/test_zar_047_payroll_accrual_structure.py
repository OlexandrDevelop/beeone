# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""ZAR-047: Payroll Accrual (Нарахування зарплати) structure.

Source of truth: docs/зарплата/нарахування-зарплати.md (sections: Нумерація і дата, Поля шапки,
Табличні частини, Підсумки документа, Статуси, Форми, Права) and docs/компанія/нумерація.md.
Where the task text differs from the docs, the tests follow the docs:
- «Структурні одиниці» is the DocType ``Business Unit`` (not «Structural Unit»);
- the name carries the two-digit year of the document date (docs/компанія/нумерація.md, «Період скидання»):
  НЗ-26-0000001, not НЗ-0000001; the counter is its own per organization; the names are unique in the whole
  database, so another organization in the same test has another prefix;
- the «10 / 6 / 9 / 5 columns» of the task text count the implicit № ``idx``; with the later documented columns
  (``production_order`` of ZAR-066 in accruals/contributions, ``writ_of_execution``/``payee`` of T-2584 in deductions)
  stored are 10 / 7 / 9 / 5 fields;
- the author is the standard ``owner``; the document is submittable and has no states or operation kinds.

Not covered here (behaviour belongs to ZAR-048…ZAR-069): the calculations and totals, the checks of posting,
the movements, the print forms and the command logic of the form buttons.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
from contextlib import contextmanager
from pathlib import Path

import re

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Payroll Accrual"
APP = Path(__file__).resolve().parents[2]
FOLDER = APP / "payroll" / "doctype" / "payroll_accrual"
CONTROLLER = "beeone_app.payroll.doctype.payroll_accrual.payroll_accrual"

ACCOUNTANT = "Бухгалтер із зарплати"
HR = "Кадровик"
VIEW_RIGHT = "Бачити зарплату"
EDIT_ACCRUALS_RIGHT = "Змінювати нарахування"
EDIT_DEDUCTIONS_RIGHT = "Змінювати утримання"

# table fieldname -> (DocType, stored columns, required columns)
TABLES = {
    "accruals": (
        "Payroll Accrual Item",
        {"employee", "earning_kind", "qty", "rate", "amount", "department", "business_line",
         "income_expense_item", "production_order", "is_manual", "expense_account", "date_from", "date_to"},
        {"employee", "earning_kind", "amount", "department", "business_line", "income_expense_item"},
    ),
    "deductions": (
        "Payroll Accrual Deduction",
        {"employee", "earning_kind", "base_amount", "rate_percent", "amount", "writ_of_execution", "payee"},
        {"employee", "earning_kind", "base_amount", "amount"},
    ),
    "contributions": (
        "Payroll Accrual Contribution",
        {"employee", "earning_kind", "base_amount", "rate_percent", "amount", "department", "business_line",
         "income_expense_item", "production_order", "expense_account"},
        {"employee", "earning_kind", "base_amount", "rate_percent", "amount", "department", "business_line",
         "income_expense_item"},
    ),
    "employee_totals": (
        "Payroll Accrual Total",
        {"employee", "accrued", "withheld", "net_pay", "ssc"},
        set(),
    ),
    # T-2721: нарахування лише в бухобліку (як «Начисления проводки» 1С)
    "ledger_accruals": (
        "Payroll Accrual Ledger Row",
        {"employee", "earning_kind", "amount", "department", "income_expense_item", "expense_account"},
        {"employee", "earning_kind", "amount"},
    ),
}

TOTALS = ("total_accrued", "total_withheld", "total_net", "total_ssc")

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


def make_payroll_accrual(**values):
    try:
        from beeone_app.tests.factories.payroll import make_payroll_accrual as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_payroll_accrual is missing") from exc
    return factory(**values)


def add_accrual_row(doc, employee, kind, amount, **analytics):
    try:
        from beeone_app.tests.factories.payroll import add_accrual_row as helper
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Helper add_accrual_row is missing") from exc
    return helper(doc, employee, kind, amount, **analytics)


def _accrual_with_row(**values):
    """A saved document of a new organization with one accrual row of an employee working in that organization."""
    from beeone_app.tests.factories.payroll import make_earning_deduction_kind, make_working_employee

    doc = make_payroll_accrual(**values)
    employee = make_working_employee(organization=doc.organization)
    add_accrual_row(doc, employee.name, make_earning_deduction_kind().name, 1000)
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


class TestZar047PayrollAccrualStructure(BeeOneTestCase):
    """Structure contract for the Payroll Accrual document (ZAR-047)."""

    def setUp(self):
        super().setUp()
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType {DOCTYPE} відсутній")

    def test_doctype_submittable_in_posted_editable(self):
        meta = _meta()
        self.assertEqual(meta.module, "Payroll")
        self.assertEqual(int(meta.is_submittable), 1)
        self.assertFalse(meta.istable)
        self.assertEqual(meta.autoname, "numbering")
        module = importlib.import_module(CONTROLLER)
        self.assertTrue(issubclass(module.PayrollAccrual, BeeOneDocument))
        # no states and no operation kinds
        fields = _fields()
        for absent in ("status", "state", "operation_kind"):
            with self.subTest(absent=absent):
                self.assertNotIn(absent, fields)
        # the child tables are installed
        for _name, (doctype, _columns_, _required) in TABLES.items():
            with self.subTest(child=doctype):
                self.assertEqual(frappe.db.get_value("DocType", doctype, "istable"), 1)
                self.assertEqual(frappe.db.get_value("DocType", doctype, "module"), "Payroll")
        platform = importlib.import_module("beeone_app.payroll.platform")
        self.assertIn(DOCTYPE, platform.POSTED_EDITABLE)
        self.assertIn(DOCTYPE, desk_names(platform.DESK["payroll"]))
        for earlier in ("Position", "Work Schedule", "Earning Deduction Kind", "Individual", "Employee"):
            with self.subTest(earlier=earlier):
                self.assertIn(earlier, desk_names(platform.DESK["payroll"]))

    def test_header_fields(self):
        fields = _fields()
        types = {
            "posting_date": "Date",
            "posting_time": "Time",
            "organization": "Link",
            "pay_period": "Date",
            "department": "Link",
            "responsible": "Link",
            "comment": "Text",
            "total_accrued": "Currency",
            "total_withheld": "Currency",
            "total_net": "Currency",
            "total_ssc": "Currency",
            "accruals": "Table",
            "deductions": "Table",
            "contributions": "Table",
            "employee_totals": "Table",
            "ledger_accruals": "Table",
        }
        links = {
            "organization": "Organization",
            "department": "Business Unit",
            "responsible": "Employee",
            "accruals": "Payroll Accrual Item",
            "deductions": "Payroll Accrual Deduction",
            "contributions": "Payroll Accrual Contribution",
            "employee_totals": "Payroll Accrual Total",
            "ledger_accruals": "Payroll Accrual Ledger Row",
        }
        for fieldname, fieldtype in types.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].fieldtype, fieldtype)
        for fieldname, target in links.items():
            with self.subTest(link=fieldname):
                self.assertEqual(fields[fieldname].options, target)
        for fieldname in ("posting_date", "posting_time", "organization", "pay_period"):
            with self.subTest(required=fieldname):
                self.assertTrue(fields[fieldname].reqd)
        for fieldname in ("department", "responsible", "comment", *TOTALS):
            with self.subTest(optional=fieldname):
                self.assertFalse(fields[fieldname].reqd)
        # the four totals are computed by the server and hidden behind the right «Бачити зарплату»
        for fieldname in TOTALS:
            with self.subTest(readonly=fieldname):
                self.assertTrue(fields[fieldname].read_only)
                self.assertGreater(int(fields[fieldname].permlevel or 0), 0)
        tables = {name for name, f in fields.items() if f.fieldtype == "Table"}
        self.assertEqual(tables, set(TABLES))

    def test_required_header_enforced_on_save(self):
        template = make_payroll_accrual()
        # positive control: the copy of the template is valid
        _clean_copy(template).insert(ignore_permissions=True)
        # the organization and the month have the header check of the docs on save (ZAR-048)
        for omitted, label in (("organization", "Організація"), ("pay_period", "Місяць нарахування")):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.set(omitted, None)
                with self.assertRaisesRegex(frappe.ValidationError, f"Не заповнено поле „{label}“"):
                    doc.insert(ignore_permissions=True)
        doc = _clean_copy(template)
        doc.posting_date = None
        with self.assertRaises(frappe.MandatoryError):
            doc.insert(ignore_permissions=True)

    def test_accruals_columns(self):
        doctype, columns, required = TABLES["accruals"]
        self.assertEqual(_columns(doctype), columns)
        self.assertEqual(len(columns) + 1, 14)  # with the implicit № `idx`; production_order of ZAR-066; expense_account of T-2720; the period of a salary row
        fields = _fields(doctype)
        for fieldname, target in {
            "employee": "Employee",
            "earning_kind": "Earning Deduction Kind",
            "department": "Business Unit",
            "business_line": "Business Line",
            "income_expense_item": "Income Expense Item",
            "production_order": "Production Order",
        }.items():
            with self.subTest(link=fieldname):
                self.assertEqual(fields[fieldname].fieldtype, "Link")
                self.assertEqual(fields[fieldname].options, target)
        self.assertEqual(fields["qty"].fieldtype, "Float")
        self.assertEqual(int(fields["qty"].precision or 0), 3)
        self.assertEqual(fields["rate"].fieldtype, "Currency")
        self.assertEqual(fields["amount"].fieldtype, "Currency")
        self.assertEqual(fields["is_manual"].fieldtype, "Check")
        self.assertTrue(fields["is_manual"].read_only)
        for fieldname in columns:
            with self.subTest(required=fieldname):
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in required)

    def test_accrual_row_required_columns_enforced(self):
        template = _accrual_with_row()
        # the checks of the rows of the docs on save (docs/зарплата/нарахування-зарплати.md, ТЧ «Нарахування»)
        messages = {
            "employee": "Не заповнено поле „Співробітник“ (рядок 1)",
            "earning_kind": "Не заповнено поле „Вид нарахування“ (рядок 1)",
            "department": "Не заповнено поле „Підрозділ витрат“ (рядок 1)",
            "business_line": "Не заповнено поле „Напрям діяльності“ (рядок 1)",
            "income_expense_item": "Не заповнено поле „Стаття витрат“ (рядок 1)",
            "amount": "Нульова сума в рядку 1",
        }
        self.assertEqual(set(messages), TABLES["accruals"][2])
        for omitted in sorted(TABLES["accruals"][2]):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.accruals[0].set(omitted, None)
                with self.assertRaisesRegex(frappe.ValidationError, re.escape(messages[omitted])):
                    doc.insert(ignore_permissions=True)
        # qty and rate are conditional on the method of the kind: not mandatory here
        doc = _clean_copy(template)
        doc.accruals[0].qty = None
        doc.accruals[0].rate = None
        doc.insert(ignore_permissions=True)

    def test_deductions_columns(self):
        doctype, columns, required = TABLES["deductions"]
        self.assertEqual(_columns(doctype), columns)
        self.assertEqual(len(columns) + 1, 8)  # writ_of_execution and payee of T-2584 (виконавчі документи)
        self.assertNotIn("production_order", columns)
        self.assertEqual(_fields(doctype)["writ_of_execution"].options, "Writ of Execution")
        self.assertEqual(_fields(doctype)["payee"].options, "Counterparty")
        for fieldname in ("writ_of_execution", "payee"):
            with self.subTest(read_only=fieldname):
                self.assertTrue(_fields(doctype)[fieldname].read_only)
        fields = _fields(doctype)
        self.assertEqual(fields["employee"].options, "Employee")
        self.assertEqual(fields["earning_kind"].options, "Earning Deduction Kind")
        self.assertEqual(fields["base_amount"].fieldtype, "Currency")
        self.assertEqual(fields["rate_percent"].fieldtype, "Float")
        self.assertEqual(int(fields["rate_percent"].precision or 0), 4)
        self.assertEqual(fields["amount"].fieldtype, "Currency")
        for fieldname in columns:
            with self.subTest(required=fieldname):
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in required)

    def test_deduction_row_required_columns_enforced(self):
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        template = _accrual_with_row()
        row = {
            "employee": template.accruals[0].employee,
            "earning_kind": make_earning_deduction_kind(earning_class="deduction").name,
            "base_amount": 1000,
            "amount": 180,
        }
        valid = _clean_copy(template)
        valid.append("deductions", row)
        valid.insert(ignore_permissions=True)
        self.assertEqual(len(frappe.get_doc(DOCTYPE, valid.name).deductions), 1)
        # a row without an employee fails the documented check of the employee first (ZAR-062)
        doc = _clean_copy(template)
        doc.append("deductions", {**row, "employee": None})
        with self.assertRaisesRegex(frappe.ValidationError, "немає в нарахуваннях \\(рядок 1\\)"):
            doc.insert(ignore_permissions=True)
        for omitted in ("earning_kind", "base_amount", "amount"):
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.append("deductions", {**row, omitted: None})
                with self.assertRaises(frappe.MandatoryError):
                    doc.insert(ignore_permissions=True)

    def test_contributions_columns(self):
        doctype, columns, required = TABLES["contributions"]
        self.assertEqual(_columns(doctype), columns)
        self.assertEqual(len(columns) + 1, 11)  # production_order of ZAR-066; expense_account of T-2720
        self.assertEqual(_fields(doctype)["production_order"].options, "Production Order")
        fields = _fields(doctype)
        self.assertEqual(fields["department"].options, "Business Unit")
        self.assertEqual(fields["business_line"].options, "Business Line")
        self.assertEqual(fields["income_expense_item"].options, "Income Expense Item")
        self.assertEqual(int(fields["rate_percent"].precision or 0), 4)
        # every column except № and the optional production_order is mandatory, the analytics included
        for fieldname in columns:
            with self.subTest(required=fieldname):
                self.assertEqual(bool(fields[fieldname].reqd), fieldname in required)
        self.assertEqual(required, columns - {"production_order", "expense_account"})

    def test_contribution_row_required_columns_enforced(self):
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        template = _accrual_with_row()
        source = template.accruals[0]
        row = {
            "employee": source.employee,
            "earning_kind": make_earning_deduction_kind(earning_class="employer_contribution").name,
            "base_amount": 1000,
            "rate_percent": 22,
            "amount": 220,
            "department": source.department,
            "business_line": source.business_line,
            "income_expense_item": source.income_expense_item,
        }
        columns = sorted(row)
        valid = _clean_copy(template)
        valid.append("contributions", dict(row))
        valid.insert(ignore_permissions=True)
        self.assertEqual(len(frappe.get_doc(DOCTYPE, valid.name).contributions), 1)
        # the combination of a contribution exists among the accruals of the employee (ZAR-063, docs «Внески»):
        # «Аналітика внеску (рядок {n}) відсутня серед нарахувань»; an empty employee is not among them either
        analytics = {
            "employee": "(рядок 1) немає серед нарахувань",
            "department": "Аналітика внеску (рядок 1) відсутня серед нарахувань",
            "business_line": "Аналітика внеску (рядок 1) відсутня серед нарахувань",
            "income_expense_item": "Аналітика внеску (рядок 1) відсутня серед нарахувань",
        }
        for omitted in columns:
            with self.subTest(omitted=omitted):
                doc = _clean_copy(template)
                doc.append("contributions", {**row, omitted: None})
                if omitted in analytics:
                    with self.assertRaisesRegex(frappe.ValidationError, re.escape(analytics[omitted])):
                        doc.insert(ignore_permissions=True)
                else:
                    with self.assertRaises(frappe.MandatoryError):
                        doc.insert(ignore_permissions=True)

    def test_employee_totals_readonly(self):
        doctype, columns, _required = TABLES["employee_totals"]
        self.assertEqual(_columns(doctype), columns)
        self.assertEqual(len(columns), 5)  # the five documented columns, none of them mandatory
        fields = _fields(doctype)
        self.assertEqual(fields["employee"].fieldtype, "Link")
        self.assertEqual(fields["employee"].options, "Employee")
        for fieldname in ("accrued", "withheld", "net_pay", "ssc"):
            with self.subTest(currency=fieldname):
                self.assertEqual(fields[fieldname].fieldtype, "Currency")
        for fieldname in columns:
            with self.subTest(readonly=fieldname):
                self.assertTrue(fields[fieldname].read_only)
                self.assertFalse(fields[fieldname].reqd)
        self.assertTrue(_fields()["employee_totals"].read_only)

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

    def test_numbering(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        other = make_organization().name
        self._rule(organization, "НЗ")
        self._rule(other, "НЗБ")
        first = make_payroll_accrual(organization=organization)
        second = make_payroll_accrual(organization=organization)
        self.assertEqual(first.name, "НЗ-0000001-26")
        self.assertEqual(second.name, "НЗ-0000002-26")
        copy = _clean_copy(second)
        copy.insert(ignore_permissions=True)
        self.assertEqual(copy.name, "НЗ-0000003-26")
        # the counter of another organization is its own
        foreign = make_payroll_accrual(organization=other)
        self.assertEqual(foreign.name, "НЗБ-0000001-26")
        # a new year restarts the counter
        # the month is not later than the next one (ZAR-048): December, posted in the new year
        next_year = make_payroll_accrual(organization=organization, posting_date="2027-01-31", pay_period="2026-12-01")
        self.assertEqual(next_year.name, "НЗ-0000001-27")

    def test_default_numbering_prefix_without_rule(self):
        doc = make_payroll_accrual()
        self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, doc.name)  # T-2739: як у 1С
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_permissions_accountant_submits_hr_reads(self):
        for role in (ACCOUNTANT, VIEW_RIGHT, EDIT_ACCRUALS_RIGHT, EDIT_DEDUCTIONS_RIGHT):
            with self.subTest(role=role):
                self.assertTrue(frappe.db.exists("Role", role), f"role {role} is missing")
        # data of the factories is created before the role is switched
        template = _accrual_with_row()
        foreign = _accrual_with_row()

        # posting needs the right «Проведення нарахування зарплати» (ZAR-075, docs «Права»); the calculated
        # deductions and contributions it checks are amounts of the right «Бачити зарплату»
        with _session_user([ACCOUNTANT, "Проведення нарахування зарплати", VIEW_RIGHT]):
            for ptype in ("read", "create", "write", "submit"):
                with self.subTest(accountant=ptype):
                    self.assertTrue(frappe.has_permission(DOCTYPE, ptype))
            own = _clean_copy(template)
            own.insert()
            self.assertEqual(own.owner, frappe.session.user)
            own.comment = "edited by the accountant"
            # posting needs the deductions and contributions of the calculation: «Розрахувати утримання» (ZAR-065)
            from beeone_app.payroll.accrual_calc import recalc_deductions

            recalc_deductions(own)
            own.save()
            own.submit()
            self.assertEqual(frappe.db.get_value(DOCTYPE, own.name, "docstatus"), 1)
            self.assertFalse(frappe.has_permission(DOCTYPE, "delete"))

        with _session_user([HR]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            self.assertIn(foreign.name, frappe.get_list(DOCTYPE, pluck="name"))
            for ptype in ("create", "write", "submit", "cancel", "delete"):
                with self.subTest(hr=ptype):
                    self.assertFalse(frappe.has_permission(DOCTYPE, ptype))
            with self.assertRaises(frappe.PermissionError):
                _clean_copy(template).insert()
            doc = frappe.get_doc(DOCTYPE, foreign.name)
            doc.comment = "edited by HR"
            with self.assertRaises(frappe.PermissionError):
                doc.save()
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, foreign.name).submit()
        self.assertEqual(frappe.db.get_value(DOCTYPE, foreign.name, "docstatus"), 0)

        # a role without rights on the document does not see it
        with _session_user(["Касир"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_list(DOCTYPE, pluck="name")
            with self.assertRaises(frappe.PermissionError):
                _clean_copy(template).insert()

    def test_totals_hidden_without_view_right(self):
        doc = _accrual_with_row()
        for fieldname, value in zip(TOTALS, (1000, 180, 820, 220)):
            frappe.db.set_value(DOCTYPE, doc.name, fieldname, value, update_modified=False)
        meta = _meta()
        level = int(meta.get_field("total_net").permlevel)
        roles = {p.role for p in meta.permissions if int(p.permlevel or 0) == level and p.read}
        self.assertIn(VIEW_RIGHT, roles)
        self.assertNotIn(HR, roles, "plain HR must not see the amounts")

        # Frappe silently removes a permlevel field the user cannot read
        with _session_user([HR]):
            rows = frappe.get_list(DOCTYPE, filters={"name": doc.name}, fields=["name", "total_net", "comment"])
            self.assertEqual([r.name for r in rows], [doc.name])
            self.assertNotIn("total_net", rows[0])
            loaded = frappe.get_doc(DOCTYPE, doc.name)
            loaded.apply_fieldlevel_read_permissions()
            for fieldname in TOTALS:
                with self.subTest(hidden=fieldname):
                    self.assertIsNone(loaded.get(fieldname))
            self.assertNotIn(level, meta.get_permlevel_access("read"))

        with _session_user([HR, VIEW_RIGHT]):
            rows = frappe.get_list(DOCTYPE, filters={"name": doc.name}, fields=["name", "total_net"])
            self.assertEqual(float(rows[0].total_net), 820.0)
            loaded = frappe.get_doc(DOCTYPE, doc.name)
            loaded.apply_fieldlevel_read_permissions()
            self.assertEqual(float(loaded.total_net), 820.0)
            self.assertEqual(float(loaded.total_ssc), 220.0)
            self.assertIn(level, meta.get_permlevel_access("read"))
            # the right to see does not give the right to change the computed totals
            self.assertNotIn(level, meta.get_permlevel_access("write"))

    def test_rls_department(self):
        from beeone_app.tests.factories.company import make_business_unit

        unit_a = make_business_unit(unit_type="department").name
        unit_b = make_business_unit(unit_type="department").name
        doc_a = make_payroll_accrual(department=unit_a)
        doc_b = make_payroll_accrual(department=unit_b)

        with _session_user([ACCOUNTANT], user_permissions=[("Business Unit", unit_a)]) as user:
            names = frappe.get_list(DOCTYPE, pluck="name")
            self.assertIn(doc_a.name, names)
            self.assertNotIn(doc_b.name, names)
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=doc_a, user=user))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=doc_b, user=user))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, doc_b.name).check_permission("read")

    def test_rls_organization(self):
        from beeone_app.tests.factories.company import make_organization

        org_a, org_b = make_organization().name, make_organization().name
        doc_a = make_payroll_accrual(organization=org_a)
        doc_b = make_payroll_accrual(organization=org_b)

        with _session_user([ACCOUNTANT], user_permissions=[("Organization", org_a)]) as user:
            names = frappe.get_list(DOCTYPE, pluck="name")
            self.assertIn(doc_a.name, names)
            self.assertNotIn(doc_b.name, names)
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=doc_b, user=user))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, doc_b.name).check_permission("read")

    def test_factory_and_helper(self):
        from beeone_app.tests.factories.company import make_business_unit
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind, make_working_employee

        doc = make_payroll_accrual()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(int(doc.docstatus), 0)
        self.assertTrue(frappe.db.exists("Organization", doc.organization))
        self.assertEqual(str(doc.pay_period), "2026-03-01")
        self.assertEqual(str(doc.posting_date), "2026-03-31")
        for table in TABLES:
            with self.subTest(table=table):
                self.assertEqual(len(doc.get(table)), 0)
        # every call creates a new organization unless one is given
        self.assertNotEqual(make_payroll_accrual().organization, doc.organization)

        organization = doc.organization
        employee = make_working_employee(organization=organization)
        kind = make_earning_deduction_kind()
        add_accrual_row(doc, employee.name, kind.name, 5000)
        doc.save(ignore_permissions=True)
        reloaded = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(len(reloaded.accruals), 1)
        row = reloaded.accruals[0]
        self.assertEqual(row.employee, employee.name)
        self.assertEqual(row.earning_kind, kind.name)
        self.assertEqual(float(row.amount), 5000.0)
        self.assertEqual(frappe.db.get_value("Business Unit", row.department, "unit_type"), "department")
        self.assertTrue(frappe.db.exists("Business Line", row.business_line))
        self.assertTrue(frappe.db.exists("Income Expense Item", row.income_expense_item))

        # analytics overrides
        unit = make_business_unit(unit_type="department").name
        line = make_business_line().name
        item = make_income_expense_item().name
        add_accrual_row(
            reloaded, employee.name, kind.name, 100, department=unit, business_line=line, income_expense_item=item
        )
        reloaded.save(ignore_permissions=True)
        last = frappe.get_doc(DOCTYPE, doc.name).accruals[-1]
        self.assertEqual((last.department, last.business_line, last.income_expense_item), (unit, line, item))

        # factory overrides
        custom = make_payroll_accrual(
            organization=organization, comment="override", pay_period="2026-04-01", posting_date="2026-04-30"
        )
        self.assertEqual(custom.organization, organization)
        self.assertEqual(frappe.db.get_value(DOCTYPE, custom.name, "comment"), "override")
        self.assertEqual(str(frappe.db.get_value(DOCTYPE, custom.name, "pay_period")), "2026-04-01")

    def test_make_movements_of_the_accrual_row(self):
        """ZAR-069 gave the document its movements (docs/зарплата/нарахування-зарплати.md, «Рухи по регістрах»):
        the accrual row is a receipt of «Нарахування і утримання» and an expense of «Доходи і витрати»."""
        doc = _accrual_with_row()
        row = doc.accruals[0]
        movements = doc.make_movements()
        accrued = [(r["employee"], r["earning_kind"], r["direction"], float(r["amount"]))
                   for r in movements.get("Payroll Register") or []]
        self.assertEqual(accrued, [(row.employee, row.earning_kind, "receipt", 1000.0)])
        expenses = [(r["income_expense_item"], r["direction"], float(r["expense"]))
                    for r in movements.get("Income Expense") or []]
        self.assertEqual(expenses, [(row.income_expense_item, "expense", 1000.0)])

    def test_owner_auto(self):
        template = make_payroll_accrual()
        with _session_user([ACCOUNTANT]):
            doc = _clean_copy(template)
            doc.owner = "Administrator"
            doc.insert()
            self.assertEqual(doc.owner, frappe.session.user)
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "owner"), frappe.session.user)
            doc.comment = "again"
            doc.save()
            self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "owner"), frappe.session.user)

    def test_list_form_and_commands(self):
        fields = _fields()
        for fieldname in ("posting_date", "pay_period", "department", *TOTALS):
            with self.subTest(list_view=fieldname):
                self.assertTrue(fields[fieldname].in_list_view)
        self.assertTrue(fields["pay_period"].in_standard_filter, "the list is filtered by the month")
        tabs = [frappe._(f.label, lang="uk") for f in _meta().fields if f.fieldtype == "Tab Break"]
        for expected in ("Нарахування", "Утримання", "Внески", "Підсумки"):
            with self.subTest(tab=expected):
                self.assertIn(expected, tabs)
        script = FOLDER / "payroll_accrual.js"
        self.assertTrue(script.is_file(), "payroll_accrual.js with the command buttons must exist")
        text = script.read_text(encoding="utf-8")
        for label in ("Заповнити", "Розрахувати утримання", "Підібрати співробітників", "Створити платіжну відомість"):
            with self.subTest(button=label):
                self.assertIn(label, text)

    def test_translations(self):
        path = APP / "payroll" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = {row[0]: row for row in csv.reader(stream) if len(row) >= 2}
        self.assertEqual(rows.get("Employee", [None, None])[1], "Співробітник", "existing rows must stay")
        for key in [DOCTYPE] + [doctype for doctype, _c, _r in TABLES.values()]:
            with self.subTest(doctype=key):
                self.assertIn(key, rows)
                self.assertTrue(rows[key][1].strip())
        self.assertEqual(frappe._(DOCTYPE, lang="uk"), "Нарахування зарплати")
        # every label of the document and its tables is translated somewhere in the app
        known = set()
        for csv_path in APP.glob("*/translations/uk.csv"):
            with csv_path.open(encoding="utf-8", newline="") as stream:
                known.update(row[0] for row in csv.reader(stream) if len(row) >= 2 and row[1].strip())
        for doctype in [DOCTYPE] + [doctype for doctype, _c, _r in TABLES.values()]:
            for field in _meta(doctype).fields:
                if field.label and field.fieldtype != "Column Break":
                    with self.subTest(label=field.label):
                        self.assertIn(field.label, known)
