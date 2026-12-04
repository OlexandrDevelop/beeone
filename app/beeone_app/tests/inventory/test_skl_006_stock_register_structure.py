# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for SKL-006: Register «Stock» (kind Accumulation: Balance) — structure, rights, test helper.

Source of truth: docs/склад/регістр-запаси.md («Структура»). Totals and indexes belong to SKL-017, negative
balance control to SKL-012: not tested here.
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Stock"
STOCK_JSON = Path(__file__).resolve().parents[2] / "inventory" / "doctype" / "stock" / "stock.json"
UK_CSV = Path(__file__).resolve().parents[2] / "inventory" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Комірник", "Менеджер з продажу", "Закупівельник", "Бухгалтер-обліковець", "Керівник"]
NO_READ_ROLES = ["Касир"]

# docs «Структура»: fieldname -> linked DocType
DIMENSIONS = {
    "organization": "Organization",
    "warehouse": "Business Unit",
    "item": "Item",
    "item_variant": "Item Variant",
    "batch": "Item Batch",
    "customer_order": "Customer Order",
    "production_order": "Production Order",
}
RESTRICTED = {"organization", "warehouse"}


def _data():
    assert STOCK_JSON.is_file(), f"DocType definition is missing: {STOCK_JSON}"
    return json.loads(STOCK_JSON.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _data()["fields"]}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is missing"
    return frappe.get_doc("Register", REGISTER)


def _roles(reg):
    return {row.fieldname: (row.role, bool(row.restrict_rows)) for row in reg.fields}


