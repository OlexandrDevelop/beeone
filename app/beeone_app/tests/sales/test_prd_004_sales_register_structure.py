# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for PRD-004: Register «Sales Register» (Accumulation: Turnover) — structure and rights.

Source of truth: docs/продажі/регістр-продажі.md («Структура», «Контроль», «Підсумки та продуктивність»).
Who posts movements (posting tasks) and the queries (PRD-155) are not tested here.

Differences from the task text (docs win):
* the docs list 14 dimension identifiers (the composite `sales_document` is a type/value pair), the task says 13;
  the tests expect the 14 identifiers of the docs, with the composite stored as the pair type + value;
* the docs name the role «Бухгалтер»; the accountant role of the platform is «Бухгалтер-обліковець»;
* `Customer Return`, `Commission Agent Report`, `POS Return`, `Retail Sales Report Doc` may not exist yet: the
  whitelist is checked as a constant and the Link to `DocType` is not resolved, so no stub is needed.
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Sales Register"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "sales" / "doctype" / "sales_register" / "sales_register.json"
UK_CSV = APP / "sales" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Менеджер з продажу", "Бухгалтер-обліковець", "Керівник", "Адміністратор"]
NO_READ_ROLES = ["Комірник"]
COST_RIGHT = "Бачити собівартість"

SALES_DOCUMENT_TYPES = [
    "Sales Shipment",
    "Service Act",
    "Customer Return",
    "Commission Agent Report",
    "POS Receipt",
    "POS Return",
    "Retail Sales Report Doc",
    "Month Closing",
]
# dimension -> Link target, in the order of the docs (sales_document is the composite pair, checked separately)
DIMENSIONS = {
    "organization": "Organization",
    "sales_document": None,
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "customer_order": "Customer Order",
    "item": "Item",
    "item_variant": "Item Variant",
    "batch": "Item Batch",
    "warehouse": "Business Unit",
    "department": "Business Unit",
    "responsible": "Employee",
    "business_line": "Business Line",
    "discount_card": "Discount Card",
    "currency": "Currency",
}
RESTRICTED = {"organization", "counterparty", "warehouse"}
RESOURCES = {"qty": ("Float", "3"), "amount": ("Currency", "2"), "vat_amount": ("Currency", "2"),
             "amount_currency": ("Currency", "2"), "discount_amount": ("Currency", "2"), "cost": ("Currency", "2")}
UK_NAMES = {
    "organization": "Організація",
    "sales_document": "Документ продажу",
    "counterparty": "Контрагент",
    "contract": "Договір",
    "customer_order": "Замовлення покупця",
    "item": "Номенклатура",
    "item_variant": "Характеристика",
    "batch": "Партія",
    "warehouse": "Склад",
    "department": "Підрозділ",
    "responsible": "Відповідальний",
    "business_line": "Напрям діяльності",
    "discount_card": "Дисконтна картка",
    "currency": "Валюта документа",
    "qty": "Кількість",
    "amount": "Сума без ПДВ",
    "vat_amount": "Сума ПДВ",
    "amount_currency": "Сума у валюті документа",
    "discount_amount": "Знижка",
    "cost": "Собівартість",
}


def _data():
    assert JSON_PATH.is_file(), f"DocType definition is missing: {JSON_PATH}"
    return json.loads(JSON_PATH.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _data()["fields"]}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is missing"
    return frappe.get_doc("Register", REGISTER)


def _ensure_role(role):
    if not frappe.db.exists("Role", role):
        frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)


