# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for PRD-005: Register «Invoices for Payment Register» (Accumulation: Balance) — structure and rights.

Source of truth: docs/продажі/регістр-рахунки-на-оплату.md («Структура», «Контроль», «Підсумки та
продуктивність»). Who posts movements (posting tasks) and helper queries (PRD-156) are not tested here.
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Invoices for Payment Register"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "sales" / "doctype" / "invoices_for_payment_register" / "invoices_for_payment_register.json"
UK_CSV = APP / "sales" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
# the spec names «Бухгалтер»; the role of the accountant in the platform is «Бухгалтер-обліковець»
READ_ROLES = ["Менеджер з продажу", "Бухгалтер-обліковець", "Керівник", "Адміністратор"]
NO_READ_ROLES = ["Комірник"]

DIMENSIONS = {
    "organization": "Organization",
    "invoice": "Sales Invoice for Payment",
    "counterparty": "Counterparty",
    "currency": "Currency",
}
UK_NAMES = {
    "organization": "Організація",
    "invoice": "Рахунок на оплату",
    "counterparty": "Контрагент",
    "currency": "Валюта",
    "amount": "Сума до оплати",
    "due_date": "Дата оплати до",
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


class TestPrd005InvoicesRegisterStructure(HiveFirmTestCase):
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

    def _invoice(self):
        from beeone_app.tests.factories.sales import make_invoice_for_payment

        return make_invoice_for_payment()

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

    def test_dimensions_and_resource(self):
        reg = _register()
        dims = [row.fieldname for row in reg.fields if row.role == "Dimension"]
        self.assertEqual(dims, list(DIMENSIONS))
        fields = _fields()
        for name, doctype in DIMENSIONS.items():
            with self.subTest(dimension=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), doctype)
        self.assertEqual(fields["amount"]["fieldtype"], "Currency")
        self.assertEqual(str(fields["amount"].get("precision", "2")), "2")
        self.assertEqual(fields["due_date"]["fieldtype"], "Date")
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Resource"], ["amount"])
        roles = {row.fieldname: row.role for row in reg.fields}
        self.assertNotIn(roles.get("due_date"), ("Dimension", "Resource"))

    def test_no_control_negative(self):
        self.assertEqual([row.fieldname for row in _register().control_negative], [])

    def test_totals_mode_and_index(self):
        from frappe.beeone import db

        self.assertEqual(_register().totals, "Monthly turnovers + current balance")
        self.assertTrue(db.index_on("tab" + REGISTER, ["organization", "invoice"]))

    def test_restrict_rows_organization(self):
        roles = {row.fieldname: (row.role, bool(row.restrict_rows)) for row in _register().fields}
        for name in DIMENSIONS:
            self.assertEqual(roles[name], ("Dimension", name == "organization"), name)

    # ------------------------------------------------------------------ factory and overpayment

    def test_overpayment_allowed(self):
        from beeone_app.tests.factories.sales import make_invoices_register_row

        invoice = self._invoice()
        registrar = make_invoices_register_row(invoice, 100)
        self.assertEqual(registrar.docstatus, 1)
        self.assertEqual(_balance(invoice=invoice.name)["amount"], 100)
        make_invoices_register_row(invoice, 130, direction="expense")
        self.assertEqual(_balance(invoice=invoice.name)["amount"], -30)
        row = frappe.get_all(
            REGISTER,
            filters={"invoice": invoice.name},
            fields=["organization", "counterparty", "currency", "due_date"],
            limit=1,
        )[0]
        self.assertEqual(row.organization, invoice.organization)
        self.assertEqual(row.counterparty, invoice.counterparty)
        self.assertEqual(row.currency, invoice.currency)
        self.assertEqual(str(row.due_date), str(invoice.due_date))

    # ------------------------------------------------------------------ direct write and rights

    def test_direct_write_forbidden(self):
        invoice = self._invoice()
        doc = frappe.get_doc(
            {
                "doctype": REGISTER,
                "organization": invoice.organization,
                "invoice": invoice.name,
                "counterparty": invoice.counterparty,
                "currency": invoice.currency,
                "amount": 5,
            }
        )
        with self.assertRaises(PERMISSION_ERRORS):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"invoice": invoice.name}))

    def test_roles_read_only(self):
        from beeone_app.tests.factories.sales import make_invoices_register_row

        invoice = self._invoice()
        make_invoices_register_row(invoice, 70)
        name = frappe.db.get_value(REGISTER, {"invoice": invoice.name}, "name")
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
                    frappe.get_doc({"doctype": REGISTER, "invoice": invoice.name, "amount": 1}).insert()
        for role in NO_READ_ROLES:
            with self.subTest(no_read=role), self._user([role]):
                self.assertFalse(frappe.has_permission(REGISTER, "read"))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_list(REGISTER, filters={"name": name}, pluck="name")
        self.assertEqual(frappe.db.count(REGISTER, {"invoice": invoice.name}), 1)

    def test_rls_by_organization(self):
        from beeone_app.tests.factories.company import make_user
        from beeone_app.tests.factories.sales import make_invoices_register_row

        invoice_a, invoice_b = self._invoice(), self._invoice()
        make_invoices_register_row(invoice_a, 1)
        make_invoices_register_row(invoice_b, 2)
        row_a = frappe.db.get_value(REGISTER, {"invoice": invoice_a.name}, "name")
        row_b = frappe.db.get_value(REGISTER, {"invoice": invoice_b.name}, "name")
        user = make_user(roles=["Менеджер з продажу"])
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": invoice_a.organization}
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
