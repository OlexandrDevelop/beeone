# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for PRD-003: Register «Customer Orders Register» (Accumulation: Balance) — structure and rights.

Source of truth: docs/продажі/регістр-замовлення-покупців.md («Структура», «Контроль», «Підсумки та
продуктивність»). Who posts movements (posting tasks) and balance reads (PRD-154) are not tested here.
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Customer Orders Register"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "sales" / "doctype" / "customer_orders_register" / "customer_orders_register.json"
UK_CSV = APP / "sales" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Менеджер з продажу", "Комірник", "Бухгалтер-обліковець", "Керівник", "Адміністратор"]
NO_READ_ROLES = ["Касир"]

DIMENSIONS = {
    "organization": "Organization",
    "customer_order": "Customer Order",
    "item": "Item",
    "item_variant": "Item Variant",
}
UK_NAMES = {
    "organization": "Організація",
    "customer_order": "Замовлення покупця",
    "item": "Номенклатура",
    "item_variant": "Характеристика",
    "qty": "Кількість",
    "shipment_date": "Дата відвантаження",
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


class TestPrd003CustomerOrdersRegisterStructure(HiveFirmTestCase):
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

    def _order_and_item(self):
        from beeone_app.tests.factories.products import make_item
        from beeone_app.tests.factories.sales import make_customer_order

        return make_customer_order(), make_item()

    # ------------------------------------------------------------------ structure

    def test_register_kind_balance(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "sales")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Balance")
        self.assertEqual(reg.register_doctype, REGISTER)
        for attr in ("registrar_field", "registrar_type_field", "date_field", "time_field", "direction_field"):
            self.assertTrue(reg.get(attr), f"Register has no {attr}")
            self.assertTrue(frappe.get_meta(REGISTER).has_field(reg.get(attr)), attr)

    def test_dimensions(self):
        reg = _register()
        dims = [row.fieldname for row in reg.fields if row.role == "Dimension"]
        self.assertEqual(dims, list(DIMENSIONS))
        fields = _fields()
        for name, doctype in DIMENSIONS.items():
            with self.subTest(dimension=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), doctype)

    def test_resource_and_attribute(self):
        fields = _fields()
        self.assertEqual(fields["qty"]["fieldtype"], "Float")
        self.assertEqual(str(fields["qty"].get("precision")), "3")
        self.assertEqual(fields["shipment_date"]["fieldtype"], "Date")
        reg = _register()
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Resource"], ["qty"])
        roles = {row.fieldname: row.role for row in reg.fields}
        self.assertNotIn(roles.get("shipment_date"), ("Dimension", "Resource"))

    def test_control_negative_off(self):
        self.assertEqual([row.fieldname for row in _register().control_negative], [])

    def test_organization_restrict_rows(self):
        roles = {row.fieldname: (row.role, bool(row.restrict_rows)) for row in _register().fields}
        for name in DIMENSIONS:
            self.assertEqual(roles[name], ("Dimension", name == "organization"), name)

    def test_totals_mode(self):
        self.assertEqual(_register().totals, "Monthly turnovers + current balance")

    def test_indexes(self):
        from frappe.beeone import db

        table = "tab" + REGISTER
        self.assertTrue(db.index_on(table, ["organization", "customer_order"]))
        self.assertTrue(db.index_on(table, ["item", "item_variant"]))

    # ------------------------------------------------------------------ direct write and factory

    def test_direct_write_forbidden(self):
        order, item = self._order_and_item()
        doc = frappe.get_doc(
            {
                "doctype": REGISTER,
                "organization": order.organization,
                "customer_order": order.name,
                "item": item.name,
                "qty": 5,
            }
        )
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"customer_order": order.name}))

    def test_factory_writes_via_recordset_and_balance(self):
        from beeone_app.tests.factories.sales import make_customer_orders_register_row

        order, item = self._order_and_item()
        registrar = make_customer_orders_register_row(order, item.name, 10)
        self.assertEqual(registrar.docstatus, 1)
        self.assertEqual(_balance(customer_order=order.name, item=item.name)["qty"], 10)
        make_customer_orders_register_row(order, item.name, 4, direction="expense")
        self.assertEqual(_balance(customer_order=order.name, item=item.name)["qty"], 6)
        row = frappe.get_all(
            REGISTER, filters={"customer_order": order.name}, fields=["organization", "item"], limit=1
        )[0]
        self.assertEqual(row.organization, order.organization)
        self.assertEqual(row.item, item.name)

    def test_factory_variant_and_shipment_date(self):
        from beeone_app.tests.factories.products import make_item, make_item_variant
        from beeone_app.tests.factories.sales import make_customer_order, make_customer_orders_register_row

        order = make_customer_order()
        item = make_item(use_variants=1)
        variant = make_item_variant(item=item.name).name
        make_customer_orders_register_row(order, item.name, 3, item_variant=variant, shipment_date="2026-07-01")
        make_customer_orders_register_row(order, item.name, 2)
        self.assertEqual(_balance(customer_order=order.name, item=item.name, item_variant=variant)["qty"], 3)
        self.assertEqual(_balance(customer_order=order.name, item=item.name, item_variant="")["qty"], 2)
        date = frappe.db.get_value(REGISTER, {"customer_order": order.name, "item_variant": variant}, "shipment_date")
        self.assertEqual(str(date), "2026-07-01")

    # ------------------------------------------------------------------ rights

    def test_read_only_roles(self):
        from beeone_app.tests.factories.sales import make_customer_orders_register_row

        order, item = self._order_and_item()
        make_customer_orders_register_row(order, item.name, 7)
        name = frappe.db.get_value(REGISTER, {"customer_order": order.name}, "name")
        self.assertTrue(name)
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
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_doc(
                        {"doctype": REGISTER, "customer_order": order.name, "item": item.name, "qty": 1}
                    ).insert()
        for role in NO_READ_ROLES:
            with self.subTest(no_read=role), self._user([role]):
                self.assertFalse(frappe.has_permission(REGISTER, "read"))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_list(REGISTER, filters={"name": name}, pluck="name")
        self.assertEqual(frappe.db.count(REGISTER, {"customer_order": order.name}), 1)

    def test_rls_restrict_rows_by_organization(self):
        from beeone_app.tests.factories.company import make_user
        from beeone_app.tests.factories.sales import make_customer_order, make_customer_orders_register_row

        order_a, item = self._order_and_item()
        order_b = make_customer_order()
        make_customer_orders_register_row(order_a, item.name, 1)
        make_customer_orders_register_row(order_b, item.name, 2)
        row_a = frappe.db.get_value(REGISTER, {"customer_order": order_a.name}, "name")
        row_b = frappe.db.get_value(REGISTER, {"customer_order": order_b.name}, "name")
        user = make_user(roles=["Менеджер з продажу"])
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": order_a.organization}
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
        self.assertTrue(by_source.get(REGISTER), "no uk translation of the DocType name")
        fields = _fields()
        for name, expected in UK_NAMES.items():
            label = fields[name].get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertIn(expected, by_source.get(label, set()), f"no uk translation of '{label}'")
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
