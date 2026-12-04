# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for ZAK-006: Register «Purchases» (Accumulation: Turnover) — structure and rights.

Source of truth: docs/закупівлі/регістр-закупівлі.md («Структура», «Контроль», «Підсумки та продуктивність»).
The task spec lists the dimensions `variant` and `unit`; the docs win: `item_variant`, `warehouse` and `department`
(both Business Unit) and more dimensions (purchase_document, contract, supplier_order, batch, responsible, currency),
and the resources `amount_currency`, `landed_cost` besides `qty`, `amount`, `vat_amount`.
Not checked here (the objects do not exist yet, no stubs): the composite type of `purchase_document` for the documents
«Additional costs» and «Advance report», the movements of the documents, the counterparty access groups (RLS of
`counterparty` goes through User Permission of Counterparty only), the register reports.
"""

import csv
from beeone_app.tests.base import desk_names
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Purchases Register"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "purchases" / "doctype" / "purchases_register" / "purchases_register.json"
UK_CSV = APP / "purchases" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
NO_READ_ROLES = ["Менеджер з продажу"]

DIMENSIONS = [
    "organization",
    "purchase_document",
    "counterparty",
    "contract",
    "supplier_order",
    "item",
    "item_variant",
    "batch",
    "warehouse",
    "department",
    "responsible",
    "currency",
]
RESOURCES = ["qty", "amount", "vat_amount", "amount_currency", "landed_cost"]
LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "supplier_order": "Supplier Order",
    "item": "Item",
    "item_variant": "Item Variant",
    "batch": "Item Batch",
    "warehouse": "Business Unit",
    "department": "Business Unit",
    "responsible": "Employee",
    "currency": "Currency",
}
UK_NAMES = {
    "organization": "Організація",
    "purchase_document": "Документ закупівлі",
    "counterparty": "Контрагент",
    "contract": "Договір",
    "supplier_order": "Замовлення постачальнику",
    "item": "Номенклатура",
    "item_variant": "Характеристика",
    "batch": "Партія",
    "warehouse": "Склад",
    "department": "Підрозділ",
    "responsible": "Відповідальний",
    "currency": "Валюта документа",
    "qty": "Кількість",
    "amount": "Сума без ПДВ",
    "vat_amount": "Сума ПДВ",
    "amount_currency": "Сума у валюті документа",
    "landed_cost": "Додаткові витрати",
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
    from beeone_app.tests.factories.purchases import make_purchases_register_entry

    return make_purchases_register_entry(**values)


def _rows(**filters):
    return frappe.get_all(
        REGISTER,
        filters=filters,
        fields=["name", "organization", "counterparty", "item", "item_variant", "warehouse", "department",
                "purchase_document_type", "purchase_document", "qty", "amount", "vat_amount", "amount_currency",
                "landed_cost", "posting_date"],
        order_by=None,
        limit=0,
    )


def _totals(**dims):
    from beeone_app.tests.factories.inventory import balance

    return balance(REGISTER, **dims)


class TestZak006PurchasesRegisterStructure(HiveFirmTestCase):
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

    def test_purchases_register_turnover(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "purchases")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Turnover")
        self.assertEqual(reg.register_doctype, REGISTER)
        for attr in ("registrar_field", "registrar_type_field", "line_no_field", "date_field", "time_field", "direction_field"):
            self.assertTrue(reg.get(attr), f"Register has no {attr}")
            self.assertTrue(frappe.get_meta(REGISTER).has_field(reg.get(attr)), attr)

    def test_dimensions_resources(self):
        reg = _register()
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Dimension"], DIMENSIONS)
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Resource"], RESOURCES)
        fields = _fields()
        for name, target in LINKS.items():
            with self.subTest(dimension=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), target)
        self.assertEqual(fields["purchase_document"]["fieldtype"], "Dynamic Link")
        self.assertEqual(fields["purchase_document"].get("options"), "purchase_document_type")
        self.assertIn("purchase_document_type", fields)
        self.assertTrue(fields["organization"].get("reqd"), "organization must be mandatory")
        for name in ("supplier_order", "contract", "batch"):
            self.assertFalse(fields[name].get("reqd"), f"{name} may be empty")

    def test_resource_types(self):
        fields = _fields()
        for name, precision in (("qty", "3"), ("amount", "2"), ("vat_amount", "2"), ("amount_currency", "2"),
                                ("landed_cost", "2")):
            with self.subTest(resource=name):
                expected = "Float" if name == "qty" else "Currency"
                self.assertEqual(fields[name]["fieldtype"], expected)
                self.assertEqual(str(fields[name].get("precision")), precision)
                self.assertFalse(fields[name].get("reqd"))

    def test_no_control_and_turnover_totals(self):
        reg = _register()
        self.assertEqual(len(reg.control_negative), 0, "the register has no balance control")
        self.assertEqual(reg.totals, "Monthly turnovers")

    def test_spec_fields_absent(self):
        """The task spec names `variant` and `unit`; the docs name `item_variant`, `warehouse`, `department`."""
        fields = _fields()
        for name in ("variant", "unit"):
            self.assertNotIn(name, fields)

    def test_restricted_rows(self):
        restricted = {row.fieldname for row in _register().fields if row.restrict_rows}
        self.assertEqual(restricted, {"organization", "counterparty", "warehouse"})

    def test_indexes_present(self):
        from frappe.beeone import db

        reg = _register()
        for dimension in ("organization", "counterparty", "item"):
            with self.subTest(index=dimension):
                self.assertTrue(db.index_on("tab" + REGISTER, [dimension, reg.date_field]))

    # ------------------------------------------------------------------ movements

    def test_factory_entry(self):
        from beeone_app.tests.factories.company import make_business_unit, make_organization
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.products import make_item

        organization = make_organization().name
        counterparty = make_counterparty().name
        item = make_item().name
        warehouse = make_business_unit(unit_type="warehouse").name
        registrar = _entry(
            organization=organization,
            counterparty=counterparty,
            item=item,
            warehouse=warehouse,
            qty=2.5,
            amount=100.25,
            vat_amount=20.05,
            amount_currency=120.3,
            landed_cost=3,
            date="2026-03-15",
        )
        self.assertTrue(registrar.name)
        rows = _rows(organization=organization)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row.counterparty, row.item, row.warehouse), (counterparty, item, warehouse))
        self.assertEqual((row.qty, row.amount, row.vat_amount, row.amount_currency, row.landed_cost),
                         (2.5, 100.25, 20.05, 120.3, 3))
        self.assertEqual(str(row.posting_date), "2026-03-15")

    def test_factory_defaults(self):
        registrar = _entry()
        rows = frappe.get_all(REGISTER, filters={"registrar": registrar.name},
                              fields=["organization", "counterparty", "item", "supplier_order", "contract"], limit=0)
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0].organization and rows[0].counterparty and rows[0].item)
        self.assertFalse(rows[0].supplier_order)

    def test_returns_are_negative(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        _entry(organization=organization, qty=10, amount=100, vat_amount=20, amount_currency=120)
        _entry(organization=organization, qty=-4, amount=-40, vat_amount=-8, amount_currency=-48)
        _entry(organization=organization, landed_cost=7.5)
        self.assertEqual(
            _totals(organization=organization),
            {"qty": 6.0, "amount": 60.0, "vat_amount": 12.0, "amount_currency": 72.0, "landed_cost": 7.5},
        )

    def test_purchase_document_composite(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.purchases import make_purchase_receipt

        organization = make_organization().name
        receipt = make_purchase_receipt(organization=organization)
        _entry(organization=organization, purchase_document_type="Purchase Receipt", purchase_document=receipt.name,
               amount=10)
        _entry(organization=organization, amount=5)
        self.assertEqual(_totals(organization=organization, purchase_document=receipt.name)["amount"], 10)
        self.assertEqual(_totals(organization=organization, purchase_document="")["amount"], 5)
        types = {row.purchase_document: row.purchase_document_type for row in _rows(organization=organization)
                 if row.purchase_document}
        self.assertEqual(types, {receipt.name: "Purchase Receipt"})

    # ------------------------------------------------------------------ rights

    def test_rls_by_organization(self):
        from beeone_app.tests.factories.company import make_organization, make_user

        org_a = make_organization().name
        org_b = make_organization().name
        _entry(organization=org_a, amount=1)
        _entry(organization=org_b, amount=2)
        row_a = _rows(organization=org_a)[0].name
        row_b = _rows(organization=org_b)[0].name
        user = make_user(roles=["Закупівельник"])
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

    def test_rls_by_warehouse(self):
        from beeone_app.tests.factories.company import make_business_unit, make_organization, make_user

        organization = make_organization().name
        store_a = make_business_unit(unit_type="warehouse").name
        store_b = make_business_unit(unit_type="warehouse").name
        _entry(organization=organization, warehouse=store_a, amount=1)
        _entry(organization=organization, warehouse=store_b, amount=2)
        row_a = _rows(organization=organization, warehouse=store_a)[0].name
        row_b = _rows(organization=organization, warehouse=store_b)[0].name
        user = make_user(roles=["Закупівельник"])
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": "Business Unit", "for_value": store_a}
        ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
        finally:
            frappe.set_user(previous)
        self.assertEqual(visible, [row_a])

    def test_read_only_and_no_read_roles(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        _entry(organization=organization, amount=100)
        name = _rows(organization=organization)[0].name
        permissions = _data().get("permissions", [])
        self.assertTrue(any(p["role"] == "Адміністратор" and p.get("read") for p in permissions))
        for permission in permissions:
            for right in ("write", "create", "delete", "submit", "cancel"):
                self.assertFalse(permission.get(right), f"{right} must not be granted to {permission['role']}")
        with self._user(["Адміністратор"]):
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
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        doc = frappe.get_doc({"doctype": REGISTER, "organization": organization, "amount": 10})
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(_rows(organization=organization))

    # ------------------------------------------------------------------ platform and translations

    def test_desk_entry(self):
        from beeone_app.purchases.platform import DESK

        self.assertIn(REGISTER, desk_names(DESK["purchases"]))

    def test_permission_hooks(self):
        module = "beeone_app.purchases.doctype.purchases_register.purchases_register"
        self.assertIn(f"{module}.has_permission", frappe.get_hooks("has_permission").get(REGISTER, []))
        self.assertIn(
            f"{module}.permission_query_conditions",
            frappe.get_hooks("permission_query_conditions").get(REGISTER, []),
        )

    def test_titles_uk(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertIn("Закупівлі", by_source.get(REGISTER, set()))
        fields = _fields()
        for name, expected in UK_NAMES.items():
            label = fields[name].get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertIn(expected, by_source.get(label, set()), f"no uk translation of '{label}'")
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
