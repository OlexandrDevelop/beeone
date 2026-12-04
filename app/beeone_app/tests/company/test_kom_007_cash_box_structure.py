# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from contextlib import contextmanager
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Cash Box"
READ_ROLES = ["Касир", "Бухгалтер-обліковець", "Керівник", "Адміністратор"]
NO_READ_ROLES = ["Комірник", "Менеджер з продажу", "Закупівельник"]
WRITE_ROLES = ["Бухгалтер-обліковець", "Керівник", "Адміністратор"]
SUBSECTION = "Каси, банківські рахунки, валюти"


class TestKom007CashBoxStructure(HiveFirmTestCase):
    """Structure, permission, desk and factory contracts for KOM-007: Cash Box, per docs/компанія/каси.md."""

    # ------------------------------------------------------------------ helpers

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = self._app_root() / "company" / "doctype" / "cash_box" / "cash_box.json"
        self.assertTrue(path.is_file(), f"DocType 'Cash Box' JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _factory(self, name):
        try:
            module = importlib.import_module("beeone_app.tests.factories.company")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.company cannot be imported: {exc}")
        fn = getattr(module, name, None)
        self.assertIsNotNone(fn, f"Factory helper {name} is missing")
        return fn

    def _make_cash_box(self, **values):
        return self._factory("make_cash_box")(**values)

    def _installed(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType Cash Box is not installed")

    def _raw_values(self, **overrides):
        """Values for a direct insert; the organization and currency are created before any role switch."""
        self._installed()
        org = self._factory("make_organization")()
        currency = self._factory("make_currency")("UAH")
        values = {
            "doctype": DOCTYPE,
            "title": "Каса " + frappe.generate_hash(length=6),
            "organization": org.name,
            "currency": currency.name,
        }
        values.update(overrides)
        return values

    @contextmanager
    def _restricted_user(self, roles, organizations):
        """Session user with the roles and a User Permission on each of the organizations."""
        user = self._factory("make_user")(roles=list(roles))
        for organization in organizations:
            frappe.get_doc(
                {"doctype": "User Permission", "user": user.name, "allow": "Organization", "for_value": organization}
            ).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            yield user.name
        finally:
            frappe.set_user(previous)

    # ------------------------------------------------------------------ structure

    def test_doctype_fields(self):
        """Усі поля п. 1 є із заявленими типами, довжинами й обов'язковістю."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        fields = self._fields()

        expected = {
            "code": ("Data", 9),
            "title": ("Data", 100),
            "organization": ("Link", None),
            "currency": ("Link", None),
            "cashier": ("Link", None),
            "cash_limit": ("Currency", None),
            "comment": ("Text", None),
            "deletion_mark": ("Check", None),
        }
        for fieldname, (fieldtype, length) in expected.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields, f"Field '{fieldname}' is missing")
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
                if length is not None:
                    self.assertEqual(int(fields[fieldname].get("length") or 0), length)

        self.assertEqual(str(fields["cash_limit"].get("precision")), "2", "cash_limit must have 2 decimal places")
        self.assertTrue(bool(fields["code"].get("read_only")), "code must be read-only")
        for name in ("title", "organization", "currency"):
            with self.subTest(required=name):
                self.assertTrue(bool(fields[name].get("reqd")), f"{name} must be required")
        for name in ("cashier", "cash_limit", "comment", "deletion_mark"):
            with self.subTest(optional=name):
                self.assertFalse(bool(fields[name].get("reqd")), f"{name} must not be required")

    def test_title_search_fields_and_controller(self):
        """title_field і search_fields — title; контролер — HiveFirmCatalog."""
        data = self._doctype_json()
        self.assertEqual(data.get("title_field"), "title")
        search = [s.strip() for s in (data.get("search_fields") or "").split(",") if s.strip()]
        self.assertEqual(search, ["title"])

        try:
            mod = importlib.import_module("beeone_app.company.doctype.cash_box.cash_box")
        except ImportError as exc:
            self.fail(f"Cash Box controller module is missing: {exc}")
        from beeone_app.core.catalog import HiveFirmCatalog

        cls = getattr(mod, "CashBox", None)
        self.assertIsNotNone(cls, "Class CashBox is missing")
        self.assertTrue(issubclass(cls, HiveFirmCatalog))

    def test_links(self):
        fields = self._fields()
        self.assertEqual(fields["organization"].get("options"), "Organization")
        self.assertEqual(fields["currency"].get("options"), "Currency")
        self.assertEqual(fields["cashier"].get("options"), "Employee")

    def test_no_hierarchy_no_child_tables_no_owner(self):
        """Плоский довідник без груп, табличних частин і власника довідника."""
        data = self._doctype_json()
        self.assertFalse(data.get("is_tree"))
        self.assertFalse(data.get("nsm_parent_field"))
        fields = self._fields()
        for name in ("is_group", "parent_cash_box", "owner_type", "owner_doctype", "owner"):
            self.assertNotIn(name, fields)
        tables = [f for f in data["fields"] if f.get("fieldtype") in ("Table", "Table MultiSelect")]
        self.assertEqual(tables, [])

    def test_copy_clears_per_docs(self):
        """При копіюванні code і deletion_mark порожні, решта полів — з оригіналу (docs)."""
        fields = self._fields()
        for name in ("code", "deletion_mark"):
            with self.subTest(no_copy=name):
                self.assertTrue(bool(fields[name].get("no_copy")), f"{name} must be no_copy")
        for name in ("organization", "currency", "cashier", "cash_limit", "comment"):
            with self.subTest(copied=name):
                self.assertFalse(bool(fields[name].get("no_copy")), f"{name} must be copied from the original")

        self._installed()
        from beeone_app.tests.factories.payroll import make_employee

        org = self._factory("make_organization")()
        employee = make_employee(organization=org.name)
        src = self._make_cash_box(
            organization=org.name, cashier=employee.name, cash_limit=1500.5, comment="Коментар"
        )
        copy = frappe.copy_doc(src, ignore_no_copy=False)
        self.assertFalse(copy.code)
        self.assertFalse(int(copy.deletion_mark or 0))
        self.assertEqual(copy.organization, src.organization)
        self.assertEqual(copy.currency, src.currency)
        self.assertEqual(copy.cashier, employee.name)
        self.assertEqual(float(copy.cash_limit), 1500.5)
        self.assertEqual(copy.comment, "Коментар")

    # ------------------------------------------------------------------ defaults and autonumbering

    def test_code_autonumber(self):
        """Перші дві каси: 00000001, 00000002; name == code."""
        self._installed()
        # the first organization of an empty database gets «Основна каса» (KOM-080): it is made before the cleanup
        org = self._factory("make_organization")().name
        frappe.db.delete(DOCTYPE)
        first = self._make_cash_box(organization=org)
        second = self._make_cash_box(organization=org)
        self.assertEqual(first.code, "00000001")
        self.assertEqual(first.name, first.code)
        self.assertEqual(second.code, "00000002")
        self.assertEqual(second.name, second.code)
        self.assertTrue(frappe.db.exists(DOCTYPE, "00000001"))

    def test_cash_limit_default_zero(self):
        """Нова каса: cash_limit == 0."""
        fields = self._fields()
        self.assertEqual(float(fields["cash_limit"].get("default") or 0), 0)
        self._installed()
        self.assertEqual(float(frappe.new_doc(DOCTYPE).cash_limit or 0), 0)
        doc = self._make_cash_box()
        self.assertEqual(float(doc.cash_limit), 0)
        self.assertEqual(float(frappe.db.get_value(DOCTYPE, doc.name, "cash_limit")), 0)

    # ------------------------------------------------------------------ permissions

    def test_read_roles(self):
        """Читають Касир, Бухгалтер-обліковець, Керівник, Адміністратор."""
        self._installed()
        doc = self._make_cash_box()
        for role in READ_ROLES:
            with self.subTest(role=role), self.as_user([role]):
                frappe.get_doc(DOCTYPE, doc.name).check_permission("read")
                self.assertEqual(frappe.get_list(DOCTYPE, filters={"name": doc.name}, pluck="name"), [doc.name])

    def test_roles_without_money_work_cannot_read(self):
        """Ролі, що не працюють з грошима (Комірник, Менеджер з продажу, Закупівельник), касу не читають."""
        self._installed()
        doc = self._make_cash_box()
        for role in NO_READ_ROLES:
            with self.subTest(role=role), self.as_user([role]):
                self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
                self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=doc.name))
                with self.assertRaises((frappe.PermissionError, PermissionError)):
                    frappe.get_list(DOCTYPE, filters={"name": doc.name}, pluck="name")

    def test_cashier_role_cannot_write(self):
        """«Касир» створює касу → PermissionError; змінити наявну теж не може."""
        values = self._raw_values()
        existing = self._make_cash_box()
        with self.as_user(["Касир"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "write"))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_doc(values).insert()
            doc = frappe.get_doc(DOCTYPE, existing.name)
            doc.comment = "змінено касиром"
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                doc.save()
        self.assertFalse(frappe.db.get_value(DOCTYPE, existing.name, "comment"))

    def test_accountant_manager_admin_can_write(self):
        """«Бухгалтер-обліковець», «Керівник», «Адміністратор» створюють і змінюють касу."""
        for role in WRITE_ROLES:
            values = self._raw_values()
            with self.subTest(role=role), self.as_user([role]):
                doc = frappe.get_doc(values).insert()
                self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
                doc.comment = "змінено " + role
                doc.save()
                self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "змінено " + role)

    def test_deletion_mark_only_administrator(self):
        """deletion_mark: permlevel 1, запис лише «Адміністратор»."""
        self.assertEqual(int(self._fields()["deletion_mark"].get("permlevel") or 0), 1)
        level_one_writers = {
            p["role"] for p in self._doctype_json().get("permissions", [])
            if int(p.get("permlevel") or 0) == 1 and p.get("write")
        }
        self.assertEqual(level_one_writers, {"Адміністратор"})

        self._installed()
        for role in ("Керівник", "Бухгалтер-обліковець"):
            doc = self._make_cash_box()
            with self.subTest(role=role), self.as_user([role]):
                other = frappe.get_doc(DOCTYPE, doc.name)
                other.deletion_mark = 1
                other.comment = "змінено " + role
                try:
                    other.save()
                except (frappe.PermissionError, PermissionError):
                    pass
            self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark")), 0)

        doc = self._make_cash_box()
        with self.as_user(["Адміністратор"]):
            admin_doc = frappe.get_doc(DOCTYPE, doc.name)
            admin_doc.deletion_mark = 1
            admin_doc.save()
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark")), 1)

    def test_user_permission_by_organization(self):
        """Користувач з User Permission на організацію А бачить каси А, не бачить кас організації Б і не створює їх."""
        self._installed()
        org_a = self._factory("make_organization")()
        org_b = self._factory("make_organization")()
        box_a = self._make_cash_box(organization=org_a.name)
        box_b = self._make_cash_box(organization=org_b.name)
        values_b = self._raw_values(organization=org_b.name)

        with self._restricted_user(["Керівник"], [org_a.name]):
            visible = frappe.get_list(DOCTYPE, filters={"name": ["in", [box_a.name, box_b.name]]}, pluck="name")
            self.assertEqual(visible, [box_a.name])
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=box_a.name))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=box_b.name))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_doc(DOCTYPE, box_b.name).check_permission("read")
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_doc(values_b).insert()

        with self._restricted_user(["Касир"], [org_b.name]):
            visible = frappe.get_list(DOCTYPE, filters={"name": ["in", [box_a.name, box_b.name]]}, pluck="name")
            self.assertEqual(visible, [box_b.name])

    # ------------------------------------------------------------------ platform

    def test_change_log_enabled(self):
        """Cash Box у CHANGE_LOG (історія cash_limit), наявні записи збережено."""
        from beeone_app.company.platform import CHANGE_LOG

        self.assertIn(DOCTYPE, CHANGE_LOG)
        for existing in ("Organization", "BeeOne Settings", "Bank Account"):
            self.assertIn(existing, CHANGE_LOG)

    def test_desk_item(self):
        """Cash Box у підрозділі «Каси, банківські рахунки, валюти» розділу «Компанія»."""
        from beeone_app.company.platform import DESK

        found = False
        for item in DESK["company"]:
            if item == DOCTYPE:
                self.fail("Cash Box must be placed in the subsection, not directly in the section")
            if isinstance(item, dict) and (item.get("doctype") or item.get("target")) == DOCTYPE:
                found = (item.get("subsection") or item.get("group")) == SUBSECTION
        self.assertTrue(found, f"Cash Box must be in DESK['Компанія'] subsection '{SUBSECTION}'")

        from beeone_app.core.desk import get_desk_sections

        with self.as_user(["Касир"]):
            items = get_desk_sections(user=frappe.session.user).get("company", [])
        mine = [i for i in items if i.get("doctype") == DOCTYPE]
        self.assertTrue(mine, "Cash Box is not visible to a user with read permission")
        self.assertEqual(mine[0].get("subsection"), SUBSECTION)

        with self.as_user(["Комірник"]):
            items = get_desk_sections(user=frappe.session.user).get("company", [])
        self.assertFalse([i for i in items if i.get("doctype") == DOCTYPE], "Cash Box must be hidden without read permission")

    # ------------------------------------------------------------------ factory

    def test_make_cash_box(self):
        """Фабрика повертає записану касу в гривні для нової організації; перевизначення працюють."""
        self._installed()
        doc = self._make_cash_box()
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertTrue(doc.title.startswith("Каса "))
        self.assertTrue(frappe.db.exists("Organization", doc.organization))
        self.assertEqual(doc.currency, "UAH")
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "currency"), "UAH")

        second = self._make_cash_box()
        self.assertNotEqual(second.name, doc.name)
        self.assertNotEqual(second.organization, doc.organization)
        self.assertNotEqual(second.title, doc.title)

        org = self._factory("make_organization")()
        custom = self._make_cash_box(title="Моя каса", organization=org.name, cash_limit=100)
        self.assertEqual(custom.title, "Моя каса")
        self.assertEqual(custom.organization, org.name)
        self.assertEqual(float(custom.cash_limit), 100)

    def test_make_cash_box_requires_create_permission(self):
        """Фабрика не обходить права: «Касир» не створює касу."""
        self._installed()
        make = self._factory("make_cash_box")
        with self.as_user(["Касир"]):
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                make()

    # ------------------------------------------------------------------ translations

    def test_uk_labels(self):
        """_('Cash Box') = «Каса»; мітка cash_limit = «Ліміт залишку каси»; усі мітки перекладені у 2 колонки."""
        csv_path = self._app_root() / "company" / "translations" / "uk.csv"
        with csv_path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.reader(stream))
        mapping = {row[0]: row[1] for row in rows if len(row) >= 2}

        self.assertEqual(mapping.get(DOCTYPE), "Каса")
        fields = self._fields()
        self.assertEqual(mapping.get(fields["cash_limit"].get("label")), "Ліміт залишку каси")
        self.assertEqual(
            mapping.get(fields["cashier"].get("label")), "Матеріально відповідальна особа (касир)"
        )
        for row in rows:
            if row and row[0] in (DOCTYPE, fields["cash_limit"].get("label"), fields["cashier"].get("label")):
                with self.subTest(row=row[0]):
                    self.assertGreaterEqual(len(row), 2)
                    self.assertTrue(row[1].strip())

        for fieldname, field in fields.items():
            label = field.get("label")
            if label and field.get("fieldtype") not in ("Section Break", "Column Break", "Tab Break"):
                with self.subTest(label_of=fieldname):
                    self.assertTrue(mapping.get(label), f"No uk translation for label '{label}'")

        previous = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        try:
            self.assertEqual(frappe._(DOCTYPE, context="company"), "Каса")
            self.assertEqual(frappe._(fields["cash_limit"].get("label"), context="company"), "Ліміт залишку каси")
        finally:
            if previous:
                frappe.local.lang = previous
