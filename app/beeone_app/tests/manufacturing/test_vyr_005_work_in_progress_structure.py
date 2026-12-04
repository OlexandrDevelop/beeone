# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for VYR-005: Register «Work In Progress» (kind Accumulation: Balance) — structure, rights, helper.

Source of truth: docs/виробництво/регістр-незавершене-виробництво.md («Структура», «Контроль»). Where the task
spec differs (dimensions `material`, resource `qty`, Dynamic Link `production_order`) the docs win: dimensions are
organization, department, production_order (Link), product, product_variant, cost_element; the only resource is
`amount`. Totals and indexes, writers (posting documents) are not tested here.
"""

import csv
from beeone_app.tests.base import desk_names
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Work In Progress"
MODULE_DIR = Path(__file__).resolve().parents[2] / "manufacturing"
WIP_JSON = MODULE_DIR / "doctype" / "work_in_progress" / "work_in_progress.json"
UK_CSV = MODULE_DIR / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Бухгалтер-обліковець", "Керівник"]
NO_READ_ROLES = ["Касир"]

# docs «Структура»: fieldname -> linked DocType (cost_element is an enumeration, a Select)
DIMENSIONS = {
    "organization": "Organization",
    "department": "Business Unit",
    "production_order": "Production Order",
    "product": "Item",
    "product_variant": "Item Variant",
    "cost_element": None,
}


def _data():
    assert WIP_JSON.is_file(), f"DocType definition is missing: {WIP_JSON}"
    return json.loads(WIP_JSON.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _data()["fields"]}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is missing"
    return frappe.get_doc("Register", REGISTER)


class TestVyr005WorkInProgressStructure(HiveFirmTestCase):
    @contextmanager
    def _user(self, roles, organizations=()):
        from beeone_app.tests.factories.company import make_user

        user = make_user(roles=list(roles))
        for organization in organizations:
            frappe.get_doc(
                {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": organization}
            ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            yield user.name
        finally:
            frappe.set_user(previous)

    # ------------------------------------------------------------------ structure

    def test_wip_register_balance(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "manufacturing")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Balance")
        self.assertEqual(reg.register_doctype, REGISTER)

    def test_wip_dimensions(self):
        reg = _register()
        dims = [row.fieldname for row in reg.fields if row.role == "Dimension"]
        self.assertEqual(dims, list(DIMENSIONS))
        fields = _fields()
        for name, doctype in DIMENSIONS.items():
            with self.subTest(dimension=name):
                if doctype:
                    self.assertEqual(fields[name]["fieldtype"], "Link")
                    self.assertEqual(fields[name].get("options"), doctype)
                else:
                    self.assertEqual(fields[name]["fieldtype"], "Select")
        rls = {row.fieldname: bool(row.restrict_rows) for row in reg.fields}
        self.assertTrue(rls["organization"])
        for name in list(DIMENSIONS)[1:]:
            self.assertFalse(rls[name], name)
        self.assertTrue(fields["organization"].get("reqd"))
        self.assertTrue(fields["cost_element"].get("reqd"))
        for name in ("department", "production_order", "product", "product_variant"):
            self.assertFalse(fields[name].get("reqd"), f"{name} may be empty")

    def test_cost_element_options(self):
        from beeone_app.manufacturing import enums

        options = _fields()["cost_element"]["options"].split("\n")
        self.assertEqual(options, enums.ids("production_cost_element"))

    def test_resource_amount_only(self):
        fields = _fields()
        self.assertEqual(fields["amount"]["fieldtype"], "Currency")
        self.assertEqual(str(fields["amount"].get("precision")), "2")
        resources = [r.fieldname for r in _register().fields if r.role == "Resource"]
        self.assertEqual(resources, ["amount"])
        self.assertNotIn("qty", fields)
        self.assertNotIn("material", fields)

    def test_no_negative_control(self):
        self.assertEqual(list(_register().control_negative), [])

    def test_service_fields_present(self):
        from beeone_app.tests.factories.manufacturing import make_work_in_progress_entry

        reg = _register()
        meta = frappe.get_meta(REGISTER)
        for attr in ("registrar_field", "registrar_type_field", "date_field", "time_field", "direction_field"):
            self.assertTrue(reg.get(attr), f"Register has no {attr}")
            self.assertTrue(meta.has_field(reg.get(attr)), f"field {reg.get(attr)} is not in DocType")
        registrar = make_work_in_progress_entry()
        rows = frappe.get_all(REGISTER, filters={reg.registrar_field: registrar.name}, fields=["*"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][reg.direction_field], "receipt")
        self.assertTrue(rows[0][reg.date_field])

    # ------------------------------------------------------------------ helper

    def test_factory_entry(self):
        from beeone_app.tests.factories.inventory import balance
        from beeone_app.tests.factories.manufacturing import make_production_order, make_work_in_progress_entry
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        order = make_production_order(organization=organization).name
        registrar = make_work_in_progress_entry(organization=organization, production_order=order, amount=250)
        self.assertEqual(registrar.docstatus, 1)
        rows = frappe.get_all(
            REGISTER, filters={"organization": organization}, fields=["production_order", "cost_element", "amount"]
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].production_order, order)
        self.assertEqual(rows[0].cost_element, "materials")
        self.assertEqual(rows[0].amount, 250)
        self.assertEqual(balance(REGISTER, organization=organization)["amount"], 250)

    def test_empty_product_is_own_key_and_negative_balance_allowed(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.inventory import balance
        from beeone_app.tests.factories.manufacturing import make_work_in_progress_entry
        from beeone_app.tests.factories.products import make_item

        organization = make_organization().name
        product = make_item().name
        make_work_in_progress_entry(organization=organization, amount=100)
        make_work_in_progress_entry(organization=organization, product=product, amount=40)
        make_work_in_progress_entry(organization=organization, movement="expense", amount=150)
        self.assertEqual(balance(REGISTER, organization=organization, product="")["amount"], -50)
        self.assertEqual(balance(REGISTER, organization=organization, product=product)["amount"], 40)

    # ------------------------------------------------------------------ direct write and rights

    def test_direct_write_forbidden(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        doc = frappe.get_doc({"doctype": REGISTER, "organization": organization, "cost_element": "labour", "amount": 5})
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"organization": organization}))

    def test_nobody_creates_changes_or_deletes_manually(self):
        from beeone_app.tests.factories.manufacturing import make_work_in_progress_entry

        registrar = make_work_in_progress_entry()
        name = frappe.db.get_value(REGISTER, {"registrar": registrar.name}, "name")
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
                    frappe.get_doc({"doctype": REGISTER, "organization": frappe.db.get_value(REGISTER, name, "organization"),
                                    "cost_element": "other", "amount": 1}).insert()

    def test_read_roles_see_rows_and_others_do_not(self):
        from beeone_app.tests.factories.manufacturing import make_work_in_progress_entry

        registrar = make_work_in_progress_entry()
        name = frappe.db.get_value(REGISTER, {"registrar": registrar.name}, "name")
        for role in [*READ_ROLES, "Керівник виробництва", "Адміністратор"]:
            with self.subTest(role=role), self._user([role]):
                self.assertTrue(frappe.has_permission(REGISTER, "read", doc=name))
                self.assertEqual(frappe.get_list(REGISTER, filters={"name": name}, pluck="name"), [name])
        for role in NO_READ_ROLES:
            with self.subTest(no_read=role), self._user([role]):
                self.assertFalse(frappe.has_permission(REGISTER, "read"))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_list(REGISTER, filters={"name": name}, pluck="name")

    def test_rls_restrict_rows_by_organization(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.manufacturing import make_work_in_progress_entry

        org_a = make_organization().name
        org_b = make_organization().name
        make_work_in_progress_entry(organization=org_a)
        make_work_in_progress_entry(organization=org_b)
        row_a = frappe.db.get_value(REGISTER, {"organization": org_a}, "name")
        row_b = frappe.db.get_value(REGISTER, {"organization": org_b}, "name")
        self.assertTrue(row_a and row_b)
        with self._user(["Бухгалтер-обліковець"], [org_a]):
            self.assertEqual(frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name"), [row_a])
            self.assertTrue(frappe.has_permission(REGISTER, "read", doc=row_a))
            self.assertFalse(frappe.has_permission(REGISTER, "read", doc=row_b))
        with self._user(["Бухгалтер-обліковець"], [org_a, org_b]):
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
            self.assertEqual(sorted(visible), sorted([row_a, row_b]))

    # ------------------------------------------------------------------ translations and platform

    def test_registered_on_desk(self):
        from beeone_app.manufacturing.platform import DESK

        self.assertIn(REGISTER, desk_names(DESK["manufacturing"]))

    def test_uk_translations(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertIn("Незавершене виробництво", by_source.get(REGISTER, set()))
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
