# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-016 contract: docs/компанія/налаштування-користувачів.md — DocType User Default.

Structure, uniqueness, row restriction by `user`, rights, desk entry, factory and translations.
Fills, cascades and checks of the references belong to KOM-161…KOM-163.
"""

import csv
import importlib
import json
from contextlib import contextmanager
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "User Default"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
ALL_ROLES = ["Керівник", "Менеджер з продажу", "Закупівельник", "Комірник", "Касир", "Бухгалтер-обліковець"]
ADMIN = "Адміністратор"


class TestKom016UserDefault(HiveFirmTestCase):
    # ------------------------------------------------------------------ helpers

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = self._app_root() / "company" / "doctype" / "user_default" / "user_default.json"
        self.assertTrue(path.is_file(), f"DocType 'User Default' JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _factory(self, name, module="company"):
        try:
            mod = importlib.import_module(f"beeone_app.tests.factories.{module}")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.{module} cannot be imported: {exc}")
        fn = getattr(mod, name, None)
        self.assertIsNotNone(fn, f"Factory helper {name} is missing")
        return fn

    def _installed(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType User Default is not installed")

    def _make(self, **values):
        return self._factory("make_user_default")(**values)

    def _make_user(self, roles):
        return self._factory("make_user")(roles=list(roles))

    def _user_without_record(self, roles):
        """A user whose automatic settings record (KOM-164) is removed, as a user created before it."""
        user = self._make_user(roles)
        frappe.delete_doc(DOCTYPE, user.name, ignore_permissions=True, force=True)
        return user

    @contextmanager
    def _session(self, user_name):
        previous = frappe.session.user
        frappe.set_user(user_name)
        try:
            yield
        finally:
            frappe.set_user(previous)

    def _names(self, names):
        return frappe.get_list(DOCTYPE, filters={"name": ["in", list(names)]}, pluck="name")

    # ------------------------------------------------------------------ structure

    def test_doctype_fields(self):
        """Усі поля з типами; user обов'язкове й унікальне; ask_price_refill за замовчуванням 1."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        fields = self._fields()
        expected = {
            "user": "Link",
            "organization": "Link",
            "warehouse": "Link",
            "department": "Link",
            "cash_box": "Link",
            "bank_account": "Link",
            "sale_price_type": "Link",
            "purchase_price_type": "Link",
            "currency": "Link",
            "ask_price_refill": "Check",
        }
        for fieldname, fieldtype in expected.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields, f"Field '{fieldname}' is missing")
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
        self.assertTrue(bool(fields["user"].get("reqd")), "user must be required")
        self.assertTrue(bool(fields["user"].get("unique")), "user must be unique")
        for name in expected:
            if name != "user":
                with self.subTest(optional=name):
                    self.assertFalse(bool(fields[name].get("reqd")), f"{name} must not be required")
        self.assertEqual(str(fields["ask_price_refill"].get("default")), "1")

        self._installed()
        self.assertEqual(int(frappe.new_doc(DOCTYPE).ask_price_refill), 1)

    def test_link_targets(self):
        fields = self._fields()
        expected = {
            "user": "User",
            "organization": "Organization",
            "warehouse": "Business Unit",
            "department": "Business Unit",
            "cash_box": "Cash Box",
            "bank_account": "Bank Account",
            "sale_price_type": "Price Type",
            "purchase_price_type": "Price Type",
            "currency": "Currency",
        }
        for fieldname, target in expected.items():
            with self.subTest(fieldname=fieldname):
                self.assertEqual(fields[fieldname].get("options"), target)

    def test_unregistered_register_shape(self):
        """Неперіодичний регістр: не підлягає проведенню, без дерева й табличних частин; контролер UserDefault."""
        data = self._doctype_json()
        self.assertFalse(data.get("is_submittable"))
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        self.assertFalse(data.get("is_tree"))
        tables = [f for f in data["fields"] if f.get("fieldtype") in ("Table", "Table MultiSelect")]
        self.assertEqual(tables, [])
        try:
            mod = importlib.import_module("beeone_app.company.doctype.user_default.user_default")
        except ImportError as exc:
            self.fail(f"User Default controller module is missing: {exc}")
        self.assertIsNotNone(getattr(mod, "UserDefault", None), "Class UserDefault is missing")

    def test_tabs(self):
        """Вкладки «Основне» і «Поведінка форм»; ask_price_refill — на другій вкладці."""
        data = self._doctype_json()
        order = data.get("field_order") or [f["fieldname"] for f in data["fields"]]
        fields = {f["fieldname"]: f for f in data["fields"]}
        tabs = [n for n in order if fields.get(n, {}).get("fieldtype") == "Tab Break"]
        self.assertEqual(len(tabs), 2, "Two tabs are expected")
        self.assertLess(order.index(tabs[0]), order.index("user"))
        self.assertGreater(order.index("ask_price_refill"), order.index(tabs[1]))
        for name in ("user", "organization", "warehouse", "department", "cash_box", "bank_account",
                     "sale_price_type", "purchase_price_type", "currency"):
            with self.subTest(main_tab=name):
                self.assertLess(order.index(name), order.index(tabs[1]))

    # ------------------------------------------------------------------ name and uniqueness

    def test_name_equals_user(self):
        self._installed()
        self.assertEqual(self._doctype_json().get("autoname"), "field:user")
        doc = self._make()
        self.assertEqual(doc.name, doc.user)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.user))

    def test_user_unique(self):
        """Другий запис для того ж користувача не записується."""
        self._installed()
        doc = self._make()
        before = frappe.db.count(DOCTYPE, {"user": doc.user})
        with self.assertRaises((frappe.DuplicateEntryError, frappe.ValidationError)):
            frappe.get_doc({"doctype": DOCTYPE, "user": doc.user}).insert()
        self.assertEqual(frappe.db.count(DOCTYPE, {"user": doc.user}), before)

    def test_user_required(self):
        self._installed()
        with self.assertRaises(frappe.ValidationError):
            frappe.get_doc({"doctype": DOCTYPE}).insert()

    def test_user_read_only_after_create(self):
        """user лише для читання після створення; зміну user в існуючому записі відхиляє сервер."""
        field = self._fields()["user"]
        self.assertTrue(
            bool(field.get("set_only_once")) or bool(field.get("read_only_depends_on")) or bool(field.get("read_only")),
            "user must be read-only after creation",
        )
        self._installed()
        doc = self._make()
        other = self._user_without_record([])
        doc = frappe.get_doc(DOCTYPE, doc.name)
        doc.user = other.name
        with self.assertRaises(frappe.ValidationError):
            doc.save()
        self.assertFalse(frappe.db.exists(DOCTYPE, {"user": other.name}))
        self.assertTrue(frappe.db.exists(DOCTYPE, {"name": doc.name, "user": doc.name}))

    # ------------------------------------------------------------------ rights and row restriction

    def test_user_sees_only_own_record(self):
        """Користувач A у get_list бачить лише свій запис; B — свій."""
        self._installed()
        user_a = self._make_user(["Касир"])
        user_b = self._make_user(["Менеджер з продажу"])
        rec_a = self._make(user=user_a.name)
        rec_b = self._make(user=user_b.name)
        with self._session(user_a.name):
            self.assertEqual(frappe.get_list(DOCTYPE, pluck="name"), [rec_a.name])
            self.assertEqual(self._names([rec_a.name, rec_b.name]), [rec_a.name])
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=rec_a.name))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=rec_b.name))
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.get_doc(DOCTYPE, rec_b.name).check_permission("read")
        with self._session(user_b.name):
            self.assertEqual(frappe.get_list(DOCTYPE, pluck="name"), [rec_b.name])
            self.assertEqual(self._names([rec_a.name, rec_b.name]), [rec_b.name])

    def test_every_role_reads_and_edits_own_record(self):
        """Читання й запис власного запису — кожен користувач, незалежно від ролі."""
        self._installed()
        organization = self._factory("make_organization")()
        for roles in [[r] for r in ALL_ROLES] + [[ADMIN], []]:
            user = self._make_user(roles)
            rec = self._make(user=user.name)
            with self.subTest(roles=roles), self._session(user.name):
                listed = frappe.get_list(DOCTYPE, pluck="name")
                if ADMIN in roles:
                    self.assertIn(rec.name, listed)
                else:
                    self.assertEqual(listed, [rec.name])
                doc = frappe.get_doc(DOCTYPE, rec.name)
                doc.check_permission("read")
                doc.organization = organization.name
                doc.ask_price_refill = 0
                doc.save()
            self.assertEqual(frappe.db.get_value(DOCTYPE, rec.name, "organization"), organization.name)
            self.assertEqual(int(frappe.db.get_value(DOCTYPE, rec.name, "ask_price_refill")), 0)

    def test_user_creates_own_record(self):
        """Користувач без запису створює власний."""
        self._installed()
        user = self._user_without_record(["Касир"])
        with self._session(user.name):
            self.assertTrue(frappe.has_permission(DOCTYPE, "create"))
            doc = frappe.get_doc({"doctype": DOCTYPE, "user": user.name}).insert()
        self.assertEqual(doc.name, user.name)
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, user.name, "ask_price_refill")), 1)

    def test_admin_sees_all(self):
        self._installed()
        rec_a = self._make()
        rec_b = self._make()
        admin = self._make_user([ADMIN])
        with self._session(admin.name):
            self.assertCountEqual(self._names([rec_a.name, rec_b.name]), [rec_a.name, rec_b.name])
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=rec_a.name))
            self.assertTrue(frappe.has_permission(DOCTYPE, "write", doc=rec_b.name))

    def test_admin_edits_foreign_record_and_creates_for_other(self):
        self._installed()
        organization = self._factory("make_organization")()
        rec = self._make()
        target = self._user_without_record([])
        admin = self._make_user([ADMIN])
        with self._session(admin.name):
            doc = frappe.get_doc(DOCTYPE, rec.name)
            doc.organization = organization.name
            doc.save()
            created = frappe.get_doc({"doctype": DOCTYPE, "user": target.name}).insert()
        self.assertEqual(frappe.db.get_value(DOCTYPE, rec.name, "organization"), organization.name)
        self.assertEqual(created.name, target.name)

    def test_user_edits_own_record(self):
        self._installed()
        organization = self._factory("make_organization")()
        user = self._make_user(["Менеджер з продажу"])
        rec = self._make(user=user.name)
        with self._session(user.name):
            doc = frappe.get_doc(DOCTYPE, rec.name)
            doc.organization = organization.name
            doc.save()
        self.assertEqual(frappe.db.get_value(DOCTYPE, rec.name, "organization"), organization.name)

    def test_user_cannot_edit_foreign_record(self):
        """Чужий запис: збереження → PermissionError, дані не змінено; створення запису іншому користувачу теж."""
        self._installed()
        organization = self._factory("make_organization")()
        victim = self._make_user([])
        rec = self._make(user=victim.name)
        stranger = self._make_user(["Керівник"])
        without_record = self._user_without_record([])
        with self._session(stranger.name):
            self.assertFalse(frappe.has_permission(DOCTYPE, "write", doc=rec.name))
            doc = frappe.get_doc(DOCTYPE, rec.name)
            doc.organization = organization.name
            with self.assertRaises(PERMISSION_ERRORS):
                doc.save()
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.get_doc({"doctype": DOCTYPE, "user": without_record.name}).insert()
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.delete_doc(DOCTYPE, rec.name)
        self.assertFalse(frappe.db.get_value(DOCTYPE, rec.name, "organization"))
        self.assertTrue(frappe.db.exists(DOCTYPE, rec.name))
        self.assertFalse(frappe.db.exists(DOCTYPE, without_record.name))

    def test_permission_rows(self):
        """Права в метаданих: адміністратор — без обмеження, решта — через has_permission/permission_query_conditions."""
        perms = self._doctype_json().get("permissions", [])
        admin_rows = [p for p in perms if p.get("role") == ADMIN and int(p.get("permlevel") or 0) == 0]
        self.assertTrue(admin_rows and admin_rows[0].get("read") and admin_rows[0].get("write"))
        self.assertTrue(
            [p for p in perms if p.get("role") != ADMIN and p.get("read") and p.get("write")],
            "Every user must be able to read and write own record",
        )
        mod = importlib.import_module("beeone_app.company.doctype.user_default.user_default")
        self.assertTrue(callable(getattr(mod, "has_permission", None)), "has_permission is missing")
        self.assertTrue(
            callable(getattr(mod, "permission_query_conditions", None)), "permission_query_conditions is missing"
        )

    # ------------------------------------------------------------------ platform

    def test_desk_entry(self):
        from beeone_app.company.platform import DESK

        entries = [(i if isinstance(i, str) else (i.get("doctype") or i.get("target"))) for i in DESK["company"]]
        self.assertIn(DOCTYPE, entries)
        for existing in ("Additional Attribute Kind", "Additional Attribute", "Numbering Setting"):
            self.assertIn(existing, entries)

        from beeone_app.core.desk import get_desk_sections

        self._installed()
        user = self._make_user(["Касир"])
        with self._session(user.name):
            items = get_desk_sections(user=frappe.session.user).get("company", [])
        self.assertTrue([i for i in items if i.get("doctype") == DOCTYPE], "User Default is not visible to a user")

    # ------------------------------------------------------------------ factory

    def test_factory(self):
        """make_user_default: новий користувач, решта полів порожні, ask_price_refill=1; перевизначення працюють."""
        self._installed()
        doc = self._make()
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertTrue(frappe.db.exists("User", doc.user))
        self.assertEqual(doc.name, doc.user)
        self.assertEqual(int(doc.ask_price_refill), 1)
        for name in ("organization", "warehouse", "department", "cash_box", "bank_account",
                     "sale_price_type", "purchase_price_type", "currency"):
            with self.subTest(empty=name):
                self.assertFalse(frappe.db.get_value(DOCTYPE, doc.name, name))
        second = self._make()
        self.assertNotEqual(second.user, doc.user)

        user = self._make_user([])
        price_type = self._factory("make_price_type", "pricing")()
        custom = self._make(user=user.name, sale_price_type=price_type.name, ask_price_refill=0)
        self.assertEqual(custom.user, user.name)
        self.assertEqual(custom.sale_price_type, price_type.name)
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, custom.name, "ask_price_refill")), 0)

    # ------------------------------------------------------------------ translations

    def test_uk_labels(self):
        csv_path = self._app_root() / "company" / "translations" / "uk.csv"
        with csv_path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.reader(stream))
        mapping = {row[0]: row[1] for row in rows if len(row) >= 2}
        self.assertEqual(mapping.get(DOCTYPE), "Налаштування користувачів")
        app_mapping = {}
        for module_csv in self._app_root().glob("*/translations/uk.csv"):
            with module_csv.open(encoding="utf-8", newline="") as stream:
                app_mapping.update({row[0]: row[1] for row in csv.reader(stream) if len(row) == 2 and row[1]})

        data = self._doctype_json()
        fields = self._fields()
        for fieldname, field in fields.items():
            label = field.get("label")
            if label and field.get("fieldtype") not in ("Section Break", "Column Break"):
                with self.subTest(label_of=fieldname):
                    # Frappe merges the uk.csv of every module: a shared label may live in another module ("Cashier Workplace" in retail)
                    self.assertTrue(mapping.get(label) or app_mapping.get(label), f"No uk translation for label '{label}'")
        self.assertEqual(mapping.get(fields["ask_price_refill"]["label"]), "Питати про перезаповнення цін")
        order = data.get("field_order") or list(fields)
        tabs = [fields[n] for n in order if fields.get(n, {}).get("fieldtype") == "Tab Break"]
        self.assertEqual([mapping.get(t.get("label")) for t in tabs], ["Основне", "Поведінка форм"])

        for row in rows:
            if row and row[0] == DOCTYPE:
                # a plain row: Frappe never looks up a module tag in the third column
                self.assertEqual(row[2:], [])

        previous = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        try:
            self.assertEqual(frappe._(DOCTYPE, context="company"), "Налаштування користувачів")
        finally:
            if previous:
                frappe.local.lang = previous
