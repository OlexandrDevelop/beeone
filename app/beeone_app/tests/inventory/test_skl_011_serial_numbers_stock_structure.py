# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for SKL-011: Register «Serial Numbers Stock» (Accumulation: Balance) — structure, rights, helper.

Source of truth: docs/склад/регістр-серійні-номери.md («Призначення», «Структура»). The control «absent from
stock» / «already in stock» belongs to SKL-016, totals and indexes to SKL-017: not tested here.
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Serial Numbers Stock"
REGISTER_JSON = (
    Path(__file__).resolve().parents[2]
    / "inventory"
    / "doctype"
    / "serial_numbers_stock"
    / "serial_numbers_stock.json"
)
UK_CSV = Path(__file__).resolve().parents[2] / "inventory" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Комірник", "Менеджер з продажу", "Закупівельник", "Бухгалтер-обліковець", "Керівник"]
NO_READ_ROLES = ["Касир"]

# docs «Структура»: fieldname -> linked DocType
DIMENSIONS = {
    "organization": "Organization",
    "serial_number": "Serial Number",
    "warehouse": "Business Unit",
    "bin": "Storage Bin",
}
RESTRICTED = {"organization", "warehouse"}
STATES = ["in_stock", "shipped", "written_off"]


def _data():
    assert REGISTER_JSON.is_file(), f"DocType definition is missing: {REGISTER_JSON}"
    return json.loads(REGISTER_JSON.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _data()["fields"]}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is missing"
    return frappe.get_doc("Register", REGISTER)


class TestSkl011SerialNumbersStockStructure(HiveFirmTestCase):
    @contextmanager
    def _user(self, roles, warehouses=()):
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

    def _dims(self):
        from beeone_app.tests.factories.company import make_business_unit, make_organization
        from beeone_app.tests.factories.products import make_serial_number

        frappe.db.set_single_value("BeeOne Settings", "use_serial_numbers", 1)
        return {
            "organization": make_organization().name,
            "serial_number": make_serial_number().name,
            "warehouse": make_business_unit(unit_type="warehouse").name,
        }

    # ------------------------------------------------------------------ structure

    def test_register_kind_accumulation_balance(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "inventory")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Balance")
        self.assertEqual(reg.register_doctype, REGISTER)

    def test_dimensions_and_resource(self):
        reg = _register()
        dims = [row.fieldname for row in reg.fields if row.role == "Dimension"]
        self.assertEqual(dims, [*DIMENSIONS, "state"])
        fields = _fields()
        for name, doctype in DIMENSIONS.items():
            with self.subTest(dimension=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), doctype)
        restricted = {row.fieldname: bool(row.restrict_rows) for row in reg.fields if row.role == "Dimension"}
        for name in [*DIMENSIONS, "state"]:
            self.assertEqual(restricted[name], name in RESTRICTED, name)
        for name in ("organization", "serial_number", "state"):
            self.assertTrue(fields[name].get("reqd"), name)
        for name in ("warehouse", "bin"):
            self.assertFalse(fields[name].get("reqd"), name)
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Resource"], ["qty"])
        self.assertEqual(fields["qty"]["fieldtype"], "Int")

    def test_state_options(self):
        field = _fields()["state"]
        self.assertEqual(field["fieldtype"], "Select")
        self.assertEqual(str(field["options"]).split("\n"), STATES)
        self.assertNotIn("unknown", field["options"])

    def test_warehouse_may_be_empty(self):
        from beeone_app.tests.factories.inventory import balance, put_serial

        dims = self._dims()
        put_serial(dims["organization"], dims["serial_number"], "shipped")
        self.assertEqual(
            balance(REGISTER, serial_number=dims["serial_number"], warehouse="", state="shipped")["qty"], 1
        )

    def test_control_negative_on_qty(self):
        self.assertEqual([row.fieldname for row in _register().control_negative], ["qty"])

    # ------------------------------------------------------------------ direct write

    def test_direct_write_forbidden(self):
        dims = self._dims()
        doc = frappe.get_doc({"doctype": REGISTER, **dims, "state": "in_stock", "qty": 1})
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"serial_number": dims["serial_number"]}))

    def test_nobody_creates_changes_or_deletes_manually(self):
        from beeone_app.tests.factories.inventory import put_serial

        dims = self._dims()
        put_serial(dims["organization"], dims["serial_number"], "in_stock", dims["warehouse"])
        name = frappe.db.get_value(REGISTER, {"serial_number": dims["serial_number"]}, "name")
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
                    frappe.get_doc({"doctype": REGISTER, **dims, "state": "in_stock", "qty": 1}).insert()

    # ------------------------------------------------------------------ helper

    def test_put_serial_in_stock(self):
        from beeone_app.tests.factories.inventory import balance, put_serial

        dims = self._dims()
        registrar = put_serial(
            dims["organization"], dims["serial_number"], "in_stock", warehouse=dims["warehouse"], qty=1
        )
        self.assertEqual(registrar.docstatus, 1)
        key = {"serial_number": dims["serial_number"], "warehouse": dims["warehouse"], "bin": "", "state": "in_stock"}
        self.assertEqual(balance(REGISTER, **key)["qty"], 1)

    def test_state_change_is_pair(self):
        from beeone_app.tests.factories.inventory import balance, put_serial

        dims = self._dims()
        serial = dims["serial_number"]
        put_serial(dims["organization"], serial, "in_stock", dims["warehouse"])
        put_serial(dims["organization"], serial, "in_stock", dims["warehouse"], qty=-1)
        put_serial(dims["organization"], serial, "shipped")
        self.assertEqual(balance(REGISTER, serial_number=serial, state="in_stock")["qty"], 0)
        self.assertEqual(balance(REGISTER, serial_number=serial, state="shipped")["qty"], 1)

    # ------------------------------------------------------------------ rights

    def test_read_roles_see_rows_and_others_do_not(self):
        from beeone_app.tests.factories.inventory import put_serial

        dims = self._dims()
        put_serial(dims["organization"], dims["serial_number"], "in_stock", dims["warehouse"])
        name = frappe.db.get_value(REGISTER, {"serial_number": dims["serial_number"]}, "name")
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
        from beeone_app.tests.factories.inventory import put_serial
        from beeone_app.tests.factories.products import make_serial_number

        dims = self._dims()
        warehouse_b = make_business_unit(unit_type="warehouse").name
        serial_b = make_serial_number().name
        put_serial(dims["organization"], dims["serial_number"], "in_stock", dims["warehouse"])
        put_serial(dims["organization"], serial_b, "in_stock", warehouse_b)
        row_a = frappe.db.get_value(REGISTER, {"serial_number": dims["serial_number"]}, "name")
        row_b = frappe.db.get_value(REGISTER, {"serial_number": serial_b}, "name")
        self.assertTrue(row_a and row_b)
        with self._user(["Комірник"], [dims["warehouse"]]):
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
            self.assertEqual(visible, [row_a])
            self.assertTrue(frappe.has_permission(REGISTER, "read", doc=row_a))
            self.assertFalse(frappe.has_permission(REGISTER, "read", doc=row_b))
        with self._user(["Комірник"], [dims["warehouse"], warehouse_b]):
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
            self.assertEqual(sorted(visible), sorted([row_a, row_b]))

    # ------------------------------------------------------------------ translations

    def test_uk_translations(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertIn("Серійні номери в запасах", by_source.get(REGISTER, set()))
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
