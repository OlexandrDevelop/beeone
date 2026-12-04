# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for SKL-007: Register «Stock In Warehouses» (Accumulation: Balance) — structure, rights, helper.

Source of truth: docs/склад/регістр-запаси-на-складах.md («Структура»). Negative balance control of bins belongs to
SKL-013, totals and indexes to SKL-018: not tested here.
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Stock In Warehouses"
REGISTER_JSON = (
    Path(__file__).resolve().parents[2] / "inventory" / "doctype" / "stock_in_warehouses" / "stock_in_warehouses.json"
)
UK_CSV = Path(__file__).resolve().parents[2] / "inventory" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Комірник", "Менеджер з продажу", "Закупівельник", "Бухгалтер-обліковець", "Керівник"]
NO_READ_ROLES = ["Касир"]

# docs «Структура»: fieldname -> linked DocType
DIMENSIONS = {
    "organization": "Organization",
    "warehouse": "Business Unit",
    "bin": "Storage Bin",
    "item": "Item",
    "item_variant": "Item Variant",
    "batch": "Item Batch",
}
RESTRICTED = {"organization", "warehouse"}


def _data():
    assert REGISTER_JSON.is_file(), f"DocType definition is missing: {REGISTER_JSON}"
    return json.loads(REGISTER_JSON.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _data()["fields"]}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is missing"
    return frappe.get_doc("Register", REGISTER)


