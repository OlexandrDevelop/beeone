# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for GRO-004: Register «Cash Balance» (Accumulation: Balance) — structure and rights.

Source of truth: docs/гроші/регістр-грошові-кошти.md («Структура», «Контроль», «Підсумки та продуктивність»).
The negative-balance control (GRO-300), balance queries (GRO-301) and the movements of documents belong to other tasks.
"""

import csv
from beeone_app.tests.base import desk_names
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Cash Balance"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "money" / "doctype" / "cash_balance" / "cash_balance.json"
UK_CSV = APP / "money" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Бухгалтер-обліковець", "Керівник", "Касир"]
NO_READ_ROLES = ["Менеджер з продажу"]

DIMENSIONS = ["organization", "cash_kind", "cash_account", "currency"]
UK_NAMES = {
    "organization": "Організація",
    "cash_kind": "Тип грошових коштів",
    "cash_account": "Каса / банківський рахунок",
    "currency": "Валюта",
    "amount_currency": "Сума у валюті",
    "amount": "Сума в валюті обліку",
    "cash_flow_item": "Стаття руху грошових коштів",
    "counterparty": "Контрагент",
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


def _cash(organization=None, **values):
    """A cash box (own organization unless given) and its currency."""
    from beeone_app.tests.factories.company import make_cash_box

    box = make_cash_box(**({"organization": organization} if organization else {}), **values)
    return box


def _post(box, amount_currency, **kwargs):
    from beeone_app.tests.factories.money import post_cash_balance

    return post_cash_balance(box.organization, "cash", box.name, box.currency, amount_currency, **kwargs)


class TestGro004CashBalanceStructure(HiveFirmTestCase):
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
        self.assertEqual(fields["currency"]["fieldtype"], "Link")
        self.assertEqual(fields["currency"].get("options"), "Currency")
        self.assertEqual(fields["cash_kind"]["fieldtype"], "Select")
        from beeone_app.money.enums import ids

        options = [o for o in fields["cash_kind"]["options"].split("\n") if o]
        self.assertEqual(options, ids("cash_kind"))
        self.assertEqual(fields["cash_account"]["fieldtype"], "Dynamic Link")
        self.assertEqual(fields["cash_account"].get("options"), "cash_account_type")
        self.assertIn("cash_account_type", fields)
        for name in DIMENSIONS:
            with self.subTest(dimension=name):
                self.assertTrue(fields[name].get("reqd"), f"{name} must be mandatory")

    def test_resources(self):
        fields = _fields()
        for name in ("amount_currency", "amount"):
            self.assertIn(fields[name]["fieldtype"], ("Currency", "Float"), name)
            self.assertEqual(str(fields[name].get("precision")), "2", name)
        reg = _register()
        resources = [r.fieldname for r in reg.fields if r.role == "Resource"]
        self.assertEqual(resources, ["amount_currency", "amount"])
        self.assertEqual([row.fieldname for row in reg.control_negative], ["amount_currency"])

    def test_requisites_not_dimensions(self):
        reg = _register()
        registered = {row.fieldname for row in reg.fields}
        self.assertFalse({"cash_flow_item", "counterparty"} & registered)
        fields = _fields()
        self.assertEqual(fields["cash_flow_item"]["fieldtype"], "Link")
        self.assertEqual(fields["cash_flow_item"].get("options"), "Cash Flow Item")
        self.assertEqual(fields["counterparty"]["fieldtype"], "Link")
        self.assertEqual(fields["counterparty"].get("options"), "Counterparty")
        from beeone_app.tests.factories.money import make_cash_flow_item

        box = _cash()
        first = make_cash_flow_item(direction="receipt")
        second = make_cash_flow_item(direction="receipt")
        _post(box, 1000, cash_flow_item=first.name)
        _post(box, 500, cash_flow_item=second.name)
        self.assertEqual(_balance(cash_account=box.name)["amount_currency"], 1500)
        self.assertEqual(frappe.db.count(REGISTER, {"cash_account": box.name}), 2)

    def test_cash_account_type_follows_kind(self):
        from beeone_app.tests.factories.company import make_bank_account
        from beeone_app.tests.factories.money import post_cash_balance

        box = _cash()
        _post(box, 10)
        self.assertEqual(frappe.db.get_value(REGISTER, {"cash_account": box.name}, "cash_account_type"), "Cash Box")
        account = make_bank_account()
        post_cash_balance(account.owner, "bank", account.name, account.currency, 20)
        self.assertEqual(
            frappe.db.get_value(REGISTER, {"cash_account": account.name}, "cash_account_type"), "Bank Account"
        )
        doc = frappe.get_doc(
            {"doctype": REGISTER, "organization": box.organization, "cash_kind": "cash", "cash_account": box.name}
        )
        doc.validate()
        self.assertEqual(doc.cash_account_type, "Cash Box")

    def test_cash_kind_mismatch_rejected(self):
        from beeone_app.tests.factories.company import make_bank_account
        from beeone_app.tests.factories.money import post_cash_balance

        account = make_bank_account()
        with self.assertRaises(frappe.ValidationError):
            post_cash_balance(account.owner, "cash", account.name, account.currency, 10)
        self.assertFalse(frappe.db.exists(REGISTER, {"cash_account": account.name}))
        box = _cash()
        with self.assertRaises(frappe.ValidationError):
            post_cash_balance(box.organization, "bank", box.name, box.currency, 10)
        self.assertFalse(frappe.db.exists(REGISTER, {"cash_account": box.name}))

    # ------------------------------------------------------------------ balances

    def test_receipt_and_expense_balance(self):
        box = _cash()
        _post(box, 1000)
        _post(box, 300, kind="expense")
        self.assertEqual(_balance(cash_account=box.name)["amount_currency"], 700)
        self.assertEqual(_balance(cash_account=box.name)["amount"], 700)

    def test_zero_currency_amount_with_amount_allowed(self):
        box = _cash()
        _post(box, 100)
        _post(box, 0, amount=25)
        result = _balance(cash_account=box.name)
        self.assertEqual(result["amount_currency"], 100)
        self.assertEqual(result["amount"], 125)

    def test_monthly_turnovers_and_current_balance(self):
        self.assertEqual(_register().totals, "Monthly turnovers + current balance")

    def test_index_present(self):
        from frappe.beeone import db

        reg = _register()
        table = "tab" + REGISTER
        self.assertTrue(db.index_on(table, ["organization", "cash_account", reg.date_field]))

    # ------------------------------------------------------------------ rights

    def test_rls_by_organization(self):
        from beeone_app.tests.factories.company import make_user

        box_a = _cash()
        box_b = _cash()
        _post(box_a, 1)
        _post(box_b, 2)
        row_a = frappe.db.get_value(REGISTER, {"cash_account": box_a.name}, "name")
        row_b = frappe.db.get_value(REGISTER, {"cash_account": box_b.name}, "name")
        roles = _register().fields
        restricted = {row.fieldname for row in roles if row.restrict_rows}
        self.assertEqual(restricted, {"organization"})
        user = make_user(roles=["Бухгалтер-обліковець"])
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": box_a.organization}
        ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
        finally:
            frappe.set_user(previous)
        self.assertEqual(visible, [row_a])

    def test_read_only_roles(self):
        box = _cash()
        _post(box, 100)
        name = frappe.db.get_value(REGISTER, {"cash_account": box.name}, "name")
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
                        {"doctype": REGISTER, "cash_account": box.name, "amount": 1, "amount_currency": 1}
                    ).insert()
        for role in NO_READ_ROLES:
            with self.subTest(no_read=role), self._user([role]):
                self.assertFalse(frappe.has_permission(REGISTER, "read"))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_list(REGISTER, filters={"name": name}, pluck="name")
        self.assertEqual(frappe.db.count(REGISTER, {"cash_account": box.name}), 1)

    def test_direct_write_forbidden(self):
        box = _cash()
        doc = frappe.get_doc(
            {
                "doctype": REGISTER,
                "organization": box.organization,
                "cash_kind": "cash",
                "cash_account": box.name,
                "currency": box.currency,
                "amount_currency": 10,
                "amount": 10,
            }
        )
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"cash_account": box.name}))

    def test_desk_entry(self):
        from beeone_app.money.platform import DESK

        self.assertIn(REGISTER, desk_names(DESK["money"]))

    # ------------------------------------------------------------------ factory and translations

    def test_factory_post_cash_balance(self):
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.money import make_cash_flow_item

        box = _cash()
        item = make_cash_flow_item(direction="receipt")
        counterparty = make_counterparty()
        registrar = _post(
            box, 40, amount=1600, kind="receipt", date="2026-03-15", cash_flow_item=item.name, counterparty=counterparty.name
        )
        self.assertTrue(registrar.name)
        row = frappe.get_all(
            REGISTER,
            filters={"cash_account": box.name},
            fields=[
                "organization",
                "cash_kind",
                "currency",
                "amount_currency",
                "amount",
                "cash_flow_item",
                "counterparty",
                "posting_date",
            ],
        )
        self.assertEqual(len(row), 1)
        row = row[0]
        self.assertEqual((row.organization, row.cash_kind, row.currency), (box.organization, "cash", box.currency))
        self.assertEqual((row.amount_currency, row.amount), (40, 1600))
        self.assertEqual((row.cash_flow_item, row.counterparty), (item.name, counterparty.name))
        self.assertEqual(str(row.posting_date), "2026-03-15")
        self.assertEqual(_balance(cash_account=box.name)["amount"], 1600)
        default = _cash()
        _post(default, 70)
        self.assertEqual(_balance(cash_account=default.name), {"amount_currency": 70, "amount": 70})

    def test_titles_uk(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertIn("Грошові кошти", by_source.get(REGISTER, set()))
        fields = _fields()
        for name, expected in UK_NAMES.items():
            label = fields[name].get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertIn(expected, by_source.get(label, set()), f"no uk translation of '{label}'")
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
