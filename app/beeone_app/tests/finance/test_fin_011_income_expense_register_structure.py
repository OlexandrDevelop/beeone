# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for FIN-011: Register «Income Expense» (Accumulation: Turnover) — structure and rights.

Source of truth: docs/фінанси/регістр-доходи-і-витрати.md («Структура», «Контроль», «Підсумки та продуктивність»).
The task spec lists other dimensions and resources (`unit`, `amount`, `amount_vat`, `document_type`, `document_name`);
the docs win: dimensions organization, department, business_line, income_expense_item, order; resources income, expense.
The movements of documents and the service-class rule of the item (FIN-016/FIN-300+) belong to other tasks.
"""

import csv
from beeone_app.tests.base import desk_names
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Income Expense"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "finance" / "doctype" / "income_expense" / "income_expense.json"
UK_CSV = APP / "finance" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Бухгалтер-обліковець", "Керівник"]
NO_READ_ROLES = ["Менеджер з продажу"]

DIMENSIONS = ["organization", "department", "business_line", "income_expense_item", "order"]
UK_NAMES = {
    "organization": "Організація",
    "department": "Підрозділ",
    "business_line": "Напрям діяльності",
    "income_expense_item": "Стаття доходів і витрат",
    "order": "Замовлення",
    "income": "Доходи",
    "expense": "Витрати",
}


def _data():
    assert JSON_PATH.is_file(), f"DocType definition is missing: {JSON_PATH}"
    return json.loads(JSON_PATH.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _data()["fields"]}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is missing"
    return frappe.get_doc("Register", REGISTER)


def _entry(**values):
    from beeone_app.tests.factories.finance import make_income_expense_entry

    return make_income_expense_entry(**values)


def _rows(**filters):
    return frappe.get_all(
        REGISTER,
        filters=filters,
        fields=["name", "organization", "department", "business_line", "income_expense_item", "order_type", "order",
                "income", "expense", "posting_date"],
        order_by=None,
        limit=0,
    )


def _totals(**dims):
    from beeone_app.tests.factories.inventory import balance

    return balance(REGISTER, **dims)


class TestFin011IncomeExpenseRegisterStructure(HiveFirmTestCase):
    @contextmanager
    def _user(self, roles):
        from beeone_app.tests.factories.company import make_user

        user = make_user(roles=list(roles))
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            yield user.name
        finally:
            frappe.set_user(previous)

    # ------------------------------------------------------------------ structure

    def test_register_is_turnover(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "finance")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Turnover")
        self.assertEqual(reg.register_doctype, REGISTER)
        for attr in ("registrar_field", "registrar_type_field", "line_no_field", "date_field", "time_field", "direction_field"):
            self.assertTrue(reg.get(attr), f"Register has no {attr}")
            self.assertTrue(frappe.get_meta(REGISTER).has_field(reg.get(attr)), attr)

    def test_dimensions_exist(self):
        reg = _register()
        dims = [row.fieldname for row in reg.fields if row.role == "Dimension"]
        self.assertEqual(dims, DIMENSIONS)
        fields = _fields()
        expected = {
            "organization": "Organization",
            "department": "Business Unit",
            "business_line": "Business Line",
            "income_expense_item": "Income Expense Item",
        }
        for name, target in expected.items():
            with self.subTest(dimension=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), target)
        self.assertEqual(fields["order"]["fieldtype"], "Dynamic Link")
        self.assertEqual(fields["order"].get("options"), "order_type")
        self.assertIn("order_type", fields)
        for name in ("organization", "business_line", "income_expense_item"):
            self.assertTrue(fields[name].get("reqd"), f"{name} must be mandatory")
        for name in ("department", "order"):
            self.assertFalse(fields[name].get("reqd"), f"{name} may be empty")

    def test_resources_exist(self):
        fields = _fields()
        for name in ("income", "expense"):
            with self.subTest(resource=name):
                self.assertEqual(fields[name]["fieldtype"], "Currency")
                self.assertEqual(str(fields[name].get("precision")), "2")
                self.assertFalse(fields[name].get("reqd"))
        reg = _register()
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Resource"], ["income", "expense"])

    def test_no_control_and_turnover_totals(self):
        reg = _register()
        self.assertEqual(len(reg.control_negative), 0, "the register has no balance control")
        self.assertEqual(reg.totals, "Monthly turnovers")

    def test_spec_fields_absent(self):
        """The task spec fields conflict with the docs and are not part of the register."""
        fields = _fields()
        for name in ("unit", "amount", "amount_vat", "document_type", "document_name"):
            self.assertNotIn(name, fields)

    def test_restricted_by_organization(self):
        restricted = {row.fieldname for row in _register().fields if row.restrict_rows}
        self.assertEqual(restricted, {"organization"})

    def test_index_present(self):
        from frappe.beeone import db

        reg = _register()
        self.assertTrue(
            db.index_on("tab" + REGISTER, ["organization", "business_line", "income_expense_item", reg.date_field])
        )

    # ------------------------------------------------------------------ movements

    def test_factory_make_entry(self):
        from beeone_app.tests.factories.company import make_business_unit, make_organization
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

        organization = make_organization().name
        department = make_business_unit(unit_type="department").name
        line = make_business_line().name
        item = make_income_expense_item().name
        registrar = _entry(
            organization=organization,
            department=department,
            business_line=line,
            income_expense_item=item,
            income=120.5,
            expense=20,
            date="2026-03-15",
        )
        self.assertTrue(registrar.name)
        rows = _rows(organization=organization)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row.department, row.business_line, row.income_expense_item), (department, line, item))
        self.assertEqual((row.income, row.expense), (120.5, 20))
        self.assertEqual(str(row.posting_date), "2026-03-15")

    def test_factory_defaults(self):
        registrar = _entry()
        self.assertTrue(registrar.name)
        row = frappe.get_all(REGISTER, filters={"registrar": registrar.name}, fields=["organization", "business_line",
                             "income_expense_item", "department", "order", "income", "expense"], limit=0)
        self.assertEqual(len(row), 1)
        self.assertTrue(row[0].organization and row[0].business_line and row[0].income_expense_item)
        self.assertFalse(row[0].department)
        self.assertFalse(row[0].order)

    def test_negative_amounts_are_storno(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        _entry(organization=organization, income=500)
        _entry(organization=organization, income=-200, expense=-30)
        _entry(organization=organization, expense=80)
        self.assertEqual(_totals(organization=organization), {"income": 300.0, "expense": 50.0})

    def test_order_dimension_both_kinds_and_empty(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.manufacturing import make_production_order
        from beeone_app.tests.factories.sales import make_customer_order

        organization = make_organization().name
        sale = make_customer_order(organization=organization)
        production = make_production_order(organization=organization)
        _entry(organization=organization, order_type="Customer Order", order=sale.name, income=10)
        _entry(organization=organization, order_type="Production Order", order=production.name, income=20)
        _entry(organization=organization, income=5)
        self.assertEqual(_totals(organization=organization, order=sale.name)["income"], 10)
        self.assertEqual(_totals(organization=organization, order=production.name)["income"], 20)
        self.assertEqual(_totals(organization=organization, order="")["income"], 5)
        types = {row.order: row.order_type for row in _rows(organization=organization) if row.order}
        self.assertEqual(types, {sale.name: "Customer Order", production.name: "Production Order"})

    def test_order_type_limited_to_orders(self):
        fields = _fields()
        self.assertEqual(fields["order_type"]["fieldtype"], "Link")
        self.assertEqual(fields["order_type"].get("options"), "DocType")
        from beeone_app.tests.factories.company import make_organization

        with self.assertRaises(frappe.ValidationError):
            _entry(organization=make_organization().name, order_type="Organization", order="x", income=1)

    # ------------------------------------------------------------------ rights

    def test_rls_by_organization(self):
        from beeone_app.tests.factories.company import make_organization, make_user

        org_a = make_organization().name
        org_b = make_organization().name
        _entry(organization=org_a, income=1)
        _entry(organization=org_b, income=2)
        row_a = _rows(organization=org_a)[0].name
        row_b = _rows(organization=org_b)[0].name
        user = make_user(roles=["Бухгалтер-обліковець"])
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": org_a}
        ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
        finally:
            frappe.set_user(previous)
        self.assertEqual(visible, [row_a])

    def test_read_only_roles(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        _entry(organization=organization, income=100)
        name = _rows(organization=organization)[0].name
        for permission in _data().get("permissions", []):
            for right in ("write", "create", "delete", "submit", "cancel"):
                self.assertFalse(permission.get(right), f"{right} must not be granted to {permission['role']}")
        for role in READ_ROLES:
            with self.subTest(role=role), self._user([role]):
                self.assertTrue(frappe.has_permission(REGISTER, "read", doc=name))
                self.assertEqual(frappe.get_list(REGISTER, filters={"name": name}, pluck="name"), [name])
                self.assertFalse(frappe.has_permission(REGISTER, "create"))
                self.assertFalse(frappe.has_permission(REGISTER, "write", doc=name))
                self.assertFalse(frappe.has_permission(REGISTER, "delete", doc=name))
        for role in NO_READ_ROLES:
            with self.subTest(no_read=role), self._user([role]):
                self.assertFalse(frappe.has_permission(REGISTER, "read"))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_list(REGISTER, filters={"name": name}, pluck="name")
        self.assertEqual(len(_rows(organization=organization)), 1)

    def test_direct_write_forbidden(self):
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        doc = frappe.get_doc(
            {
                "doctype": REGISTER,
                "organization": organization,
                "business_line": make_business_line().name,
                "income_expense_item": make_income_expense_item().name,
                "income": 10,
            }
        )
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(_rows(organization=organization))

    # ------------------------------------------------------------------ platform and translations

    def test_desk_entry(self):
        from beeone_app.finance.platform import DESK

        self.assertIn(REGISTER, desk_names(DESK["finance"]))

    def test_permission_hooks(self):
        hooks = frappe.get_hooks()
        self.assertIn(
            "beeone_app.finance.doctype.income_expense.income_expense.has_permission",
            frappe.get_hooks("has_permission").get(REGISTER, []),
        )
        self.assertIn(
            "beeone_app.finance.doctype.income_expense.income_expense.permission_query_conditions",
            frappe.get_hooks("permission_query_conditions").get(REGISTER, []),
        )
        self.assertTrue(hooks)

    def test_titles_uk(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertIn("Доходи і витрати", by_source.get(REGISTER, set()))
        fields = _fields()
        for name, expected in UK_NAMES.items():
            label = fields[name].get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertIn(expected, by_source.get(label, set()), f"no uk translation of '{label}'")
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
