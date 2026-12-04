# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for VZR-003: Register «Supplier Settlements» (Accumulation: Balance) — structure and rights.

Source of truth: docs/взаєморозрахунки/регістр-розрахунки-з-постачальниками.md («Структура», «Контроль»,
«Підсумки та продуктивність»). Posting rules, document key rules (VZR-080) and balance queries (VZR-081)
belong to other tasks: not tested here. Whitelist checks use document names as plain strings: the
controller check does not need the (not yet implemented) purchase documents.
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Supplier Settlements"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "settlements" / "doctype" / "supplier_settlements" / "supplier_settlements.json"
UK_CSV = APP / "settlements" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Закупівельник", "Бухгалтер-обліковець", "Керівник", "Адміністратор"]
NO_READ_ROLES = ["Касир"]

DIMENSIONS = [
    "organization",
    "counterparty",
    "contract",
    "settlement_document_type",
    "settlement_document",
    "supplier_order",
    "settlement_type",
]
LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "settlement_document_type": "DocType",
    "supplier_order": "Supplier Order",
}
WHITELIST = {
    "Purchase Receipt",
    "Supplier Return",
    "Landed Cost",
    "Consignor Report",
    "Cash Payment",
    "Bank Payment",
    "Expense Report",
    "Debt Offset",
    "Debt Adjustment",
    "Opening Balance Entry",
    "Month Closing",
    "Cash Receipt",
    "Bank Receipt",
    "Other Expenses",
}
UK_NAMES = {
    "organization": "Організація",
    "counterparty": "Контрагент",
    "contract": "Договір",
    "settlement_document": "Документ розрахунків",
    "supplier_order": "Замовлення",
    "settlement_type": "Тип розрахунків",
    "amount_currency": "Сума у валюті розрахунків",
    "amount": "Сума в валюті обліку",
}


def _data():
    assert JSON_PATH.is_file(), f"DocType definition is missing: {JSON_PATH}"
    return json.loads(JSON_PATH.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _data()["fields"]}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is missing"
    return frappe.get_doc("Register", REGISTER)


def _roles(reg):
    return {row.fieldname: (row.role, bool(row.restrict_rows)) for row in reg.fields}


def _balance(**dims):
    from beeone_app.tests.factories.inventory import balance

    return balance(REGISTER, **dims)


