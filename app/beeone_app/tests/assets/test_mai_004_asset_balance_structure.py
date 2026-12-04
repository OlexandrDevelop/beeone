# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for MAI-004: Register «Asset Balance» (Accumulation: Balance) — structure and rights.

Source of truth: docs/майно/регістр-майно.md («Структура», «Контроль», «Підсумки та продуктивність»).
The task spec names other fields (`fixed_asset`, `initial_cost`, `accumulated_depreciation`, `net_book_value`);
the docs win: dimensions organization, asset, department, responsible; resources cost, depreciation, qty(15,3);
the net book value is computed (cost − depreciation), not stored. The spec's `make_asset_balance_entry`
factory is kept. The controls of the movements (cost ≥ 0, qty in {0, 1}, depreciation ≤ cost) and the
documents that write the register belong to other tasks.
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Asset Balance"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "assets" / "doctype" / "asset_balance" / "asset_balance.json"
UK_CSV = APP / "assets" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Бухгалтер-обліковець", "Керівник"]
NO_READ_ROLES = ["Менеджер з продажу"]

DIMENSIONS = ["organization", "asset", "department", "responsible"]
RESOURCES = ["cost", "depreciation", "qty"]
UK_NAMES = {
    "organization": "Організація",
    "asset": "Майно",
    "department": "Підрозділ",
    "responsible": "МВО",
    "cost": "Первісна вартість",
    "depreciation": "Накопичений знос",
    "qty": "Кількість",
}


def _data():
    assert JSON_PATH.is_file(), f"DocType definition is missing: {JSON_PATH}"
    return json.loads(JSON_PATH.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _data()["fields"]}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is missing"
    return frappe.get_doc("Register", REGISTER)


def _balance(**dims):
    from beeone_app.tests.factories.inventory import balance

    return balance(REGISTER, **dims)


def _entry(**values):
    from beeone_app.tests.factories.assets import make_asset_balance_entry

    return make_asset_balance_entry(**values)


def _rows(**filters):
    return frappe.get_all(
        REGISTER,
        filters=filters,
        fields=["name", "organization", "asset", "department", "responsible", "cost", "depreciation", "qty",
                "posting_date"],
        order_by=None,
        limit=0,
    )


