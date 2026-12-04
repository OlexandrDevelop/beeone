# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for ZAR-044: Register «Payroll Register» (Accumulation: Turnover) — structure and rights.

Source of truth: docs/зарплата/регістр-нарахування-і-утримання.md («Структура», «Хто пише», «Контроль»,
«Підсумки та продуктивність»). Differences from the task spec, the docs win:
- the spec says «Бухгалтер»; the accountant role of the project is «Бухгалтер-обліковець»;
- the docs list the dimension `production_order` (ZAR-066) and its index; the spec leaves both to ZAR-066, so the
  tests neither require nor forbid them;
- «Структурні одиниці» of the docs is the DocType «Business Unit» of the code.
Writing by the accrual (ZAR-069) is deferred; the movements here are written by the test registrar of the factory.
"""

import csv
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "Payroll Register"
APP = Path(__file__).resolve().parents[2]
JSON_PATH = APP / "payroll" / "doctype" / "payroll_register" / "payroll_register.json"
UK_CSV = APP / "payroll" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Бухгалтер-обліковець", "Кадровик"]
NO_READ_ROLES = ["Менеджер з продажу", "Касир"]
VIEW_RIGHT = "Бачити зарплату"
DIMENSIONS = ["organization", "employee", "pay_period", "record_kind", "earning_kind", "department", "business_line"]
LINKS = {
    "organization": "Organization",
    "employee": "Employee",
    "earning_kind": "Earning Deduction Kind",
    "department": "Business Unit",
    "business_line": "Business Line",
}
UK_NAMES = {
    "organization": "Організація",
    "employee": "Співробітник",
    "pay_period": "Місяць нарахування",
    "record_kind": "Вид запису",
    "earning_kind": "Вид нарахування / утримання",
    "department": "Підрозділ",
    "business_line": "Напрям діяльності",
    "amount": "Сума",
    "base_amount": "База",
}


def _data():
    assert JSON_PATH.is_file(), f"DocType definition is missing: {JSON_PATH}"
    return json.loads(JSON_PATH.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _data()["fields"]}


def _register():
    assert frappe.db.exists("Register", REGISTER), f"Register '{REGISTER}' is missing"
    return frappe.get_doc("Register", REGISTER)


def _row(**values):
    from beeone_app.tests.factories.payroll import make_payroll_register_row

    return make_payroll_register_row(**values)


def _employee():
    from beeone_app.tests.factories.payroll import make_employee

    return make_employee()


class TestZar044PayrollRegisterStructure(HiveFirmTestCase):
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

    def test_register_kind_turnover(self):
        data = _data()
        self.assertEqual(data["name"], REGISTER)
        self.assertEqual(str(data["module"]).lower(), "payroll")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        self.assertFalse(data.get("is_submittable"))
        reg = _register()
        self.assertEqual(reg.register_kind, "Accumulation: Turnover")
        self.assertEqual(reg.register_doctype, REGISTER)
        for attr in ("registrar_field", "registrar_type_field", "line_no_field", "date_field", "time_field", "direction_field"):
            self.assertTrue(reg.get(attr), f"Register has no {attr}")
            self.assertTrue(frappe.get_meta(REGISTER).has_field(reg.get(attr)), attr)

    def test_dimensions(self):
        reg = _register()
        dims = [row.fieldname for row in reg.fields if row.role == "Dimension"]
        # production_order is added by ZAR-066: it may follow the seven dimensions
        self.assertEqual([d for d in dims if d != "production_order"], DIMENSIONS)
        fields = _fields()
        for name, target in LINKS.items():
            with self.subTest(dimension=name):
                self.assertEqual((fields[name]["fieldtype"], fields[name].get("options")), ("Link", target))
        self.assertEqual(fields["pay_period"]["fieldtype"], "Date")
        self.assertEqual(fields["record_kind"]["fieldtype"], "Select")
        options = [o for o in str(fields["record_kind"].get("options")).split("\n") if o]
        self.assertEqual(options, ["accrued", "withheld", "employer_contribution"])

    def test_resources(self):
        fields = _fields()
        for name, precision, fieldtype in (("amount", "2", "Currency"), ("base_amount", "2", "Currency"), ("qty", "3", "Float")):
            with self.subTest(resource=name):
                self.assertEqual(fields[name]["fieldtype"], fieldtype)
                self.assertEqual(str(fields[name].get("precision")), precision)
        reg = _register()
        self.assertEqual([r.fieldname for r in reg.fields if r.role == "Resource"], ["amount", "base_amount", "qty"])

    def test_no_negative_control(self):
        self.assertEqual([row.fieldname for row in _register().control_negative], [])
        employee = _employee()
        key = {"organization": employee.organization, "employee": employee.name, "pay_period": "2026-03-01"}
        _row(**key, amount=10)
        self.assertEqual(frappe.db.count(REGISTER, {"employee": employee.name}), 1)

    def test_monthly_turnover_totals(self):
        from frappe.beeone.registers import query

        employee = _employee()
        key = {"organization": employee.organization, "employee": employee.name, "pay_period": "2026-03-01"}
        _row(**key, amount=1000, date="2026-03-10")
        _row(**key, amount=1000, date="2026-03-20")
        _row(**key, amount=500, date="2026-04-05")
        self.assertEqual(_register().totals, "Monthly turnovers")
        march = query.turnover(REGISTER, "2026-03-01", "2026-03-31", filters=key)
        self.assertEqual(sum(r["amount"] for r in march), 2000)
        april = query.turnover(REGISTER, "2026-04-01", "2026-04-30", filters=key)
        self.assertEqual(sum(r["amount"] for r in april), 500)
        self.assertEqual(sum(r["amount"] for r in query.turnover(REGISTER, "2026-05-01", "2026-05-31", filters=key)), 0)

    def test_indexes_defined(self):
        from frappe.beeone import db

        table = "tab" + REGISTER
        self.assertTrue(db.index_on(table, ["organization", "pay_period", "employee"]))
        self.assertTrue(db.index_on(table, ["earning_kind"]))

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

    def test_amount_requires_salary_view_right(self):
        """The money resources are a permission level read only with the right «Бачити зарплату»."""
        meta = frappe.get_meta(REGISTER)
        row = _row()
        name = frappe.db.get_value(REGISTER, {"registrar": row.name}, "name")
        levels = set()
        for field in ("amount", "base_amount"):
            level = int(meta.get_field(field).permlevel or 0)
            self.assertGreater(level, 0, f"{field} must be on a protected permission level")
            levels.add(level)
            roles = {p.role for p in meta.permissions if int(p.permlevel or 0) == level and p.read}
            self.assertIn(VIEW_RIGHT, roles)
            self.assertFalse({p.role for p in meta.permissions if int(p.permlevel or 0) == level and p.write})
        with self._user(["Бухгалтер-обліковець"]):
            access = frappe.get_meta(REGISTER).get_permlevel_access("read")
            for level in levels:
                self.assertNotIn(level, access)
            self.assertEqual(frappe.get_list(REGISTER, filters={"name": name}, pluck="name"), [name])
        with self._user(["Кадровик"]):
            for level in levels:
                self.assertNotIn(level, frappe.get_meta(REGISTER).get_permlevel_access("read"))
        with self._user(["Бухгалтер-обліковець", VIEW_RIGHT]):
            for level in levels:
                self.assertIn(level, frappe.get_meta(REGISTER).get_permlevel_access("read"))

    def test_read_only_roles(self):
        employee = _employee()
        _row(organization=employee.organization, employee=employee.name)
        name = frappe.db.get_value(REGISTER, {"employee": employee.name}, "name")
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
        for role in NO_READ_ROLES:
            with self.subTest(no_read=role), self._user([role]):
                self.assertFalse(frappe.has_permission(REGISTER, "read"))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_list(REGISTER, filters={"name": name}, pluck="name")
        self.assertEqual(frappe.db.count(REGISTER, {"employee": employee.name}), 1)

    def test_direct_write_forbidden(self):
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        employee = _employee()
        doc = frappe.get_doc(
            {
                "doctype": REGISTER,
                "organization": employee.organization,
                "employee": employee.name,
                "pay_period": "2026-03-01",
                "record_kind": "accrued",
                "earning_kind": make_earning_deduction_kind().name,
                "amount": 10,
            }
        )
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists(REGISTER, {"employee": employee.name}))
        for role in READ_ROLES:
            with self.subTest(role=role), self._user([role]):
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_doc(doc.as_dict()).insert()

    def test_permission_hooks(self):
        module = "beeone_app.payroll.doctype.payroll_register.payroll_register"
        self.assertIn(f"{module}.has_permission", frappe.get_hooks("has_permission").get(REGISTER, []))
        self.assertIn(
            f"{module}.permission_query_conditions", frappe.get_hooks("permission_query_conditions").get(REGISTER, [])
        )

    # ------------------------------------------------------------------ factory and translations

    def test_factory_row(self):
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        employee = _employee()
        kind = make_earning_deduction_kind().name
        registrar = _row(
            organization=employee.organization,
            employee=employee.name,
            earning_kind=kind,
            pay_period="2026-02-01",
            record_kind="withheld",
            amount=180,
            base_amount=1000,
            qty=8.5,
            date="2026-03-15",
        )
        self.assertTrue(registrar.name)
        rows = frappe.get_all(
            REGISTER,
            filters={"employee": employee.name},
            fields=["organization", "earning_kind", "pay_period", "record_kind", "amount", "base_amount", "qty",
                    "posting_date", "registrar"],
        )
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row.organization, row.earning_kind, row.record_kind), (employee.organization, kind, "withheld"))
        self.assertEqual(str(row.pay_period), "2026-02-01")
        self.assertEqual((row.amount, row.base_amount, row.qty), (180, 1000, 8.5))
        self.assertEqual(str(row.posting_date), "2026-03-15")
        self.assertEqual(row.registrar, registrar.name)
        default = _row()
        rows = frappe.get_all(
            REGISTER, filters={"registrar": default.name}, fields=["pay_period", "record_kind", "amount", "department"]
        )
        self.assertEqual([(str(r.pay_period), r.record_kind, r.amount) for r in rows], [("2026-03-01", "accrued", 1000)])
        self.assertFalse(rows[0].department)

    def test_titles_uk(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        self.assertIn("Нарахування і утримання", by_source.get(REGISTER, set()))
        fields = _fields()
        for name, expected in UK_NAMES.items():
            label = fields[name].get("label")
            with self.subTest(field=name):
                self.assertTrue(label, f"{name} has no label")
                self.assertIn(expected, by_source.get(label, set()), f"no uk translation of '{label}'")
        for row in rows:
            self.assertGreaterEqual(len(row), 2, row)
            self.assertLessEqual(len(row), 3, f"unquoted comma in {row}")