class TestSkl006StockRegisterStructure(HiveFirmTestCase):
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

    # ------------------------------------------------------------------ structure

    def test_register_kind_accumulation_balance(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "inventory")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Balance")
        self.assertEqual(reg.register_doctype, REGISTER)

    def test_dimensions_list(self):
        reg = _register()
        dims = [row.fieldname for row in reg.fields if row.role == "Dimension"]
        self.assertEqual(dims, list(DIMENSIONS))
        fields = _fields()
        for name, doctype in DIMENSIONS.items():
            with self.subTest(dimension=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), doctype)
        roles = _roles(reg)
        for name in DIMENSIONS:
            self.assertEqual(roles[name], ("Dimension", name in RESTRICTED), name)
        # the owner dimensions are required, the rest may be empty
        self.assertTrue(fields["organization"].get("reqd"))
        self.assertTrue(fields["warehouse"].get("reqd"))
        self.assertTrue(fields["item"].get("reqd"))
        for name in ("item_variant", "batch", "customer_order", "production_order"):
            self.assertFalse(fields[name].get("reqd"), name)

    def test_resources_precision(self):
        fields = _fields()
        self.assertEqual(fields["qty"]["fieldtype"], "Float")
        self.assertEqual(str(fields["qty"].get("precision")), "3")
        self.assertEqual(fields["amount"]["fieldtype"], "Currency")
        self.assertEqual(str(fields["amount"].get("precision")), "2")
        roles = _roles(_register())
        self.assertEqual(roles["qty"], ("Resource", False))
        self.assertEqual(roles["amount"], ("Resource", False))
        resources = [r.fieldname for r in _register().fields if r.role == "Resource"]
        self.assertEqual(resources, ["qty", "amount"])

    def test_control_negative_flags(self):
        controlled = [row.fieldname for row in _register().control_negative]
        self.assertIn("qty", controlled)
        self.assertNotIn("amount", controlled)

    def test_service_fields_present(self):
        """The register names its registrar, date and time, direction; a posted record fills them."""
        from beeone_app.tests.factories.inventory import make_stock_dims, put_stock

        reg = _register()
        for attr in ("registrar_field", "registrar_type_field", "date_field", "time_field", "direction_field"):
            self.assertTrue(reg.get(attr), f"Register Stock has no {attr}")
        meta = frappe.get_meta(REGISTER)
        for attr in ("registrar_field", "registrar_type_field", "date_field", "time_field", "direction_field"):
            self.assertTrue(meta.has_field(reg.get(attr)), f"field {reg.get(attr)} is not in DocType Stock")
        dims = make_stock_dims()
        registrar = put_stock(**dims, qty=2, amount=5)
        row = frappe.get_all(REGISTER, filters={reg.registrar_field: registrar.name}, fields=["*"])
        self.assertEqual(len(row), 1)
        row = row[0]
        self.assertEqual(row[reg.registrar_type_field], "Register Fixture")
        self.assertTrue(row[reg.date_field])
        self.assertTrue(row[reg.time_field] is not None)
        self.assertEqual(row[reg.direction_field], "receipt")
        expense = put_stock(**dims, qty=1, movement="expense")
        direction = frappe.db.get_value(REGISTER, {reg.registrar_field: expense.name}, reg.direction_field)
        self.assertEqual(direction, "expense")

    # ------------------------------------------------------------------ direct write

    def test_direct_write_forbidden(self):
        from beeone_app.tests.factories.inventory import make_stock_dims

        dims = make_stock_dims()
        doc = frappe.get_doc({"doctype": REGISTER, **dims, "qty": 5, "amount": 10})
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"item": dims["item"]}))

    def test_nobody_creates_changes_or_deletes_manually(self):
        from beeone_app.tests.factories.inventory import make_stock_dims, put_stock

        dims = make_stock_dims()
        registrar = put_stock(**dims, qty=3)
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
        self.assertEqual(frappe.db.count(REGISTER, {"item": dims["item"], "name": ["!=", name]}), 0)
        self.assertTrue(registrar.name)

    # ------------------------------------------------------------------ helper

    def test_put_stock_creates_balance(self):
        from beeone_app.tests.factories.inventory import balance, make_stock_dims, put_stock

        dims = make_stock_dims()
        registrar = put_stock(**dims, qty=10, amount=250)
        self.assertEqual(registrar.doctype, "Register Fixture")
        self.assertEqual(registrar.docstatus, 1)
        result = balance(REGISTER, **dims)
        self.assertEqual(result["qty"], 10)
        self.assertEqual(result["amount"], 250)

    def test_put_record_expense_reduces_balance(self):
        from beeone_app.tests.factories.inventory import balance, make_stock_dims, put_record, put_stock

        dims = make_stock_dims()
        put_stock(**dims, qty=10, amount=250)
        put_record(REGISTER, "expense", qty=4, amount=100, **dims)
        result = balance(REGISTER, **dims)
        self.assertEqual(result["qty"], 6)
        self.assertEqual(result["amount"], 150)

    def test_put_record_rejects_unknown_movement(self):
        from beeone_app.tests.factories.inventory import make_stock_dims, put_record

        with self.assertRaises(ValueError):
            put_record(REGISTER, "transfer", qty=1, **make_stock_dims())

    def test_free_and_reserve_are_separate_keys(self):
        from beeone_app.tests.factories.inventory import balance, make_stock_dims, put_stock
        from beeone_app.tests.factories.sales import make_customer_order

        dims = make_stock_dims()
        order = make_customer_order().name
        put_stock(**dims, qty=10, amount=250)
        put_stock(**dims, qty=3, amount=75, customer_order=order)
        free = balance(REGISTER, **dims, customer_order="")
        reserved = balance(REGISTER, **dims, customer_order=order)
        self.assertEqual((free["qty"], free["amount"]), (10, 250))
        self.assertEqual((reserved["qty"], reserved["amount"]), (3, 75))
        self.assertEqual(balance(REGISTER, **dims)["qty"], 13)

    def test_production_order_reserve_is_separate_key(self):
        from beeone_app.tests.factories.inventory import balance, make_stock_dims, put_stock
        from beeone_app.tests.factories.manufacturing import make_production_order

        dims = make_stock_dims()
        order = make_production_order().name
        put_stock(**dims, qty=8)
        put_stock(**dims, qty=2, production_order=order)
        free = balance(REGISTER, **dims, customer_order="", production_order="")
        reserved = balance(REGISTER, **dims, production_order=order)
        self.assertEqual(free["qty"], 8)
        self.assertEqual(reserved["qty"], 2)

    def test_variant_and_batch_are_keys(self):
        from beeone_app.tests.factories.inventory import balance, make_stock_dims, put_stock
        from beeone_app.tests.factories.products import make_item

        dims = make_stock_dims()
        item = make_item(use_variants=1, use_batches=1)
        dims["item"] = item.name
        from beeone_app.tests.factories.products import make_item_batch, make_item_variant

        variant = make_item_variant(item=item.name).name
        batch = make_item_batch(item=item.name).name
        put_stock(**dims, qty=5)
        put_stock(**dims, qty=7, item_variant=variant, batch=batch)
        self.assertEqual(balance(REGISTER, **dims, item_variant="", batch="")["qty"], 5)
        self.assertEqual(balance(REGISTER, **dims, item_variant=variant, batch=batch)["qty"], 7)

    def test_fixture_removed_after_suite(self):
        """Records of the helper registrar and of the register go away with the rollback of the test."""
        from beeone_app.tests.factories.inventory import make_stock_dims, put_stock

        dims = make_stock_dims()
        registrar = put_stock(**dims, qty=1)
        self.assertTrue(frappe.db.exists("Register Fixture", registrar.name))
        self.assertTrue(frappe.db.exists(REGISTER, {"item": dims["item"]}))
        frappe.db.rollback()
        self.assertFalse(frappe.db.exists("Register Fixture", registrar.name))
        self.assertFalse(frappe.db.exists(REGISTER, {"item": dims["item"]}))
        self.assertTrue(frappe.db.exists("DocType", "Register Fixture"))
        self.assertEqual(frappe.db.get_value("DocType", "Register Fixture", "custom"), 1)

    # ------------------------------------------------------------------ rights

    def test_read_roles_see_rows_and_others_do_not(self):
        from beeone_app.tests.factories.inventory import make_stock_dims, put_stock

        dims = make_stock_dims()
        put_stock(**dims, qty=3)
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

    def test_rls_restrict_rows_by_warehouse(self):
        from beeone_app.tests.factories.company import make_business_unit
        from beeone_app.tests.factories.inventory import make_stock_dims, put_stock

        dims_a = make_stock_dims()
        warehouse_b = make_business_unit(unit_type="warehouse").name
        dims_b = {**dims_a, "warehouse": warehouse_b}
        put_stock(**dims_a, qty=1)
        put_stock(**dims_b, qty=2)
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

    def test_rls_restrict_rows_by_organization(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.inventory import make_stock_dims, put_stock

        dims_a = make_stock_dims()
        org_b = make_organization().name
        put_stock(**dims_a, qty=1)
        put_stock(**{**dims_a, "organization": org_b}, qty=2)
        row_a = frappe.db.get_value(REGISTER, {"item": dims_a["item"], "organization": dims_a["organization"]}, "name")
        row_b = frappe.db.get_value(REGISTER, {"item": dims_a["item"], "organization": org_b}, "name")
        from beeone_app.tests.factories.company import make_user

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
        self.assertTrue(by_source.get(REGISTER), "no uk translation of the DocType name 'Stock'")
        self.assertIn("Запаси", by_source[REGISTER])
        self.assertIn("Замовлення покупця", by_source.get("Customer Order", set()))
        self.assertIn("Замовлення на виробництво", by_source.get("Production Order", set()))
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
