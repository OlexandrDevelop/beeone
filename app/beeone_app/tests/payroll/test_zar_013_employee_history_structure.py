# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for ZAR-013: the periodic information register Employee History.

Source of truth: docs/зарплата/кадрові-дані.md (sections «Структура», «Підсумки та продуктивність»).
Where the task text differs from the docs, the docs win:
- the department link targets the DocType ``Business Unit`` (docs identifier of «Структурні одиниці»,
  as in Employee), not "Structural Unit";
- the register date field is named ``period`` (the task text: index on (employee, period)).

Out of scope (later tasks): ``work_schedule`` (ZAR-018), ``basis_document`` and the registrar link
(ZAR-016), chronology control (ZAR-014). The docs section «Структура» sets no rights for the register,
so there are no role tests.
"""

import csv
import json
from pathlib import Path

import frappe

from beeone_app.payroll import enums
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Employee History"


def _make_history(**values):
    """Forward to make_employee_history in factories/payroll.py."""
    try:
        from beeone_app.tests.factories.payroll import make_employee_history as factory
    except (ImportError, AttributeError) as exc:
        raise NotImplementedError("Factory make_employee_history is not implemented") from exc
    return factory(**values)


class TestZar013EmployeeHistoryStructure(HiveFirmTestCase):
    # ----------------------------------------------------------------- helpers
    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _load_doctype(self) -> dict:
        path = self._app_root() / "payroll" / "doctype" / "employee_history" / "employee_history.json"
        if not path.is_file():
            self.fail(f"DocType 'Employee History' JSON file is missing: {path}")
        with path.open(encoding="utf-8") as f:
            return json.load(f)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._load_doctype().get("fields", []) if f.get("fieldname")}

    def _assert_registered(self):
        if not frappe.db.exists("DocType", DOCTYPE):
            self.fail("DocType 'Employee History' is not registered in the database")

    def _register(self):
        self._assert_registered()
        if not frappe.db.exists("Register", DOCTYPE):
            self.fail("Register 'Employee History' is not registered in the platform Register table")
        return frappe.get_doc("Register", DOCTYPE)

    def _employee(self):
        from beeone_app.tests.factories.payroll import make_employee

        return make_employee().name

    def _slice(self, employee, at):
        from frappe.beeone.registers import slice_last

        return slice_last(DOCTYPE, at=at, filters={"employee": employee})

    # ------------------------------------------------------------------- tests
    def test_register_kind_periodic_information(self):
        """Information: Periodic, день, ведучий вимір employee, підсумків немає, DocType у модулі payroll."""
        reg = self._register()
        self.assertEqual(reg.register_kind, "Information: Periodic")
        self.assertEqual(reg.date_field, "period")
        self.assertIn(reg.totals, (None, False, "", "None"), "підсумки не потрібні")

        data = self._load_doctype()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module", "")).strip().lower(), "payroll")
        for flag in ("issingle", "istable", "is_submittable"):
            self.assertEqual(data.get(flag, 0), 0, flag)

        fields = self._fields()
        self.assertEqual(fields["period"]["fieldtype"], "Date")
        self.assertTrue(fields["period"].get("reqd"), "дата запису обов'язкова")

        # підпорядкований реєстратору: реєстратор — поле запису регістру (сам зв'язок з документом — ZAR-016)
        self.assertTrue(reg.registrar_field, "регістр підпорядкований реєстратору: registrar_field не задано")
        self.assertIn(reg.registrar_field, fields, "registrar_field має бути полем DocType")

        roles = {f.fieldname: f.role for f in reg.fields}
        self.assertEqual(roles.get("employee"), "Dimension")
        dims = [f.fieldname for f in reg.fields if f.role == "Dimension"]
        self.assertEqual(dims[0], "employee", "ведучий вимір — employee")

    def test_dimensions_resources(self):
        """Вимір employee; ресурси is_working, department, position, employment_type з типами за docs."""
        reg = self._register()
        roles = {f.fieldname: f.role for f in reg.fields}
        for resource in ("is_working", "department", "position", "employment_type"):
            self.assertEqual(roles.get(resource), "Resource", f"{resource} must be a Resource")
        self.assertNotIn("period", roles, "дата — системне поле, не вимір і не ресурс")

        fields = self._fields()
        self.assertEqual(fields["employee"]["fieldtype"], "Link")
        self.assertEqual(fields["employee"].get("options"), "Employee")
        self.assertEqual(fields["is_working"]["fieldtype"], "Check")
        self.assertEqual(fields["department"]["fieldtype"], "Link")
        self.assertEqual(
            fields["department"].get("options"), "Business Unit", "docs: «Структурні одиниці» = DocType Business Unit"
        )
        self.assertEqual(fields["position"]["fieldtype"], "Link")
        self.assertEqual(fields["position"].get("options"), "Position")
        self.assertEqual(fields["employment_type"]["fieldtype"], "Select")
        options = [o.strip() for o in (fields["employment_type"].get("options") or "").splitlines() if o.strip()]
        self.assertEqual(options, enums.ids("employment_type"))
        self.assertTrue(fields["employee"].get("reqd"), "employee is the key: required")

        # work_schedule column is added by ZAR-018 as a Link; a Data stub must not exist here
        if "work_schedule" in fields:
            self.assertEqual(fields["work_schedule"]["fieldtype"], "Link")
            self.assertEqual(fields["work_schedule"].get("options"), "Work Schedule")

    def test_unique_per_employee_date(self):
        """Два записи співробітника на 2026-02-01 → помилка унікальності."""
        self._assert_registered()
        employee = self._employee()
        first = _make_history(employee=employee, period="2026-02-01")
        self.assertTrue(frappe.db.exists(DOCTYPE, first.name))
        # a different date of the same employee is fine
        _make_history(employee=employee, period="2026-03-01")
        # the failed insert aborts the transaction, so it goes last
        with self.assertRaises(Exception):
            _make_history(employee=employee, period="2026-02-01", is_working=0)

    def test_same_date_other_employee_ok(self):
        """Той самий день для іншого співробітника не конфліктує."""
        self._assert_registered()
        first = _make_history(employee=self._employee(), period="2026-02-01")
        second = _make_history(employee=self._employee(), period="2026-02-01")
        self.assertNotEqual(first.name, second.name)
        self.assertTrue(frappe.db.exists(DOCTYPE, first.name))
        self.assertTrue(frappe.db.exists(DOCTYPE, second.name))

    def test_slice_last_returns_latest_before_date(self):
        """Записи 2026-01-01 і 2026-03-01: зріз на 2026-02-15 — запис 01-01; на 2026-03-01 — запис 03-01."""
        from beeone_app.tests.factories.payroll import make_position

        self._assert_registered()
        employee = self._employee()
        january, march = make_position().name, make_position().name
        _make_history(employee=employee, period="2026-01-01", position=january)
        _make_history(employee=employee, period="2026-03-01", position=march)

        rows = self._slice(employee, "2026-02-15")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["position"], january)
        self.assertEqual(str(rows[0]["period"])[:10], "2026-01-01")

        rows = self._slice(employee, "2026-03-01")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["position"], march)
        self.assertEqual(str(rows[0]["period"])[:10], "2026-03-01")

        rows = self._slice(employee, "2026-12-31")
        self.assertEqual(rows[0]["position"], march)

    def test_slice_last_other_employee_isolated(self):
        """Зріз одного співробітника не містить записів іншого."""
        from beeone_app.tests.factories.payroll import make_position

        self._assert_registered()
        first, second = self._employee(), self._employee()
        pos_first, pos_second = make_position().name, make_position().name
        _make_history(employee=first, period="2026-01-01", position=pos_first)
        _make_history(employee=second, period="2026-01-15", position=pos_second, is_working=0)
        rows = self._slice(first, "2026-02-01")
        self.assertEqual([r["position"] for r in rows], [pos_first])
        self.assertTrue(rows[0]["is_working"])
        rows = self._slice(second, "2026-02-01")
        self.assertEqual([r["position"] for r in rows], [pos_second])
        self.assertFalse(rows[0]["is_working"])

    def test_slice_last_empty_before_first(self):
        """Зріз на дату до першого запису порожній."""
        self._assert_registered()
        employee = self._employee()
        _make_history(employee=employee, period="2026-01-01")
        self.assertEqual(self._slice(employee, "2025-12-31"), [])
        self.assertEqual(self._slice(self._employee(), "2026-12-31"), [])

    def test_index_exists(self):
        """Індекс за (employee, period) існує в базі."""
        self._assert_registered()
        self.assertTrue(frappe.db.table_exists(DOCTYPE), "table of Employee History is missing")
        rows = frappe.db.sql("select indexdef from pg_indexes where tablename = %s", ("tabEmployee History",))
        defs = [r[0].lower() for r in rows]
        wanted_quoted = '("employee", "period")'
        wanted_plain = "(employee, period)"
        self.assertTrue(
            any(wanted_quoted in d or wanted_plain in d for d in defs),
            f"index on (employee, period) is missing; found {defs}",
        )
        self.assertTrue(
            any("unique" in d and (wanted_quoted in d or wanted_plain in d) for d in defs),
            "records of one date are not allowed: the (employee, period) index must be unique",
        )

    def test_factory(self):
        """make_employee_history повертає збережений запис: дата, співробітник, is_working = 1."""
        self._assert_registered()
        employee = self._employee()
        doc = _make_history(employee=employee, period="2026-04-01")
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(doc.employee, employee)
        self.assertEqual(str(doc.period)[:10], "2026-04-01")
        self.assertEqual(doc.is_working, 1)

        # the defaults are valid and do not collide between calls
        first, second = _make_history(), _make_history()
        self.assertNotEqual(first.name, second.name)
        for item in (first, second):
            self.assertTrue(item.employee and item.period)
            self.assertEqual(item.is_working, 1)

        dismissed = _make_history(employee=employee, period="2026-05-01", is_working=0)
        self.assertEqual(dismissed.is_working, 0)

    def test_translations(self):
        """Переклади DocType і міток полів у payroll/translations/uk.csv."""
        path = self._app_root() / "payroll" / "translations" / "uk.csv"
        self.assertTrue(path.is_file(), "payroll/translations/uk.csv is missing")
        uk = {}
        with path.open(encoding="utf-8") as f:
            for row in csv.reader(f):
                if len(row) >= 2 and row[0].strip():
                    uk.setdefault(row[0].strip(), row[1].strip())
        self.assertTrue(uk.get(DOCTYPE), "'Employee History' must be translated")
        self.assertTrue(uk.get("Employee"), "existing translation 'Employee' must be kept")
        labels = {f["label"] for f in self._fields().values() if f.get("label")}
        for needed in ("Employee", "Period", "Is Working", "Department", "Position", "Employment Type"):
            self.assertIn(needed, labels, f"field label '{needed}' expected in employee_history.json")
        missing = sorted(label for label in labels if not uk.get(label))
        self.assertEqual(missing, [], f"field labels without translation in uk.csv: {missing}")
