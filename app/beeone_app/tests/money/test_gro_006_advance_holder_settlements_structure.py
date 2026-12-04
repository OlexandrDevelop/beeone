# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for GRO-006: Register «Advance Holder Settlements» (Accumulation: Balance) — structure and rights.

Source of truth: docs/гроші/регістр-розрахунки-з-підзвітними.md («Призначення», «Структура», «Контроль»,
«Підсумки та продуктивність»). Queries of the balance (GRO-303) and the movements of the documents belong to other
tasks. Checks that need the documents Expense Report, Bank Payment and Opening Balance Entry (they do not exist yet)
are deferred: the documents of the issue are Cash Payments of the kind «advance_issue».
"""

import csv
from beeone_app.tests.base import desk_names
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Advance Holder Settlements"
OPTION = "use_advance_holders"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "money" / "doctype" / "advance_holder_settlements" / "advance_holder_settlements.json"
UK_CSV = APP / "money" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Бухгалтер-обліковець", "Керівник", "Касир"]
NO_READ_ROLES = ["Менеджер з продажу"]

DIMENSIONS = ["organization", "employee", "currency", "settlement_document"]
UK_NAMES = {
    "organization": "Організація",
    "employee": "Підзвітна особа",
    "currency": "Валюта",
    "settlement_document": "Документ розрахунків",
    "amount_currency": "Сума у валюті",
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


def _balance(**dims):
    from beeone_app.tests.factories.inventory import balance

    return balance(REGISTER, **dims)


def _issue(organization=None):
    """A Cash Payment «advance_issue» (the document of the issue) with its organization, employee and currency."""
    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.money import make_cash_payment

    organization = organization or make_organization().name
    doc = make_cash_payment(operation_kind="advance_issue", organization=organization)
    return doc


def _post(doc, amount_currency, **kwargs):
    from beeone_app.tests.factories.money import post_advance_settlement

    return post_advance_settlement(
        doc.organization, doc.advance_holder, doc.currency, doc.name, amount_currency, **kwargs
    )


class TestGro006AdvanceHolderSettlementsStructure(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.set_option(1)

    def set_option(self, value):
        from beeone_app.tests.factories.company import make_currency

        settings = frappe.get_doc("BeeOne Settings")
        # the factory cash box is UAH: the accounting currency must be UAH whatever an earlier test left in the settings
        settings.accounting_currency = make_currency("UAH").name
        if not settings.accounting_start_date:
            settings.accounting_start_date = "2026-01-01"
        settings.set(OPTION, value)
        settings.save(ignore_permissions=True)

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

    def test_register_kind(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "money")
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
        self.assertEqual(fields["organization"]["fieldtype"], "Link")
        self.assertEqual(fields["organization"].get("options"), "Organization")
        self.assertEqual(fields["employee"]["fieldtype"], "Link")
        self.assertEqual(fields["employee"].get("options"), "Employee")
        self.assertEqual(fields["currency"]["fieldtype"], "Link")
        self.assertEqual(fields["currency"].get("options"), "Currency")
        self.assertEqual(fields["settlement_document"]["fieldtype"], "Dynamic Link")
        self.assertEqual(fields["settlement_document"].get("options"), "settlement_document_type")
        self.assertIn("settlement_document_type", fields)
        for name in DIMENSIONS:
            with self.subTest(dimension=name):
                self.assertTrue(fields[name].get("reqd"), f"{name} must be mandatory")

    def test_no_register_dimension_for_debt_kind(self):
        reg = _register()
        registered = {row.fieldname for row in reg.fields}
        self.assertEqual(registered, set(DIMENSIONS) | {"amount_currency", "amount"})
        doc = _issue()
        _post(doc, 1000)
        _post(doc, 1200, kind="expense")
        key = {"employee": doc.advance_holder, "settlement_document": doc.name}
        self.assertEqual(_balance(**key), {"amount_currency": -200, "amount": -200})
        self.assertEqual(frappe.db.count(REGISTER, {"settlement_document": doc.name}), 2)

    def test_resources_not_controlled(self):
        fields = _fields()
        for name in ("amount_currency", "amount"):
            self.assertIn(fields[name]["fieldtype"], ("Currency", "Float"), name)
            self.assertEqual(str(fields[name].get("precision")), "2", name)
        reg = _register()
        resources = [r.fieldname for r in reg.fields if r.role == "Resource"]
        self.assertEqual(resources, ["amount_currency", "amount"])
        self.assertEqual([row.fieldname for row in reg.control_negative], [])

    # ------------------------------------------------------------------ balances

    def test_issue_and_report_balance(self):
        issue = _issue()
        _post(issue, 1000)
        _post(issue, 700, kind="expense")
        self.assertEqual(_balance(settlement_document=issue.name), {"amount_currency": 300, "amount": 300})
        self.assertEqual(_balance(employee=issue.advance_holder)["amount"], 300)

    def test_balance_per_settlement_document(self):
        first = _issue()
        second = _issue(first.organization)
        self.assertNotEqual(first.advance_holder, second.advance_holder)
        _post(first, 500)
        _post(second, 300)
        self.assertEqual(_balance(settlement_document=first.name)["amount_currency"], 500)
        self.assertEqual(_balance(settlement_document=second.name)["amount_currency"], 300)
        rows = frappe.get_all(
            REGISTER, filters={"settlement_document": ["in", [first.name, second.name]]}, pluck="settlement_document"
        )
        self.assertEqual(sorted(rows), sorted([first.name, second.name]))
        # the same employee with two issues: two separate keys of the balance
        third = _issue(first.organization)
        from beeone_app.tests.factories.money import post_advance_settlement

        post_advance_settlement(first.organization, first.advance_holder, first.currency, third.name, 40)
        self.assertEqual(_balance(employee=first.advance_holder, settlement_document=first.name)["amount"], 500)
        self.assertEqual(_balance(employee=first.advance_holder, settlement_document=third.name)["amount"], 40)

    def test_negative_balance_allowed(self):
        issue = _issue()
        _post(issue, 250, kind="expense")
        self.assertEqual(_balance(settlement_document=issue.name), {"amount_currency": -250, "amount": -250})
        self.assertEqual(frappe.db.count(REGISTER, {"settlement_document": issue.name}), 1)

    def test_monthly_turnovers_and_current_balance(self):
        self.assertEqual(_register().totals, "Monthly turnovers + current balance")

    def test_index_present(self):
        from frappe.beeone import db

        self.assertTrue(db.index_on("tab" + REGISTER, ["organization", "employee"]))

    # ------------------------------------------------------------------ functional option and desk

    def test_desk_entry(self):
        from beeone_app.money.platform import DESK

        found = None
        for item in DESK["money"]:
            if isinstance(item, dict) and (item.get("doctype") or item.get("target")) == REGISTER:
                found = item
            elif item == REGISTER:
                self.fail("Advance Holder Settlements must carry the functional option in DESK")
        self.assertIsNotNone(found, "Advance Holder Settlements is not registered in DESK['money']")
        self.assertEqual(found.get("functional_option"), OPTION)
        self.assertIn("Cash Balance", desk_names(DESK["money"]))

    def test_hidden_when_option_off(self):
        from beeone_app.core.desk import get_desk_sections

        def shown():
            with self._user(["Керівник"]) as user:
                items = get_desk_sections(user=user).get("money", [])
            return [i for i in items if i.get("doctype") == REGISTER]

        self.set_option(1)
        self.assertTrue(shown(), "register must be in the menu with use_advance_holders = 1")
        self.set_option(0)
        self.assertFalse(shown(), "register must be hidden with use_advance_holders = 0")
        self.set_option(1)
        self.assertTrue(shown())

    # ------------------------------------------------------------------ rights

    def test_rls_by_organization(self):
        from beeone_app.tests.factories.company import make_user

        doc_a = _issue()
        doc_b = _issue()
        _post(doc_a, 1)
        _post(doc_b, 2)
        row_a = frappe.db.get_value(REGISTER, {"settlement_document": doc_a.name}, "name")
        row_b = frappe.db.get_value(REGISTER, {"settlement_document": doc_b.name}, "name")
        restricted = {row.fieldname for row in _register().fields if row.restrict_rows}
        self.assertEqual(restricted, {"organization"})
        user = make_user(roles=["Бухгалтер-обліковець"])
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": doc_a.organization}
        ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
        finally:
            frappe.set_user(previous)
        self.assertEqual(visible, [row_a])

    def test_read_only_roles(self):
        issue = _issue()
        _post(issue, 100)
        name = frappe.db.get_value(REGISTER, {"settlement_document": issue.name}, "name")
        self.assertTrue(name)
        for permission in _data().get("permissions", []):
            for right in ("write", "create", "delete", "submit", "cancel"):
                self.assertFalse(permission.get(right), f"{right} must not be granted to {permission['role']}")
        values = {
            "doctype": REGISTER,
            "organization": issue.organization,
            "employee": issue.advance_holder,
            "currency": issue.currency,
            "settlement_document_type": "Cash Payment",
            "settlement_document": issue.name,
            "amount_currency": 1,
            "amount": 1,
        }
        for role in READ_ROLES:
            with self.subTest(role=role), self._user([role]):
                self.assertTrue(frappe.has_permission(REGISTER, "read", doc=name))
                self.assertEqual(frappe.get_list(REGISTER, filters={"name": name}, pluck="name"), [name])
                self.assertFalse(frappe.has_permission(REGISTER, "create"))
                self.assertFalse(frappe.has_permission(REGISTER, "write", doc=name))
                self.assertFalse(frappe.has_permission(REGISTER, "delete", doc=name))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_doc(values).insert()
        for role in NO_READ_ROLES:
            with self.subTest(no_read=role), self._user([role]):
                self.assertFalse(frappe.has_permission(REGISTER, "read"))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_list(REGISTER, filters={"name": name}, pluck="name")
        self.assertEqual(frappe.db.count(REGISTER, {"settlement_document": issue.name}), 1)

    def test_direct_write_forbidden(self):
        issue = _issue()
        doc = frappe.get_doc(
            {
                "doctype": REGISTER,
                "organization": issue.organization,
                "employee": issue.advance_holder,
                "currency": issue.currency,
                "settlement_document_type": "Cash Payment",
                "settlement_document": issue.name,
                "amount_currency": 10,
                "amount": 10,
            }
        )
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"settlement_document": issue.name}))

    # ------------------------------------------------------------------ factory and translations

    def test_factory(self):
        issue = _issue()
        registrar = _post(issue, 40, amount=1600, kind="receipt", date="2026-03-15")
        self.assertTrue(registrar.name)
        rows = frappe.get_all(
            REGISTER,
            filters={"settlement_document": issue.name},
            fields=[
                "organization",
                "employee",
                "currency",
                "settlement_document_type",
                "amount_currency",
                "amount",
                "posting_date",
            ],
        )
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row.organization, row.employee, row.currency), (issue.organization, issue.advance_holder, issue.currency))
        self.assertEqual(row.settlement_document_type, "Cash Payment")
        self.assertEqual((row.amount_currency, row.amount), (40, 1600))
        self.assertEqual(str(row.posting_date), "2026-03-15")
        default = _issue()
        _post(default, 70)
        self.assertEqual(_balance(settlement_document=default.name), {"amount_currency": 70, "amount": 70})

    def test_titles_uk(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertIn("Розрахунки з підзвітними особами", by_source.get(REGISTER, set()))
        fields = _fields()
        for name, expected in UK_NAMES.items():
            label = fields[name].get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertIn(expected, by_source.get(label, set()), f"no uk translation of '{label}'")
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
