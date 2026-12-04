# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for GRO-005: Register «Payment Calendar» (Accumulation: Balance) — structure and rights.

Source of truth: docs/гроші/регістр-платіжний-календар.md («Призначення», «Структура», «Контроль»,
«Підсумки та продуктивність»). The write-off algorithm (GRO-302), the movements of documents and the report
belong to other tasks: not tested here.
"""

import csv
from beeone_app.tests.base import desk_names
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Payment Calendar"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "money" / "doctype" / "payment_calendar" / "payment_calendar.json"
UK_CSV = APP / "money" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Бухгалтер-обліковець", "Керівник", "Менеджер з продажу", "Закупівельник"]
NO_READ_ROLES = ["Касир"]

DIMENSIONS = [
    "payment_date",
    "organization",
    "direction",
    "cash_flow_item",
    "counterparty",
    "contract",
    "planning_document",
    "currency",
]
LINKS = {
    "organization": "Organization",
    "cash_flow_item": "Cash Flow Item",
    "counterparty": "Counterparty",
    "contract": "Counterparty Contract",
    "currency": "Currency",
}
UK_NAMES = {
    "payment_date": "Дата платежу",
    "direction": "Напрям",
    "planning_document": "Документ планування",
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


def _order(organization=None):
    from beeone_app.tests.factories.sales import make_customer_order

    return make_customer_order(**({"organization": organization} if organization else {}))


def _post(order, payment_date, amount_currency, **kwargs):
    from beeone_app.tests.factories.money import post_payment_calendar

    return post_payment_calendar(order.organization, order.name, payment_date, amount_currency=amount_currency, **kwargs)


class TestGro005PaymentCalendarStructure(HiveFirmTestCase):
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
        # `direction` is the dimension «Напрям платежу»: the movement field of the register must be another one
        self.assertNotEqual(reg.direction_field, "direction")

    def test_dimensions_order_and_types(self):
        reg = _register()
        dims = [row.fieldname for row in reg.fields if row.role == "Dimension" and row.fieldname != "planning_document_type"]
        self.assertEqual(dims, DIMENSIONS)
        fields = _fields()
        self.assertEqual(fields["payment_date"]["fieldtype"], "Date")
        for name, doctype in LINKS.items():
            with self.subTest(dimension=name):
                self.assertEqual(fields[name]["fieldtype"], "Link")
                self.assertEqual(fields[name].get("options"), doctype)
        self.assertEqual(fields["direction"]["fieldtype"], "Select")
        self.assertEqual(fields["planning_document"]["fieldtype"], "Dynamic Link")
        self.assertEqual(fields["planning_document"].get("options"), "planning_document_type")
        self.assertIn("planning_document_type", fields)
        self.assertEqual(fields["planning_document_type"]["fieldtype"], "Link")
        self.assertEqual(fields["planning_document_type"].get("options"), "DocType")

    def test_leading_dimension_and_rls(self):
        reg = _register()
        dims = [row.fieldname for row in reg.fields if row.role == "Dimension"]
        self.assertEqual(dims[0], "payment_date")
        restricted = {row.fieldname for row in reg.fields if row.restrict_rows}
        self.assertEqual(restricted, {"organization"})

    def test_direction_select_values(self):
        from beeone_app.money.enums import ids

        fields = _fields()
        options = [o for o in fields["direction"]["options"].split("\n") if o]
        self.assertEqual(options, ids("payment_direction"))
        self.assertEqual(set(options), {"receipt", "payment"})
        order = _order()
        for value in ("receipt", "payment"):
            with self.subTest(direction=value):
                _post(order, "2026-03-20", 10, direction=value)
                self.assertTrue(frappe.db.exists(REGISTER, {"planning_document": order.name, "direction": value}))
        with self.assertRaises(frappe.ValidationError):
            _post(order, "2026-03-20", 10, direction="other")
        self.assertFalse(frappe.db.exists(REGISTER, {"planning_document": order.name, "direction": "other"}))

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

    def test_plan_minus_fact(self):
        order = _order()
        _post(order, "2026-03-20", 1200)
        _post(order, "2026-03-20", 500, kind="expense")
        result = _balance(planning_document=order.name)
        self.assertEqual(result["amount_currency"], 700)
        self.assertEqual(result["amount"], 700)

    def test_negative_balance_allowed(self):
        order = _order()
        _post(order, "2026-03-20", 1200)
        _post(order, "2026-03-20", 1500, kind="expense")
        self.assertEqual(frappe.db.count(REGISTER, {"planning_document": order.name}), 2)
        result = _balance(planning_document=order.name)
        self.assertEqual(result["amount_currency"], -300)
        self.assertEqual(result["amount"], -300)

    def test_payment_date_in_key(self):
        order = _order()
        _post(order, "2026-03-20", 100)
        _post(order, "2026-04-20", 250)
        self.assertEqual(_balance(planning_document=order.name, payment_date="2026-03-20")["amount_currency"], 100)
        self.assertEqual(_balance(planning_document=order.name, payment_date="2026-04-20")["amount_currency"], 250)
        _post(order, "2026-03-20", 100, kind="expense")
        self.assertEqual(_balance(planning_document=order.name, payment_date="2026-03-20")["amount_currency"], 0)
        self.assertEqual(_balance(planning_document=order.name, payment_date="2026-04-20")["amount_currency"], 250)

    def test_monthly_turnovers_and_current_balance(self):
        self.assertEqual(_register().totals, "Monthly turnovers + current balance")

    def test_index_present(self):
        from frappe.beeone import db

        self.assertTrue(db.index_on("tab" + REGISTER, ["organization", "payment_date"]))

    # ------------------------------------------------------------------ rights

    def test_rls_by_organization(self):
        from beeone_app.tests.factories.company import make_user

        order_a = _order()
        order_b = _order()
        _post(order_a, "2026-03-20", 1)
        _post(order_b, "2026-03-20", 2)
        row_a = frappe.db.get_value(REGISTER, {"planning_document": order_a.name}, "name")
        row_b = frappe.db.get_value(REGISTER, {"planning_document": order_b.name}, "name")
        user = make_user(roles=["Бухгалтер-обліковець"])
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": order_a.organization}
        ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
        finally:
            frappe.set_user(previous)
        self.assertEqual(visible, [row_a])

    def test_read_only_roles(self):
        order = _order()
        _post(order, "2026-03-20", 100)
        name = frappe.db.get_value(REGISTER, {"planning_document": order.name}, "name")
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
                        {
                            "doctype": REGISTER,
                            "organization": order.organization,
                            "planning_document_type": "Customer Order",
                            "planning_document": order.name,
                            "amount": 1,
                            "amount_currency": 1,
                        }
                    ).insert()
        for role in NO_READ_ROLES:
            with self.subTest(no_read=role), self._user([role]):
                self.assertFalse(frappe.has_permission(REGISTER, "read"))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_list(REGISTER, filters={"name": name}, pluck="name")
        self.assertEqual(frappe.db.count(REGISTER, {"planning_document": order.name}), 1)

    def test_desk_entry(self):
        from beeone_app.money.platform import DESK

        self.assertIn(REGISTER, desk_names(DESK["money"]))

    # ------------------------------------------------------------------ factory and translations

    def test_factory_post_payment_calendar(self):
        from beeone_app.tests.factories.company import make_currency
        from beeone_app.tests.factories.money import make_cash_flow_item, post_payment_calendar

        order = _order()
        item = make_cash_flow_item(direction="receipt")
        currency = make_currency("USD").name
        registrar = post_payment_calendar(
            order.organization,
            order.name,
            "2026-05-10",
            direction="payment",
            amount_currency=40,
            amount=1600,
            currency=currency,
            cash_flow_item=item.name,
            counterparty=order.counterparty,
            contract=order.contract,
        )
        self.assertTrue(registrar.name)
        rows = frappe.get_all(
            REGISTER,
            filters={"planning_document": order.name},
            fields=[
                "organization",
                "payment_date",
                "direction",
                "cash_flow_item",
                "counterparty",
                "contract",
                "planning_document_type",
                "currency",
                "amount_currency",
                "amount",
            ],
        )
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row.organization, row.direction, row.currency), (order.organization, "payment", currency))
        self.assertEqual(str(row.payment_date), "2026-05-10")
        self.assertEqual((row.amount_currency, row.amount), (40, 1600))
        self.assertEqual((row.cash_flow_item, row.counterparty, row.contract), (item.name, order.counterparty, order.contract))
        self.assertEqual(row.planning_document_type, "Customer Order")
        default = _order()
        _post(default, "2026-05-10", 70)
        self.assertEqual(_balance(planning_document=default.name), {"amount_currency": 70, "amount": 70})

    def test_titles_uk(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertIn("Платіжний календар", by_source.get(REGISTER, set()))
        fields = _fields()
        for name, expected in UK_NAMES.items():
            label = fields[name].get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertIn(expected, by_source.get(label, set()), f"no uk translation of '{label}'")
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
