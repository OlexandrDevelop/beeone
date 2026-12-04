# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for SKL-008: Register «Stock To Receive» (Accumulation: Balance) — structure, rights, helper.

Source of truth: docs/склад/регістр-запаси-до-отримання.md («Структура», «Контроль»). The control «перевищує очікувану» belongs to SKL-014, totals and indexes to SKL-018: not tested here.

Decisions on gaps of the docs/spec (the task's handoff records them):
- A Dynamic Link needs a type field; the docs name none, so it is the service dimension ``basis_document_type``
  (Link DocType), as ``settlement_document_type`` in the settlement registers. It is not in the docs list of
  dimensions, so the list is checked with it filtered out.
- The type whitelist is checked through ``BASIS_DOCUMENT_TYPES`` in stock_to_receive.py and ``validate()``: the
  DocTypes Stock Transfer, Customer Return and Stock Surplus may not exist yet, so no record is created for them.
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Stock To Receive"
APP = Path(__file__).resolve().parents[2]
REGISTER_JSON = APP / "inventory" / "doctype" / "stock_to_receive" / "stock_to_receive.json"
UK_CSV = APP / "inventory" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Комірник", "Менеджер з продажу", "Закупівельник", "Бухгалтер-обліковець", "Керівник"]
NO_READ_ROLES = ["Касир"]

DIMENSIONS = ["organization", "warehouse", "basis_document", "item", "item_variant", "batch"]
LINKS = {
    "organization": "Organization",
    "warehouse": "Business Unit",
    "item": "Item",
    "item_variant": "Item Variant",
    "batch": "Item Batch",
}
RESTRICTED = {"organization", "warehouse"}
BASIS_TYPES = {"Purchase Receipt", "Stock Transfer", "Customer Return", "Stock Surplus"}


def _data():
    assert REGISTER_JSON.is_file(), f"DocType definition is missing: {REGISTER_JSON}"
    return json.loads(REGISTER_JSON.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _data()["fields"]}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is missing"
    return frappe.get_doc("Register", REGISTER)


def _receipt():
    from beeone_app.tests.factories.purchases import make_purchase_receipt

    return make_purchase_receipt().name


class TestSkl008StockToReceiveStructure(HiveFirmTestCase):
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

    def _dims(self, **override):
        from beeone_app.tests.factories.inventory import make_stock_dims

        dims = make_stock_dims()
        dims["basis_document"] = _receipt()
        dims.update(override)
        return dims

    # ------------------------------------------------------------------ structure

    def test_dimensions_and_resource(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "inventory")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Balance")
        self.assertEqual(reg.register_doctype, REGISTER)
        dims = [row.fieldname for row in reg.fields if row.role == "Dimension" and row.fieldname != "basis_document_type"]
        self.assertEqual(dims, DIMENSIONS)
        resources = [row.fieldname for row in reg.fields if row.role == "Resource"]
        self.assertEqual(resources, ["qty"])
        fields = _fields()
        restricted = {row.fieldname: bool(row.restrict_rows) for row in reg.fields}
        for name, doctype in LINKS.items():
            with self.subTest(dimension=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), doctype)
        for name in DIMENSIONS:
            with self.subTest(restrict_rows=name):
                self.assertEqual(restricted[name], name in RESTRICTED)
        self.assertEqual(fields["basis_document"]["fieldtype"], "Dynamic Link")
        self.assertEqual(fields["basis_document"].get("options"), "basis_document_type")
        self.assertEqual(fields["basis_document_type"]["fieldtype"], "Link")
        self.assertEqual(fields["basis_document_type"].get("options"), "DocType")
        self.assertEqual(fields["qty"]["fieldtype"], "Float")
        self.assertEqual(str(fields["qty"].get("precision")), "3")

    def test_basis_document_allowed_types(self):
        from beeone_app.inventory.doctype.stock_to_receive.stock_to_receive import BASIS_DOCUMENT_TYPES

        self.assertEqual(set(BASIS_DOCUMENT_TYPES), BASIS_TYPES)
        self.assertEqual(len(BASIS_DOCUMENT_TYPES), len(BASIS_TYPES))
        for doctype in sorted(BASIS_TYPES):
            with self.subTest(allowed=doctype):
                frappe.get_doc(
                    {"doctype": REGISTER, "basis_document_type": doctype, "basis_document": "any"}
                ).validate()
        for doctype in ("Item", "Customer Order", "Stock", "Sales Shipment"):
            with self.subTest(rejected=doctype):
                doc = frappe.get_doc({"doctype": REGISTER, "basis_document_type": doctype, "basis_document": "any"})
                with self.assertRaises(frappe.ValidationError):
                    doc.validate()

    def test_control_negative_on_qty(self):
        self.assertEqual([row.fieldname for row in _register().control_negative], ["qty"])

    # ------------------------------------------------------------------ direct write

    def test_direct_write_forbidden(self):
        dims = self._dims()
        doc = frappe.get_doc({"doctype": REGISTER, **dims, "basis_document_type": "Purchase Receipt", "qty": 5})
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"item": dims["item"]}))

    def test_nobody_creates_changes_or_deletes_manually(self):
        from beeone_app.tests.factories.inventory import put_to_receive

        dims = self._dims()
        put_to_receive(**dims, qty=3)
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

    # ------------------------------------------------------------------ helper

    def test_put_to_receive_balance(self):
        from beeone_app.tests.factories.inventory import balance, put_to_receive

        dims = self._dims()
        other = _receipt()
        registrar = put_to_receive(**dims, qty=3)
        self.assertEqual(registrar.doctype, "Register Fixture")
        self.assertEqual(registrar.docstatus, 1)
        self.assertEqual(balance(REGISTER, **dims)["qty"], 3)
        self.assertEqual(balance(REGISTER, **{**dims, "basis_document": other})["qty"], 0)
        put_to_receive(**dims, qty=1, movement="expense")
        self.assertEqual(balance(REGISTER, **dims)["qty"], 2)

    # ------------------------------------------------------------------ rights

    def test_read_roles_see_rows_and_others_do_not(self):
        from beeone_app.tests.factories.inventory import put_to_receive

        dims = self._dims()
        put_to_receive(**dims, qty=3)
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
        from beeone_app.tests.factories.inventory import put_to_receive

        dims_a = self._dims()
        warehouse_b = make_business_unit(unit_type="warehouse").name
        put_to_receive(**dims_a, qty=1)
        put_to_receive(**{**dims_a, "warehouse": warehouse_b}, qty=2)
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
        from beeone_app.tests.factories.inventory import put_to_receive

        dims_a = self._dims()
        org_b = make_organization().name
        put_to_receive(**dims_a, qty=1)
        put_to_receive(**{**dims_a, "organization": org_b}, qty=2)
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
        self.assertIn("Запаси до отримання", by_source.get(REGISTER, set()))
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