class TestSkl007StockInWarehousesStructure(HiveFirmTestCase):
    @contextmanager
    def _user(self, roles, warehouses=()):
        """Session user with the roles and a User Permission on each warehouse."""
        from beeone_app.tests.factories.company import make_user

        user = make_user(roles=list(roles))
        for warehouse in warehouses:
            frappe.get_doc(
                {"doctype": "User Permission", "user": user.name, "allow": "Business Unit", "for_value": warehouse}
            ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            yield user.name
        finally:
            frappe.set_user(previous)

    def _bin_dims(self):
        """Dimensions with a warehouse that has bins, plus two bins of it."""
        from beeone_app.tests.factories.company import make_business_unit, make_organization
        from beeone_app.tests.factories.inventory import make_storage_bin
        from beeone_app.tests.factories.products import make_item

        warehouse = make_business_unit(unit_type="warehouse", use_bins=1).name
        dims = {"organization": make_organization().name, "warehouse": warehouse, "item": make_item().name}
        bin_a = make_storage_bin(warehouse=warehouse).name
        bin_b = make_storage_bin(warehouse=warehouse).name
        return dims, bin_a, bin_b

    # ------------------------------------------------------------------ structure

    def test_register_kind_and_dimensions(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "inventory")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Balance")
        self.assertEqual(reg.register_doctype, REGISTER)
        dims = [row.fieldname for row in reg.fields if row.role == "Dimension"]
        self.assertEqual(dims, list(DIMENSIONS))
        fields = _fields()
        restricted = {row.fieldname: bool(row.restrict_rows) for row in reg.fields}
        for name, doctype in DIMENSIONS.items():
            with self.subTest(dimension=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), doctype)
                self.assertEqual(restricted[name], name in RESTRICTED)

    def test_resource_qty_controlled(self):
        reg = _register()
        resources = [row.fieldname for row in reg.fields if row.role == "Resource"]
        self.assertEqual(resources, ["qty"])
        field = _fields()["qty"]
        self.assertEqual(field["fieldtype"], "Float")
        self.assertEqual(str(field.get("precision")), "3")
        self.assertEqual([row.fieldname for row in reg.control_negative], ["qty"])

    def test_bin_dimension_links_storage_bin(self):
        field = _fields()["bin"]
        self.assertEqual(field["fieldtype"], "Link")
        self.assertEqual(field.get("options"), "Storage Bin")
        self.assertFalse(field.get("reqd"), "an empty bin means «without a bin»")
        for name in ("organization", "warehouse", "item"):
            self.assertTrue(_fields()[name].get("reqd"), name)

    def test_empty_bin_means_without_bin(self):
        from beeone_app.tests.factories.inventory import balance, put_bin_stock

        dims, bin_a, _bin_b = self._bin_dims()
        put_bin_stock(**dims, qty=4)
        put_bin_stock(**dims, qty=6, bin=bin_a)
        self.assertEqual(frappe.db.count(REGISTER, {"item": dims["item"]}), 2)
        self.assertEqual(balance(REGISTER, **dims, bin="")["qty"], 4)
        self.assertEqual(balance(REGISTER, **dims, bin=bin_a)["qty"], 6)
        self.assertEqual(balance(REGISTER, **dims)["qty"], 10)

    # ------------------------------------------------------------------ direct write

    def test_direct_write_forbidden(self):
        from beeone_app.tests.factories.inventory import make_stock_dims

        dims = make_stock_dims()
        doc = frappe.get_doc({"doctype": REGISTER, **dims, "qty": 5})
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"item": dims["item"]}))

    def test_nobody_creates_changes_or_deletes_manually(self):
        from beeone_app.tests.factories.inventory import make_stock_dims, put_bin_stock

        dims = make_stock_dims()
        put_bin_stock(**dims, qty=3)
        name = frappe.db.get_value(REGISTER, {"item": dims["item"]}, "name")
        self.assertTrue(name)
        for permission in _data().get("permissions", []):
            for right in ("write", "create", "delete", "submit", "cancel"):
                self.assertFalse(permission.get(right), f"{right} must not be granted to {permission['role']}")
        for role in [*READ_ROLES, "Адміністратор"]:
            with self.subTest(role=role), self._user([role]):
                self.assertFalse(frappe.has_permission(REGISTER, "create"))
                self.assertFalse(frappe.has_permission(REGISTER, "write", doc=name))
                self.assertFalse(frappe.has_permission(REGISTER, "delete", doc=name))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_doc({"doctype": REGISTER, **dims, "qty": 1}).insert()

    # ------------------------------------------------------------------ helper

    def test_put_bin_stock_balance(self):
        from beeone_app.tests.factories.inventory import balance, put_bin_stock

        dims, bin_a, bin_b = self._bin_dims()
        registrar = put_bin_stock(**dims, qty=7, bin=bin_a)
        self.assertEqual(registrar.doctype, "Register Fixture")
        self.assertEqual(registrar.docstatus, 1)
        self.assertEqual(balance(REGISTER, **dims, bin=bin_a)["qty"], 7)
        self.assertEqual(balance(REGISTER, **dims, bin="")["qty"], 0)
        self.assertEqual(balance(REGISTER, **dims, bin=bin_b)["qty"], 0)
        put_bin_stock(**dims, qty=2, bin=bin_a, movement="expense")
        self.assertEqual(balance(REGISTER, **dims, bin=bin_a)["qty"], 5)

    # ------------------------------------------------------------------ rights

    def test_read_roles_see_rows_and_others_do_not(self):
        from beeone_app.tests.factories.inventory import make_stock_dims, put_bin_stock

        dims = make_stock_dims()
        put_bin_stock(**dims, qty=3)
        name = frappe.db.get_value(REGISTER, {"item": dims["item"]}, "name")
        for role in READ_ROLES:
            with self.subTest(role=role), self._user([role]):
                self.assertTrue(frappe.has_permission(REGISTER, "read", doc=name))
                self.assertEqual(frappe.get_list(REGISTER, filters={"name": name}, pluck="name"), [name])
        for role in NO_READ_ROLES:
            with self.subTest(no_read=role), self._user([role]):
                self.assertFalse(frappe.has_permission(REGISTER, "read"))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_list(REGISTER, filters={"name": name}, pluck="name")

    def test_rls_by_warehouse(self):
        from beeone_app.tests.factories.company import make_business_unit
        from beeone_app.tests.factories.inventory import make_stock_dims, put_bin_stock

        dims_a = make_stock_dims()
        warehouse_b = make_business_unit(unit_type="warehouse").name
        put_bin_stock(**dims_a, qty=1)
        put_bin_stock(**{**dims_a, "warehouse": warehouse_b}, qty=2)
        row_a = frappe.db.get_value(REGISTER, {"item": dims_a["item"], "warehouse": dims_a["warehouse"]}, "name")
        row_b = frappe.db.get_value(REGISTER, {"item": dims_a["item"], "warehouse": warehouse_b}, "name")
        self.assertTrue(row_a and row_b)
        with self._user(["Комірник"], [dims_a["warehouse"]]):
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
            self.assertEqual(visible, [row_a])
            self.assertTrue(frappe.has_permission(REGISTER, "read", doc=row_a))
            self.assertFalse(frappe.has_permission(REGISTER, "read", doc=row_b))
        with self._user(["Комірник"], [dims_a["warehouse"], warehouse_b]):
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
            self.assertEqual(sorted(visible), sorted([row_a, row_b]))

    def test_rls_by_organization(self):
        from beeone_app.tests.factories.company import make_organization, make_user
        from beeone_app.tests.factories.inventory import make_stock_dims, put_bin_stock

        dims_a = make_stock_dims()
        org_b = make_organization().name
        put_bin_stock(**dims_a, qty=1)
        put_bin_stock(**{**dims_a, "organization": org_b}, qty=2)
        row_a = frappe.db.get_value(REGISTER, {"item": dims_a["item"], "organization": dims_a["organization"]}, "name")
        row_b = frappe.db.get_value(REGISTER, {"item": dims_a["item"], "organization": org_b}, "name")
        user = make_user(roles=["Бухгалтер-обліковець"])
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": dims_a["organization"]}
        ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
        finally:
            frappe.set_user(previous)
        self.assertEqual(visible, [row_a])

    # ------------------------------------------------------------------ translations

    def test_uk_translations(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertIn("Запаси на складах", by_source.get(REGISTER, set()))
        for name, field in _fields().items():
            if field["fieldtype"] in ("Section Break", "Column Break", "Tab Break"):
                continue
            label = field.get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertTrue(by_source.get(label), f"no uk translation of the label '{label}'")
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
