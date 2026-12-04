# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for PDV-002: Register «VAT First Event» (Accumulation: Balance) — structure and rights.

Source of truth: docs/пдв/регістр-перша-подія.md («Структура», «Контроль», «Підсумки та продуктивність»).
Who posts the movements (posting tasks) and the balance queries belong to other tasks: not tested here.

The task specification differs from the docs (the docs win, see the handoff): the docs have the dimensions
`event_document`, `vat_rate`, `event_kind` and the resources `base`, `vat_amount`, the direction is the enumeration
«Напрям» (issued/received); the specification has `order` and `amount_net` and direction incoming/outgoing.
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "VAT First Event"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "vat" / "doctype" / "vat_first_event" / "vat_first_event.json"
UK_CSV = APP / "vat" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Бухгалтер-обліковець", "Адміністратор"]

DIMENSIONS = [
    "organization",
    "direction",
    "counterparty",
    "contract",
    "event_document_type",
    "event_document",
    "vat_rate",
    "event_kind",
]
LINKS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "event_document_type": "DocType",
    "vat_rate": "VAT Rate",
}
UK_NAMES = {
    "organization": "Організація",
    "direction": "Напрям",
    "counterparty": "Контрагент",
    "contract": "Договір",
    "event_document": "Документ першої події",
    "vat_rate": "Ставка ПДВ",
    "event_kind": "Вид події",
    "base": "База",
    "vat_amount": "ПДВ",
    "event_date": "Дата події",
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


def _options(fieldname):
    return [o for o in str(_fields()[fieldname].get("options") or "").split("\n") if o]


class TestPdv002VatFirstEventStructure(HiveFirmTestCase):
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

    def test_first_event_balance(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "vat")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Balance")
        self.assertEqual(reg.register_doctype, REGISTER)
        for attr in ("registrar_field", "registrar_type_field", "date_field", "time_field", "direction_field"):
            self.assertTrue(reg.get(attr), f"Register has no {attr}")
            self.assertTrue(frappe.get_meta(REGISTER).has_field(reg.get(attr)), attr)

    def test_dimensions_direction(self):
        reg = _register()
        dims = [row.fieldname for row in reg.fields if row.role == "Dimension"]
        self.assertEqual(dims, DIMENSIONS)
        fields = _fields()
        for name, doctype in LINKS.items():
            with self.subTest(dimension=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), doctype)
        self.assertEqual(fields["event_document"]["fieldtype"], "Dynamic Link")
        self.assertEqual(fields["event_document"].get("options"), "event_document_type")
        # the register direction (the movement) is a platform column of its own; «Напрям» is the dimension
        self.assertNotEqual(_register().direction_field, "direction")

    def test_enumeration_dimensions(self):
        from beeone_app.vat import enums

        fields = _fields()
        self.assertEqual(fields["direction"]["fieldtype"], "Select")
        self.assertEqual(_options("direction"), enums.ids("vat_direction"))
        self.assertEqual(fields["event_kind"]["fieldtype"], "Select")
        self.assertEqual(_options("event_kind"), enums.ids("first_event_kind"))

    def test_resources_and_attribute(self):
        fields = _fields()
        for name in ("base", "vat_amount"):
            with self.subTest(resource=name):
                self.assertEqual(fields[name]["fieldtype"], "Currency")
                self.assertEqual(str(fields[name].get("precision")), "2")
        self.assertEqual(fields["event_date"]["fieldtype"], "Date")
        reg = _register()
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Resource"], ["base", "vat_amount"])
        roles = {row.fieldname: row.role for row in reg.fields}
        self.assertNotIn(roles.get("event_date"), ("Dimension", "Resource"))

    def test_control_negative_on_resources(self):
        self.assertEqual([row.fieldname for row in _register().control_negative], ["base", "vat_amount"])

    def test_organization_restrict_rows(self):
        roles = {row.fieldname: (row.role, bool(row.restrict_rows)) for row in _register().fields}
        for name in DIMENSIONS:
            self.assertEqual(roles[name], ("Dimension", name == "organization"), name)

    def test_totals_current_balance(self):
        self.assertIn("current balance", _register().totals)

    def test_indexes(self):
        from frappe.beeone import db

        table = "tab" + REGISTER
        self.assertTrue(db.index_on(table, ["organization", "direction", "contract"]))
        self.assertTrue(db.index_on(table, ["event_document_type", "event_document"]))

    def test_event_document_type_whitelist(self):
        from beeone_app.vat.doctype.vat_first_event.vat_first_event import EVENT_DOCUMENT_TYPES

        self.assertIn("Sales Shipment", EVENT_DOCUMENT_TYPES)
        self.assertEqual(len(set(EVENT_DOCUMENT_TYPES)), len(EVENT_DOCUMENT_TYPES))
        doc = frappe.get_doc({"doctype": REGISTER, "event_document_type": "Item", "event_document": "any"})
        with self.assertRaises(frappe.ValidationError):
            doc.validate()

    # ------------------------------------------------------------------ direct write and factory

    def test_direct_write_forbidden(self):
        from beeone_app.tests.factories.counterparties import make_counterparty_contract

        contract = make_counterparty_contract(contract_kind="with_customer")
        doc = frappe.get_doc(
            {
                "doctype": REGISTER,
                "organization": contract.organization,
                "counterparty": contract.counterparty,
                "contract": contract.name,
                "direction": "issued",
                "event_kind": "goods_shipment",
                "base": 10,
                "vat_amount": 2,
            }
        )
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"contract": contract.name}))

    def test_factory_entry(self):
        from beeone_app.tests.factories.vat import make_vat_first_event_entry

        registrar = make_vat_first_event_entry(event_date="2026-07-01")
        self.assertEqual(registrar.docstatus, 1)
        row = frappe.get_all(
            REGISTER,
            filters={"registrar": registrar.name},
            fields=["organization", "direction", "contract", "event_document_type", "event_document", "base", "vat_amount", "event_date"],
        )
        self.assertEqual(len(row), 1)
        row = row[0]
        self.assertEqual(row.direction, "issued")
        self.assertEqual((row.base, row.vat_amount), (100, 20))
        self.assertEqual(str(row.event_date), "2026-07-01")
        self.assertEqual(
            row.organization, frappe.db.get_value("Counterparty Contract", row.contract, "organization")
        )
        self.assertEqual(
            _balance(event_document_type=row.event_document_type, event_document=row.event_document),
            {"base": 100, "vat_amount": 20},
        )

    def test_factory_expense_reduces_balance(self):
        from beeone_app.tests.factories.vat import make_vat_first_event_entry

        first = make_vat_first_event_entry()
        row = frappe.get_all(REGISTER, filters={"registrar": first.name}, fields=["*"])[0]
        keep = {k: row[k] for k in ("organization", "counterparty", "contract", "event_document_type",
                                    "event_document", "vat_rate", "event_kind", "direction")}
        make_vat_first_event_entry(movement="expense", base=40, vat_amount=8, **keep)
        self.assertEqual(
            _balance(event_document_type=row.event_document_type, event_document=row.event_document),
            {"base": 60, "vat_amount": 12},
        )

    def test_negative_base_is_blocked(self):
        """The control runs at posting of the consuming documents (docs «Контроль»): they call check_negative."""
        from beeone_app.core.balances import check_negative
        from beeone_app.tests.factories.vat import make_vat_first_event_entry

        first = make_vat_first_event_entry()
        row = frappe.get_all(REGISTER, filters={"registrar": first.name}, fields=["*"])[0]
        keep = {k: row[k] for k in ("organization", "counterparty", "contract", "event_document_type",
                                    "event_document", "vat_rate", "event_kind", "direction")}
        dims = ["organization", "direction", "event_document_type", "event_document", "vat_rate"]
        key = {d: row[d] for d in dims}
        message = "За документом першої події податкову накладну вже виписано (отримано) повністю"
        for resource in ("base", "vat_amount"):
            check_negative(REGISTER, dims, resource, message, keys=[key])
        make_vat_first_event_entry(movement="expense", base=150, vat_amount=30, **keep)
        for resource in ("base", "vat_amount"):
            with self.subTest(resource=resource), self.assertRaises(frappe.ValidationError):
                check_negative(REGISTER, dims, resource, message, keys=[key])

    def test_received_direction_is_separate(self):
        from beeone_app.tests.factories.vat import make_vat_first_event_entry

        issued = make_vat_first_event_entry()
        row = frappe.get_all(REGISTER, filters={"registrar": issued.name}, fields=["contract"])[0]
        make_vat_first_event_entry(contract=row.contract, direction="received", base=30, vat_amount=6)
        self.assertEqual(_balance(contract=row.contract, direction="issued")["base"], 100)
        self.assertEqual(_balance(contract=row.contract, direction="received")["base"], 30)

    # ------------------------------------------------------------------ rights

    def test_read_only_roles(self):
        from beeone_app.tests.factories.vat import make_vat_first_event_entry

        registrar = make_vat_first_event_entry()
        name = frappe.db.get_value(REGISTER, {"registrar": registrar.name}, "name")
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
                    frappe.get_doc({"doctype": REGISTER, "base": 1, "vat_amount": 0}).insert()
        with self._user(["Касир"]):
            self.assertFalse(frappe.has_permission(REGISTER, "read"))
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.get_list(REGISTER, filters={"name": name}, pluck="name")
        self.assertEqual(frappe.db.count(REGISTER, {"registrar": registrar.name}), 1)

    def test_rls_restrict_rows_by_organization(self):
        from beeone_app.tests.factories.company import make_user
        from beeone_app.tests.factories.vat import make_vat_first_event_entry

        row_a = frappe.db.get_value(REGISTER, {"registrar": make_vat_first_event_entry().name}, ["name", "organization"], as_dict=True)
        row_b = frappe.db.get_value(REGISTER, {"registrar": make_vat_first_event_entry().name}, "name")
        user = make_user(roles=["Бухгалтер-обліковець"])
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": row_a.organization}
        ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a.name, row_b]]}, pluck="name")
        finally:
            frappe.set_user(previous)
        self.assertEqual(visible, [row_a.name])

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