class TestPrd004SalesRegisterStructure(HiveFirmTestCase):
    @contextmanager
    def _user(self, roles):
        from beeone_app.tests.factories.company import make_user

        for role in roles:
            _ensure_role(role)
        user = make_user(roles=list(roles))
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            yield user.name
        finally:
            frappe.set_user(previous)

    def _row(self, qty=3, amount=300, **values):
        """Post one row of a fresh Sales Shipment; returns (shipment, item, registrar)."""
        from beeone_app.tests.factories.products import make_item
        from beeone_app.tests.factories.sales import make_sales_register_row, make_sales_shipment

        shipment = make_sales_shipment()
        item = make_item().name
        registrar = make_sales_register_row(shipment, item, qty, amount, **values)
        return shipment, item, registrar

    # ------------------------------------------------------------------ structure

    def test_register_kind_turnover(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "sales")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Turnover")
        self.assertEqual(reg.register_doctype, REGISTER)
        for attr in ("registrar_field", "registrar_type_field", "date_field", "time_field", "direction_field"):
            self.assertTrue(reg.get(attr), f"Register has no {attr}")
            self.assertTrue(frappe.get_meta(REGISTER).has_field(reg.get(attr)), attr)

    def test_dimensions_complete(self):
        reg = _register()
        dims = [row.fieldname for row in reg.fields if row.role == "Dimension" and row.fieldname != "sales_document_type"]
        self.assertEqual(dims, list(DIMENSIONS))
        fields = _fields()
        for name, doctype in DIMENSIONS.items():
            if doctype:
                with self.subTest(dimension=name):
                    self.assertEqual(fields[name]["fieldtype"], "Link")
                    self.assertEqual(fields[name].get("options"), doctype)
        self.assertEqual(fields["sales_document"]["fieldtype"], "Dynamic Link")
        self.assertEqual(fields["sales_document"].get("options"), "sales_document_type")
        self.assertEqual(fields["sales_document_type"]["fieldtype"], "Link")
        self.assertEqual(fields["sales_document_type"].get("options"), "DocType")

    def test_resources_complete(self):
        reg = _register()
        self.assertEqual([row.fieldname for row in reg.fields if row.role == "Resource"], list(RESOURCES))
        fields = _fields()
        for name, (fieldtype, precision) in RESOURCES.items():
            with self.subTest(resource=name):
                self.assertEqual(fields[name]["fieldtype"], fieldtype)
                self.assertEqual(str(fields[name].get("precision")), precision)

    def test_no_control_negative(self):
        self.assertEqual([row.fieldname for row in _register().control_negative], [])

    def test_totals_monthly_turnovers(self):
        self.assertEqual(_register().totals, "Monthly turnovers")

    def test_indexes(self):
        from frappe.beeone import db

        date_field = _register().date_field
        for dimension in ("organization", "counterparty", "item", "discount_card"):
            with self.subTest(index=dimension):
                self.assertTrue(db.index_on("tab" + REGISTER, [dimension, date_field]))

    def test_restrict_rows_dimensions(self):
        roles = {row.fieldname: (row.role, bool(row.restrict_rows)) for row in _register().fields}
        for name in DIMENSIONS:
            if name == "sales_document":
                continue
            with self.subTest(dimension=name):
                self.assertEqual(roles[name], ("Dimension", name in RESTRICTED))

    # ------------------------------------------------------------------ sales document whitelist

    def test_sales_document_type_whitelist(self):
        from beeone_app.sales.doctype.sales_register.sales_register import SALES_DOCUMENT_TYPES as ALLOWED

        self.assertEqual(set(ALLOWED), set(SALES_DOCUMENT_TYPES))
        self.assertEqual(len(ALLOWED), len(SALES_DOCUMENT_TYPES))
        for doctype in SALES_DOCUMENT_TYPES:
            with self.subTest(allowed=doctype):
                frappe.get_doc(
                    {"doctype": REGISTER, "sales_document_type": doctype, "sales_document": "any"}
                ).validate()
        doc = frappe.get_doc({"doctype": REGISTER, "sales_document_type": "Customer Order", "sales_document": "any"})
        with self.assertRaises(frappe.ValidationError) as caught:
            doc.validate()
        self.assertIn("Недопустимий тип документа продажу „Customer Order“", str(caught.exception))

    def test_whitelist_applies_to_record_set_write(self):
        from beeone_app.tests.factories.inventory import put_record
        from beeone_app.tests.factories.products import make_item
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        item = make_item().name
        order = frappe.db.get_value("Customer Order", {}, "name") or "any"
        with self.assertRaises(Exception) as caught:
            put_record(
                REGISTER,
                "receipt",
                organization=organization,
                sales_document_type="Customer Order",
                sales_document=order,
                item=item,
                qty=1,
            )
        self.assertIn("Недопустимий тип документа продажу „Customer Order“", str(caught.exception))
        self.assertFalse(frappe.db.exists(REGISTER, {"item": item}))
        _, shipment_item, _ = self._row()
        self.assertTrue(frappe.db.exists(REGISTER, {"item": shipment_item, "sales_document_type": "Sales Shipment"}))

    # ------------------------------------------------------------------ factory and returns

    def test_factory_row_takes_dimensions_of_document(self):
        shipment, item, registrar = self._row(qty=3, amount=300, vat_amount=60, amount_currency=360,
                                              discount_amount=10, cost=0)
        self.assertEqual(registrar.docstatus, 1)
        row = frappe.get_all(
            REGISTER,
            filters={"item": item},
            fields=["organization", "sales_document_type", "sales_document", "counterparty", "currency",
                    "qty", "amount", "vat_amount", "amount_currency", "discount_amount"],
            limit=0,
        )
        self.assertEqual(len(row), 1)
        row = row[0]
        self.assertEqual(row.sales_document_type, "Sales Shipment")
        self.assertEqual(row.sales_document, shipment.name)
        self.assertEqual(row.organization, shipment.organization)
        self.assertEqual(row.counterparty, shipment.counterparty)
        self.assertEqual(row.currency, shipment.currency)
        self.assertEqual(
            [row.qty, row.amount, row.vat_amount, row.amount_currency, row.discount_amount], [3, 300, 60, 360, 10]
        )

    def test_negative_returns_allowed(self):
        from beeone_app.tests.factories.products import make_item
        from beeone_app.tests.factories.sales import make_sales_register_row, make_sales_shipment

        shipment, item = make_sales_shipment(), make_item().name
        make_sales_register_row(shipment, item, 5, 500)
        make_sales_register_row(shipment, item, 7, 700, direction="expense")
        rows = frappe.get_all(REGISTER, filters={"item": item}, fields=["qty", "amount"], limit=0)
        self.assertEqual(sorted((r.qty, r.amount) for r in rows), [(-7, -700), (5, 500)])
        self.assertEqual(sum(r.qty for r in rows), -2)
        self.assertEqual(sum(r.amount for r in rows), -200)

    # ------------------------------------------------------------------ direct write and rights

    def test_direct_write_forbidden(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.products import make_item

        item = make_item().name
        doc = frappe.get_doc(
            {
                "doctype": REGISTER,
                "organization": make_organization().name,
                "sales_document_type": "Sales Shipment",
                "sales_document": "any",
                "item": item,
                "qty": 5,
                "amount": 50,
            }
        )
        with self.assertRaises(PERMISSION_ERRORS):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"item": item}))

    def test_roles_read_only(self):
        _, item, _ = self._row()
        name = frappe.db.get_value(REGISTER, {"item": item}, "name")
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
                    frappe.get_doc({"doctype": REGISTER, "item": item, "qty": 1}).insert()
        for role in NO_READ_ROLES:
            with self.subTest(no_read=role), self._user([role]):
                self.assertFalse(frappe.has_permission(REGISTER, "read"))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_list(REGISTER, filters={"name": name}, pluck="name")
        self.assertEqual(frappe.db.count(REGISTER, {"item": item}), 1)

    def test_cost_field_hidden_without_right(self):
        _ensure_role(COST_RIGHT)
        fields = _fields()
        self.assertEqual(int(fields["cost"].get("permlevel") or 0), 2, "cost is permlevel 2")
        level_two = [p for p in _data().get("permissions", []) if int(p.get("permlevel") or 0) == 2]
        self.assertIn(COST_RIGHT, {p["role"] for p in level_two}, "permlevel 2 is given to «Бачити собівартість»")
        for permission in level_two:
            self.assertFalse(permission.get("write"), "cost is never writable")
        _, item, _ = self._row(cost=40)
        name = frappe.db.get_value(REGISTER, {"item": item}, "name")
        with self._user(["Менеджер з продажу"]):
            rows = frappe.get_list(REGISTER, filters={"name": name}, fields=["name", "amount", "cost"])
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].amount, 300)
            self.assertFalse(rows[0].get("cost"), "cost is hidden without the right")
            doc = frappe.get_doc(REGISTER, name)
            doc.apply_fieldlevel_read_permissions()
            self.assertFalse(doc.get("cost"))
        with self._user(["Менеджер з продажу", COST_RIGHT]):
            rows = frappe.get_list(REGISTER, filters={"name": name}, fields=["name", "amount", "cost"])
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].cost, 40)

    def test_rls_by_organization(self):
        from beeone_app.tests.factories.company import make_user

        _, item_a, _ = self._row()
        _, item_b, _ = self._row()
        row_a = frappe.db.get_value(REGISTER, {"item": item_a}, "name")
        row_b = frappe.db.get_value(REGISTER, {"item": item_b}, "name")
        organization_a = frappe.db.get_value(REGISTER, row_a, "organization")
        _ensure_role("Менеджер з продажу")
        user = make_user(roles=["Менеджер з продажу"])
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": organization_a}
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
