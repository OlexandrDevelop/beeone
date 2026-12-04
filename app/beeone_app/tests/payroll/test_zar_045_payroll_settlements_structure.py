# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for ZAR-045: Register «Payroll Settlements» (Accumulation: Balance) — structure and rights.

Source of truth: docs/зарплата/регістр-розрахунки-з-персоналом.md («Призначення», «Структура», «Контроль»,
«Підсумки та продуктивність»). Writing by the accrual (ZAR-070), the payments and the reading of the debt (ZAR-046)
belong to other tasks; the registrars Cash Payment/Bank Payment/Opening Balance Entry movements are deferred, the
movements here are written by the test registrar of the factory.
Role names: the spec says «Бухгалтер»; the accountant role of the project is «Бухгалтер-обліковець».
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Payroll Settlements"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "payroll" / "doctype" / "payroll_settlements" / "payroll_settlements.json"
UK_CSV = APP / "payroll" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Бухгалтер-обліковець", "Кадровик"]
NO_READ_ROLES = ["Менеджер з продажу", "Касир"]
VIEW_RIGHT = "Бачити зарплату"
DIMENSIONS = ["organization", "employee", "pay_period"]
UK_NAMES = {
    "organization": "Організація",
    "employee": "Співробітник",
    "pay_period": "Місяць нарахування",
    "amount": "Сума",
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

    return balance(REGISTER, **dims)["amount"]


def _row(**values):
    from beeone_app.tests.factories.payroll import make_payroll_settlements_row

    return make_payroll_settlements_row(**values)


def _employee():
    from beeone_app.tests.factories.payroll import make_employee

    return make_employee()


class TestZar045PayrollSettlementsStructure(HiveFirmTestCase):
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
        self.assertEqual(str(data["module"]).lower(), "payroll")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Balance")
        self.assertEqual(reg.register_doctype, REGISTER)
        for attr in ("registrar_field", "registrar_type_field", "date_field", "time_field", "direction_field"):
            self.assertTrue(reg.get(attr), f"Register has no {attr}")
            self.assertTrue(frappe.get_meta(REGISTER).has_field(reg.get(attr)), attr)

    def test_dimensions_resource(self):
        reg = _register()
        dims = [row.fieldname for row in reg.fields if row.role == "Dimension"]
        self.assertEqual(dims, DIMENSIONS)
        resources = [row.fieldname for row in reg.fields if row.role == "Resource"]
        self.assertEqual(resources, ["amount"])
        fields = _fields()
        self.assertEqual((fields["organization"]["fieldtype"], fields["organization"].get("options")), ("Link", "Organization"))
        self.assertEqual((fields["employee"]["fieldtype"], fields["employee"].get("options")), ("Link", "Employee"))
        self.assertEqual(fields["pay_period"]["fieldtype"], "Date")
        for name in DIMENSIONS:
            with self.subTest(dimension=name):
                self.assertTrue(fields[name].get("reqd"), f"{name} must be mandatory")
        self.assertEqual(fields["amount"]["fieldtype"], "Currency")
        self.assertEqual(str(fields["amount"].get("precision")), "2")

    def test_no_negative_control(self):
        self.assertEqual([row.fieldname for row in _register().control_negative], [])

    def test_amount_needs_view_right(self):
        """The amounts are a permission level read only with the right «Бачити зарплату»."""
        meta = frappe.get_meta(REGISTER)
        level = int(meta.get_field("amount").permlevel or 0)
        self.assertGreater(level, 0)
        roles = {p.role for p in meta.permissions if int(p.permlevel or 0) == level and p.read}
        self.assertIn(VIEW_RIGHT, roles)
        self.assertFalse({p.role for p in meta.permissions if int(p.permlevel or 0) == level and p.write})
        row = _row()
        name = frappe.db.get_value(REGISTER, {"registrar": row.name}, "name")
        with self._user(["Бухгалтер-обліковець"]):
            self.assertNotIn(level, frappe.get_meta(REGISTER).get_permlevel_access("read"))
            self.assertEqual(frappe.get_list(REGISTER, filters={"name": name}, pluck="name"), [name])
        with self._user(["Бухгалтер-обліковець", VIEW_RIGHT]):
            self.assertIn(level, frappe.get_meta(REGISTER).get_permlevel_access("read"))

    # ------------------------------------------------------------------ balances

    def test_balance_by_pay_period(self):
        employee = _employee()
        key = {"organization": employee.organization, "employee": employee.name}
        _row(**key, pay_period="2026-03-01", amount=15400, kind="receipt")
        _row(**key, pay_period="2026-03-01", amount=5000, kind="expense")
        self.assertEqual(_balance(**key, pay_period="2026-03-01"), 10400)
        self.assertEqual(_balance(**key, pay_period="2026-02-01"), 0)
        self.assertEqual(_balance(**key), 10400)

    def test_negative_balance_allowed(self):
        employee = _employee()
        key = {"organization": employee.organization, "employee": employee.name, "pay_period": "2026-03-01"}
        _row(**key, amount=15400, kind="receipt")
        _row(**key, amount=20000, kind="expense")
        self.assertEqual(_balance(**key), -4600)
        self.assertEqual(frappe.db.count(REGISTER, {"employee": employee.name}), 2)

    def test_current_balance_and_turnovers(self):
        from frappe.beeone.registers import query

        employee = _employee()
        key = {"organization": employee.organization, "employee": employee.name, "pay_period": "2026-03-01"}
        _row(**key, amount=15400, kind="receipt", date="2026-03-31")
        _row(**key, amount=5000, kind="expense", date="2026-04-10")
        self.assertEqual(_register().totals, "Monthly turnovers + current balance")
        current = query.current_balance(REGISTER, filters=key)
        self.assertEqual(sum(r["amount"] for r in current), 10400)
        march = query.turnover(REGISTER, "2026-03-01", "2026-03-31", filters=key)
        self.assertEqual(sum(r["amount"] for r in march), 15400)
        april = query.turnover(REGISTER, "2026-04-01", "2026-04-30", filters=key)
        self.assertEqual(sum(r["amount"] for r in april), -5000)
        total = query.balance(REGISTER, at="2026-12-31", filters=key)
        self.assertEqual(sum(r["amount"] for r in total), sum(r["amount"] for r in current))

    def test_index_defined(self):
        from frappe.beeone import db

        self.assertTrue(db.index_on("tab" + REGISTER, ["organization", "employee", "pay_period"]))

    # ------------------------------------------------------------------ rights

    def test_rls_by_organization(self):
        from beeone_app.tests.factories.company import make_user

        emp_a, emp_b = _employee(), _employee()
        _row(organization=emp_a.organization, employee=emp_a.name)
        _row(organization=emp_b.organization, employee=emp_b.name)
        row_a = frappe.db.get_value(REGISTER, {"employee": emp_a.name}, "name")
        row_b = frappe.db.get_value(REGISTER, {"employee": emp_b.name}, "name")
        restricted = {row.fieldname for row in _register().fields if row.restrict_rows}
        self.assertEqual(restricted, {"organization"})
        user = make_user(roles=["Бухгалтер-обліковець"])
        frappe.get_doc(
            {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": emp_a.organization}
        ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            visible = frappe.get_list(REGISTER, filters={"name": ["in", [row_a, row_b]]}, pluck="name")
        finally:
            frappe.set_user(previous)
        self.assertEqual(visible, [row_a])

    def test_read_only_roles(self):
        employee = _employee()
        _row(organization=employee.organization, employee=employee.name)
        name = frappe.db.get_value(REGISTER, {"employee": employee.name}, "name")
        self.assertTrue(name)
        for permission in _data().get("permissions", []):
            for right in ("write", "create", "delete", "submit", "cancel"):
                self.assertFalse(permission.get(right), f"{right} must not be granted to {permission['role']}")
        values = {
            "doctype": REGISTER,
            "organization": employee.organization,
            "employee": employee.name,
            "pay_period": "2026-03-01",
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
        self.assertEqual(frappe.db.count(REGISTER, {"employee": employee.name}), 1)

    def test_direct_write_forbidden(self):
        employee = _employee()
        doc = frappe.get_doc(
            {
                "doctype": REGISTER,
                "organization": employee.organization,
                "employee": employee.name,
                "pay_period": "2026-03-01",
                "amount": 10,
            }
        )
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"employee": employee.name}))

    # ------------------------------------------------------------------ factory and translations

    def test_factory_row(self):
        employee = _employee()
        registrar = _row(
            organization=employee.organization,
            employee=employee.name,
            pay_period="2026-02-01",
            amount=700,
            kind="expense",
            date="2026-03-15",
        )
        self.assertTrue(registrar.name)
        rows = frappe.get_all(
            REGISTER,
            filters={"employee": employee.name},
            fields=["organization", "pay_period", "amount", "posting_date", "direction"],
        )
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row.organization, employee.organization)
        self.assertEqual(str(row.pay_period), "2026-02-01")
        self.assertEqual(row.amount, -700)
        self.assertEqual(str(row.posting_date), "2026-03-15")
        self.assertEqual(row.direction, "expense")
        default = _row()
        rows = frappe.get_all(REGISTER, filters={"registrar": default.name}, fields=["pay_period", "amount"])
        self.assertEqual([(str(r.pay_period), r.amount) for r in rows], [("2026-03-01", 15400)])

    def test_titles_uk(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertIn("Розрахунки з персоналом", by_source.get(REGISTER, set()))
        fields = _fields()
        for name, expected in UK_NAMES.items():
            label = fields[name].get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertIn(expected, by_source.get(label, set()), f"no uk translation of '{label}'")
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