class TestMai004AssetBalanceStructure(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_currency

        settings = frappe.get_doc("BeeOne Settings")
        if not settings.accounting_currency:
            settings.accounting_currency = make_currency().name
        if not settings.accounting_start_date:
            settings.accounting_start_date = "2026-01-01"
        settings.use_fixed_assets = 1
        settings.save(ignore_permissions=True)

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

    def test_asset_balance_is_balance(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "assets")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Balance")
        self.assertEqual(reg.register_doctype, REGISTER)
        for attr in ("registrar_field", "registrar_type_field", "date_field", "time_field", "direction_field"):
            self.assertTrue(reg.get(attr), f"Register has no {attr}")
            self.assertTrue(frappe.get_meta(REGISTER).has_field(reg.get(attr)), attr)

    def test_dimensions_resources(self):
        reg = _register()
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Dimension"], DIMENSIONS)
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Resource"], RESOURCES)
        fields = _fields()
        expected = {
            "organization": "Organization",
            "asset": "Fixed Asset",
            "department": "Business Unit",
            "responsible": "Employee",
        }
        for name, target in expected.items():
            with self.subTest(dimension=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), target)
        for name in ("organization", "asset"):
            self.assertTrue(fields[name].get("reqd"), f"{name} must be mandatory")
        for name in ("department", "responsible"):
            self.assertFalse(fields[name].get("reqd"), f"{name} may be empty")
        for name in ("cost", "depreciation"):
            with self.subTest(resource=name):
                self.assertEqual(fields[name]["fieldtype"], "Currency")
                self.assertEqual(str(fields[name].get("precision")), "2")
        self.assertIn(fields["qty"]["fieldtype"], ("Float", "Currency"))
        self.assertEqual(str(fields["qty"].get("precision")), "3")

    def test_spec_fields_absent_and_net_value_not_stored(self):
        """The task spec fields conflict with the docs; the net book value is computed, not stored."""
        fields = _fields()
        for name in ("fixed_asset", "initial_cost", "accumulated_depreciation", "net_book_value"):
            self.assertNotIn(name, fields)

    def test_control_and_totals(self):
        reg = _register()
        controlled = {row.fieldname for row in reg.control_negative}
        self.assertTrue({"cost", "qty"} <= controlled, f"cost and qty must be controlled, got {controlled}")
        self.assertEqual(reg.totals, "Monthly turnovers + current balance")

    def test_restricted_by_organization(self):
        restricted = {row.fieldname for row in _register().fields if row.restrict_rows}
        self.assertEqual(restricted, {"organization"})

    def test_index_present(self):
        from frappe.beeone import db

        reg = _register()
        self.assertTrue(db.index_on("tab" + REGISTER, ["organization", "asset", reg.date_field]))

    # ------------------------------------------------------------------ movements and factory

    def test_factory_entry(self):
        from beeone_app.tests.factories.assets import make_fixed_asset
        from beeone_app.tests.factories.company import make_business_unit, make_organization
        from beeone_app.tests.factories.payroll import make_employee

        organization = make_organization().name
        asset = make_fixed_asset().name
        department = make_business_unit(unit_type="department").name
        employee = make_employee(organization=organization).name
        registrar = _entry(
            organization=organization,
            asset=asset,
            department=department,
            responsible=employee,
            cost=12000.5,
            depreciation=500,
            qty=1,
            date="2026-03-15",
        )
        self.assertTrue(registrar.name)
        rows = _rows(asset=asset)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row.organization, row.department, row.responsible), (organization, department, employee))
        self.assertEqual((row.cost, row.depreciation, row.qty), (12000.5, 500, 1))
        self.assertEqual(str(row.posting_date), "2026-03-15")
        self.assertEqual(_balance(asset=asset), {"cost": 12000.5, "depreciation": 500.0, "qty": 1.0})

    def test_factory_defaults(self):
        registrar = _entry()
        self.assertTrue(registrar.name)
        rows = frappe.get_all(
            REGISTER,
            filters={"registrar": registrar.name},
            fields=["organization", "asset", "department", "responsible", "cost", "depreciation", "qty"],
            limit=0,
        )
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0].organization and rows[0].asset)
        self.assertFalse(rows[0].department)
        self.assertFalse(rows[0].responsible)
        self.assertEqual(rows[0].qty, 1)

    def test_receipt_and_expense_balance(self):
        from beeone_app.tests.factories.assets import make_fixed_asset
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        asset = make_fixed_asset().name
        _entry(organization=organization, asset=asset, cost=1000, depreciation=100, qty=1)
        _entry(organization=organization, asset=asset, cost=0, depreciation=50, qty=0)
        self.assertEqual(_balance(asset=asset), {"cost": 1000.0, "depreciation": 150.0, "qty": 1.0})
        _entry(organization=organization, asset=asset, cost=1000, depreciation=150, qty=1, movement="expense")
        self.assertEqual(_balance(asset=asset), {"cost": 0.0, "depreciation": 0.0, "qty": 0.0})

    def test_empty_department_and_responsible_selected(self):
        from beeone_app.tests.factories.assets import make_fixed_asset
        from beeone_app.tests.factories.company import make_business_unit, make_organization

        organization = make_organization().name
        asset = make_fixed_asset().name
        department = make_business_unit(unit_type="department").name
        _entry(organization=organization, asset=asset, department=department, cost=300)
        _entry(organization=organization, asset=asset, cost=200)
        self.assertEqual(_balance(asset=asset, department=department)["cost"], 300)
        self.assertEqual(_balance(asset=asset, department="")["cost"], 200)
        self.assertEqual(_balance(asset=asset, responsible="")["cost"], 500)

    # ------------------------------------------------------------------ rights

    def test_rls_by_organization(self):
        from beeone_app.tests.factories.company import make_organization, make_user

        org_a = make_organization().name
        org_b = make_organization().name
        _entry(organization=org_a)
        _entry(organization=org_b)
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
        _entry(organization=organization)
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
        from beeone_app.tests.factories.assets import make_fixed_asset
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        doc = frappe.get_doc(
            {
                "doctype": REGISTER,
                "organization": organization,
                "asset": make_fixed_asset().name,
                "cost": 10,
                "qty": 1,
            }
        )
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(_rows(organization=organization))

    # ------------------------------------------------------------------ platform and translations

    def test_desk_entry(self):
        from beeone_app.assets.platform import DESK

        names = [item if isinstance(item, str) else item.get("doctype") for item in DESK["assets"]]
        self.assertIn(REGISTER, names)

    def test_permission_hooks(self):
        self.assertIn(
            "beeone_app.assets.doctype.asset_balance.asset_balance.has_permission",
            frappe.get_hooks("has_permission").get(REGISTER, []),
        )
        self.assertIn(
            "beeone_app.assets.doctype.asset_balance.asset_balance.permission_query_conditions",
            frappe.get_hooks("permission_query_conditions").get(REGISTER, []),
        )

    def test_titles_uk(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertIn("Майно", by_source.get(REGISTER, set()))
        fields = _fields()
        for name, expected in UK_NAMES.items():
            label = fields[name].get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertIn(expected, by_source.get(label, set()), f"no uk translation of '{label}'")
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
