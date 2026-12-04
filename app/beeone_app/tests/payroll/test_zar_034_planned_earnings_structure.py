# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for ZAR-034: the independent periodic information register Planned Earnings.

Source of truth: docs/зарплата/планові-нарахування.md («Структура», «Хто пише», «Підсумки та продуктивність»).
Where the task text differs from the docs, the docs win:
- «Структурні одиниці» is the DocType ``Business Unit`` (docs identifier), not "Structural Unit";
- the accountant role is «Бухгалтер-обліковець» (the role used by the other HiveFirm DocTypes), the task says «Бухгалтер».

Deferred (later tasks / missing objects, no stubs): the message «На цю дату вже є запис» (ZAR-035), the
form behaviour and checks of the fields (ZAR-035, ZAR-036), slices (ZAR-036).
"""

import csv
from beeone_app.tests.base import desk_names
import json
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Planned Earnings"
SEE_RATES = "Бачити розцінки"
WRITERS = ("Кадровик", "Бухгалтер-обліковець")


def _make(**values):
    try:
        from beeone_app.tests.factories.payroll import make_planned_earnings as factory
    except (ImportError, AttributeError) as exc:
        raise NotImplementedError("Factory make_planned_earnings is not implemented") from exc
    return factory(**values)


def _ensure_roles(*roles):
    for role in roles:
        if not frappe.db.exists("Role", role):
            frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)


class TestZar034PlannedEarningsStructure(HiveFirmTestCase):
    # ----------------------------------------------------------------- helpers
    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _load_doctype(self) -> dict:
        path = self._app_root() / "payroll" / "doctype" / "planned_earnings" / "planned_earnings.json"
        if not path.is_file():
            self.fail(f"DocType 'Planned Earnings' JSON file is missing: {path}")
        with path.open(encoding="utf-8") as f:
            return json.load(f)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._load_doctype().get("fields", []) if f.get("fieldname")}

    def _installed(self):
        if not frappe.db.exists("DocType", DOCTYPE):
            self.fail("DocType 'Planned Earnings' is not registered in the database")

    def _register(self):
        self._installed()
        if not frappe.db.exists("Register", DOCTYPE):
            self.fail("Register 'Planned Earnings' is not registered in the platform Register table")
        return frappe.get_doc("Register", DOCTYPE)

    def _as(self, roles):
        from beeone_app.tests.factories.company import make_user

        _ensure_roles(*roles)
        return make_user(roles=list(roles)).name

    # ------------------------------------------------------------------- tests
    def test_register_kind(self):
        """Information: Periodic, день (поле period), незалежний (без реєстратора), ведучий вимір employee, без підсумків."""
        reg = self._register()
        self.assertEqual(reg.register_kind, "Information: Periodic")
        self.assertEqual(reg.date_field, "period")
        self.assertFalse(reg.registrar_field, "регістр незалежний: реєстратора немає")
        self.assertIn(reg.totals, (None, False, "", "None"), "підсумків немає")
        dims = [f.fieldname for f in reg.fields if f.role == "Dimension"]
        self.assertEqual(dims[0], "employee", "ведучий вимір — employee")

        data = self._load_doctype()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module", "")).strip().lower(), "payroll")
        for flag in ("issingle", "istable", "is_submittable"):
            self.assertEqual(data.get(flag, 0), 0, flag)
        period = self._fields()["period"]
        self.assertEqual(period["fieldtype"], "Date")
        self.assertTrue(period.get("reqd"), "дата запису обов'язкова")
        # the controller class name is the DocType without spaces
        from beeone_app.payroll.doctype.planned_earnings import planned_earnings

        self.assertTrue(issubclass(planned_earnings.PlannedEarnings, frappe.model.document.Document))

    def test_dimensions_resources_attributes(self):
        """Виміри employee, earning_kind; ресурси is_active, amount, percent; реквізити cost_department, business_line, income_expense_item."""
        reg = self._register()
        roles = {f.fieldname: f.role for f in reg.fields}
        self.assertEqual([f.fieldname for f in reg.fields if f.role == "Dimension"], ["employee", "earning_kind"])
        for name in ("is_active", "amount", "percent"):
            self.assertEqual(roles.get(name), "Resource", name)
        for name in ("cost_department", "business_line", "income_expense_item"):
            self.assertEqual(roles.get(name), "Attribute", name)
        self.assertNotIn("period", roles, "дата — системне поле, не вимір і не ресурс")

        fields = self._fields()
        links = {
            "employee": "Employee",
            "earning_kind": "Earning Deduction Kind",
            "cost_department": "Business Unit",
            "business_line": "Business Line",
            "income_expense_item": "Income Expense Item",
        }
        for name, target in links.items():
            self.assertEqual(fields[name]["fieldtype"], "Link", name)
            self.assertEqual(fields[name].get("options"), target, name)
        self.assertEqual(fields["is_active"]["fieldtype"], "Check")
        self.assertEqual(str(fields["is_active"].get("default")), "1")
        self.assertEqual(fields["amount"]["fieldtype"], "Currency")
        self.assertEqual(str(fields["amount"].get("precision")), "2")
        self.assertEqual(fields["percent"]["fieldtype"], "Float")
        self.assertEqual(str(fields["percent"].get("precision")), "4")
        self.assertTrue(fields["employee"].get("reqd"))
        self.assertTrue(fields["earning_kind"].get("reqd"))
        for name in ("cost_department", "business_line", "income_expense_item"):
            self.assertFalse(fields[name].get("reqd"), f"{name} is not required")
        for field in fields.values():
            self.assertNotIn(field["fieldtype"], ("Table", "Table MultiSelect"), "табличних частин немає")
            if field["fieldtype"] == "Data":
                self.assertLessEqual(int(field.get("length") or 140), 1000)

    def test_is_active_default_true(self):
        """Новий запис без is_active діє."""
        self._installed()
        doc = _make()
        frappe.db.set_value(DOCTYPE, doc.name, "is_active", 1)
        fresh = frappe.new_doc(DOCTYPE)
        self.assertEqual(fresh.is_active, 1)
        from beeone_app.tests.factories.payroll import make_employee, make_earning_deduction_kind

        values = {
            "doctype": DOCTYPE,
            "employee": make_employee().name,
            "earning_kind": make_earning_deduction_kind(calc_method="salary").name,
            "period": "2026-01-01",
            "amount": 100,
        }
        saved = frappe.get_doc(values).insert(ignore_permissions=True)
        self.assertEqual(saved.is_active, 1)

    def test_unique_employee_kind_period(self):
        """Другий запис з тими ж (employee, earning_kind, period) відхиляється; текст повідомлення — ZAR-035."""
        self._installed()
        first = _make()
        with self.assertRaises(Exception):
            _make(employee=first.employee, earning_kind=first.earning_kind, period=first.period, amount=30000)

    def test_same_period_other_kind_ok(self):
        """Той самий співробітник і день, інший вид — дозволено; інший співробітник з тим самим видом — теж."""
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        self._installed()
        first = _make()
        other_kind = make_earning_deduction_kind(calc_method="salary").name
        second = _make(employee=first.employee, earning_kind=other_kind, period=first.period)
        self.assertNotEqual(first.name, second.name)
        third = _make(earning_kind=first.earning_kind, period=first.period)
        self.assertNotEqual(first.name, third.name)
        later = _make(employee=first.employee, earning_kind=first.earning_kind, period="2030-01-01")
        self.assertTrue(frappe.db.exists(DOCTYPE, later.name))

    def test_index_defined(self):
        """Унікальний індекс (employee, earning_kind, period) існує в базі."""
        self._installed()
        rows = frappe.db.sql("select indexdef from pg_indexes where tablename = %s", ("tabPlanned Earnings",))
        defs = [r[0].lower() for r in rows]
        quoted = '("employee", "earning_kind", "period")'
        plain = "(employee, earning_kind, period)"
        self.assertTrue(
            any(quoted in d or plain in d for d in defs),
            f"index on (employee, earning_kind, period) is missing; found {defs}",
        )
        self.assertTrue(
            any("unique" in d and (quoted in d or plain in d) for d in defs),
            "the (employee, earning_kind, period) index must be unique",
        )

    def test_rights_by_role(self):
        """Кадровик і Бухгалтер-обліковець читають, створюють і змінюють; роль без права отримує відмову."""
        from beeone_app.tests.factories.payroll import make_employee, make_earning_deduction_kind

        self._installed()
        record = _make()
        # everything the restricted users need is made before the session switches
        cases = [
            # an active «Оклад» needs its amount (ZAR-036), a field of the right «Бачити розцінки» (permlevel 1)
            (self._as([role, "Бачити розцінки"]), make_employee().name, make_earning_deduction_kind(calc_method="salary").name)
            for role in WRITERS
        ]
        outsider = self._as(["Касир"])
        employee, kind = make_employee().name, make_earning_deduction_kind(calc_method="salary").name
        previous = frappe.session.user
        try:
            for user, emp, knd in cases:
                frappe.set_user(user)
                self.assertTrue(frappe.has_permission(DOCTYPE, "read"), user)
                self.assertEqual(frappe.get_doc(DOCTYPE, record.name).name, record.name)
                self.assertIn(record.name, frappe.get_list(DOCTYPE, pluck="name", filters={"name": record.name}))
                # «Вкажіть суму для виду „{в}“» otherwise
                created = frappe.get_doc(
                    {"doctype": DOCTYPE, "employee": emp, "earning_kind": knd, "period": "2040-01-01", "amount": 20000}
                ).insert()
                created.is_active = 0
                created.save()
                self.assertEqual(frappe.db.get_value(DOCTYPE, created.name, "is_active"), 0)
            # a role without the right
            frappe.set_user(outsider)
            with self.assertRaises(frappe.PermissionError):
                frappe.get_list(DOCTYPE, pluck="name")
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, record.name).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(
                    {"doctype": DOCTYPE, "employee": employee, "earning_kind": kind, "period": "2031-01-01"}
                ).insert()
        finally:
            frappe.set_user(previous)

    def test_amount_hidden_without_right(self):
        """amount — permlevel 1: без «Бачити розцінки» його не видно й не змінити, з правом — видно й змінюється."""
        self._installed()
        _ensure_roles(SEE_RATES)
        fields = self._fields()
        self.assertEqual(int(fields["amount"].get("permlevel") or 0), 1, "amount is permlevel 1")
        level_one = [p for p in self._load_doctype().get("permissions", []) if int(p.get("permlevel") or 0) == 1]
        self.assertIn(SEE_RATES, {p["role"] for p in level_one}, "permlevel 1 is given to «Бачити розцінки»")

        record = _make(amount=20000)
        without_right = self._as(["Кадровик"])
        with_right = self._as(["Кадровик", SEE_RATES])
        previous = frappe.session.user
        try:
            frappe.set_user(without_right)
            doc = frappe.get_doc(DOCTYPE, record.name)
            doc.apply_fieldlevel_read_permissions()
            self.assertFalse(doc.get("amount"), "amount is hidden without the right")
            doc = frappe.get_doc(DOCTYPE, record.name)
            doc.amount = 99999
            doc.is_active = 1
            doc.save()
            self.assertEqual(frappe.db.get_value(DOCTYPE, record.name, "amount"), 20000, "amount is not editable")

            frappe.set_user(with_right)
            doc = frappe.get_doc(DOCTYPE, record.name)
            doc.apply_fieldlevel_read_permissions()
            self.assertEqual(doc.get("amount"), 20000)
            doc = frappe.get_doc(DOCTYPE, record.name)
            doc.amount = 25000
            doc.save()
            self.assertEqual(frappe.db.get_value(DOCTYPE, record.name, "amount"), 25000)
        finally:
            frappe.set_user(previous)

    def test_factory(self):
        """make_planned_earnings: збережений запис, 1-ше число поточного місяця, amount 20000, діє; виклики не стикаються."""
        self._installed()
        doc = _make()
        self.assertEqual(doc.doctype, DOCTYPE)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(str(doc.period)[:10], str(frappe.utils.get_first_day(frappe.utils.today())))
        self.assertEqual(doc.amount, 20000)
        self.assertEqual(doc.is_active, 1)
        self.assertEqual(frappe.db.get_value("Earning Deduction Kind", doc.earning_kind, "calc_method"), "salary")
        other = _make()
        self.assertNotEqual(doc.name, other.name)
        explicit = _make(employee=doc.employee, period="2031-05-01", amount=5)
        self.assertEqual(explicit.employee, doc.employee)
        self.assertEqual(str(explicit.period)[:10], "2031-05-01")

    def test_in_desk(self):
        """DESK['Payroll'] містить Planned Earnings."""
        from beeone_app.payroll import platform

        self.assertIn(DOCTYPE, desk_names(platform.DESK["payroll"]))

    def test_translations(self):
        """Переклади DocType і міток полів у payroll/translations/uk.csv."""
        path = self._app_root() / "payroll" / "translations" / "uk.csv"
        uk = {}
        with path.open(encoding="utf-8") as f:
            for row in csv.reader(f):
                if len(row) >= 2 and row[0].strip():
                    uk.setdefault(row[0].strip(), row[1].strip())
        self.assertTrue(uk.get(DOCTYPE), "'Planned Earnings' must be translated")
        labels = {f["label"] for f in self._fields().values() if f.get("label")}
        for needed in ("Employee", "Earning Kind", "Period", "Is Active", "Amount", "Percent"):
            self.assertIn(needed, labels, f"field label '{needed}' expected in planned_earnings.json")
        missing = sorted(label for label in labels if not uk.get(label))
        self.assertEqual(missing, [], f"field labels without translation in uk.csv: {missing}")