class TestVzr003SupplierSettlementsStructure(HiveFirmTestCase):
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

    def test_register_kind_balance(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "settlements")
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
        self.assertEqual(dims, DIMENSIONS)
        fields = _fields()
        for name, doctype in LINKS.items():
            with self.subTest(dimension=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), doctype)
        self.assertEqual(fields["settlement_document"]["fieldtype"], "Dynamic Link")
        self.assertEqual(fields["settlement_document"].get("options"), "settlement_document_type")
        self.assertEqual(fields["settlement_type"]["fieldtype"], "Select")

    def test_settlement_type_options(self):
        options = [o for o in _fields()["settlement_type"]["options"].split("\n") if o]
        self.assertEqual(options, ["debt", "advance"])

    def test_resources_no_negative_control(self):
        fields = _fields()
        for name in ("amount_currency", "amount"):
            self.assertEqual(fields[name]["fieldtype"], "Currency", name)
            self.assertEqual(str(fields[name].get("precision")), "2", name)
        reg = _register()
        resources = [r.fieldname for r in reg.fields if r.role == "Resource"]
        self.assertEqual(resources, ["amount_currency", "amount"])
        self.assertEqual([row.fieldname for row in reg.control_negative], [])

    def test_restrict_rows(self):
        roles = _roles(_register())
        for name in DIMENSIONS:
            self.assertEqual(roles[name], ("Dimension", name in {"organization", "counterparty"}), name)

    def test_totals_mode_and_index(self):
        from frappe.beeone import db

        self.assertEqual(_register().totals, "Monthly turnovers + current balance")
        table = "tab" + REGISTER
        self.assertTrue(db.index_on(table, ["organization", "counterparty", "contract", "settlement_type"]))

    # ------------------------------------------------------------------ whitelist of document types

    def test_document_type_whitelist_constant(self):
        from beeone_app.settlements.doctype.supplier_settlements.supplier_settlements import (
            SETTLEMENT_DOCUMENT_TYPES,
        )

        self.assertEqual(set(SETTLEMENT_DOCUMENT_TYPES), WHITELIST)
        self.assertEqual(len(SETTLEMENT_DOCUMENT_TYPES), len(WHITELIST))

    def _validate_type(self, document_type):
        doc = frappe.get_doc(
            {"doctype": REGISTER, "settlement_document_type": document_type, "settlement_document": "any"}
        )
        doc.validate()

    def test_document_type_whitelist_accepts_purchase_receipt(self):
        self._validate_type("Purchase Receipt")

    def test_document_type_whitelist_accepts_bank_receipt(self):
        self._validate_type("Bank Receipt")

    def test_document_type_whitelist_accepts_other_expenses(self):
        self._validate_type("Other Expenses")

    def test_document_type_whitelist_rejects_shipment(self):
        with self.assertRaises(frappe.ValidationError) as ctx:
            self._validate_type("Sales Shipment")
        self.assertIn("Тип документа розрахунків „Sales Shipment“ недопустимий", str(ctx.exception))

    # ------------------------------------------------------------------ direct write and factory

    def test_direct_write_forbidden(self):
        from beeone_app.tests.factories.counterparties import make_counterparty_contract

        contract = make_counterparty_contract()
        doc = frappe.get_doc(
            {
                "doctype": REGISTER,
                "organization": contract.organization,
                "counterparty": contract.counterparty,
                "contract": contract.name,
                "settlement_type": "debt",
                "amount": 10,
                "amount_currency": 10,
            }
        )
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"contract": contract.name}))

    def test_overpayment_gives_negative_debt_allowed(self):
        from beeone_app.tests.factories.counterparties import make_counterparty_contract
        from beeone_app.tests.factories.settlements import make_supplier_settlements_row

        contract = make_counterparty_contract()
        make_supplier_settlements_row(contract.counterparty, contract.name, 100)
        make_supplier_settlements_row(contract.counterparty, contract.name, 130, direction="expense")
        result = _balance(contract=contract.name, settlement_type="debt")
        self.assertEqual(result["amount"], -30)
        self.assertEqual(result["amount_currency"], -30)

    def test_factory_balance_by_type(self):
        from beeone_app.tests.factories.counterparties import make_counterparty_contract
        from beeone_app.tests.factories.settlements import make_supplier_settlements_row

        contract = make_counterparty_contract()
        make_supplier_settlements_row(contract.counterparty, contract.name, 100)
        make_supplier_settlements_row(contract.counterparty, contract.name, 40, settlement_type="advance")
        debt = _balance(contract=contract.name, settlement_type="debt")
        advance = _balance(contract=contract.name, settlement_type="advance")
        self.assertEqual((debt["amount"], debt["amount_currency"]), (100, 100))
        self.assertEqual((advance["amount"], advance["amount_currency"]), (40, 40))

    def test_factory_amount_currency_differs(self):
        from beeone_app.tests.factories.counterparties import make_counterparty_contract
        from beeone_app.tests.factories.settlements import make_supplier_settlements_row

        contract = make_counterparty_contract()
        make_supplier_settlements_row(contract.counterparty, contract.name, 400, amount_currency=10)
        result = _balance(contract=contract.name)
        self.assertEqual((result["amount"], result["amount_currency"]), (400, 10))

    # ------------------------------------------------------------------ rights

    def test_read_only_roles(self):
        from beeone_app.tests.factories.counterparties import make_counterparty_contract
        from beeone_app.tests.factories.settlements import make_supplier_settlements_row

        contract = make_counterparty_contract()
        make_supplier_settlements_row(contract.counterparty, contract.name, 100)
        name = frappe.db.get_value(REGISTER, {"contract": contract.name}, "name")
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
                    frappe.get_doc({"doctype": REGISTER, "contract": contract.name, "amount": 1}).insert()
        for role in NO_READ_ROLES:
            with self.subTest(no_read=role), self._user([role]):
                self.assertFalse(frappe.has_permission(REGISTER, "read"))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_list(REGISTER, filters={"name": name}, pluck="name")
        self.assertEqual(frappe.db.count(REGISTER, {"contract": contract.name}), 1)

    def test_rls_restrict_rows_by_organization(self):
        from beeone_app.tests.factories.company import make_user
        from beeone_app.tests.factories.counterparties import make_counterparty_contract
        from beeone_app.tests.factories.settlements import make_supplier_settlements_row

        contract_a = make_counterparty_contract()
        contract_b = make_counterparty_contract()
        make_supplier_settlements_row(contract_a.counterparty, contract_a.name, 1)
        make_supplier_settlements_row(contract_b.counterparty, contract_b.name, 2)
        row_a = frappe.db.get_value(REGISTER, {"contract": contract_a.name}, "name")
        row_b = frappe.db.get_value(REGISTER, {"contract": contract_b.name}, "name")
        user = make_user(roles=["Бухгалтер-обліковець"])
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": contract_a.organization}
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
        self.assertIn("Розрахунки з постачальниками", by_source.get(REGISTER, set()))
        fields = _fields()
        for name, expected in UK_NAMES.items():
            label = fields[name].get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertIn(expected, by_source.get(label, set()), f"no uk translation of '{label}'")
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
