# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""ADM-003 contract tests: Access Group structure, factory, permissions.

Source of truth: docs/адміністрування/групи-доступу.md (sections «Структура»,
«Поля», «Табличні частини», «Права»). Where the task spec says `title` Data(100),
the docs say `group_name` Data(150) with name = group_name; the docs win.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
import random
import string
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

APP = Path(__file__).resolve().parent.parent.parent
RESPONSIBLE_ROLE = "Відповідальний за групу доступу"


def _tag():
    return "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(6))


def _load(folder):
    path = APP / "administration" / "doctype" / folder / f"{folder}.json"
    if not path.is_file():
        raise NotImplementedError(f"DocType JSON is not implemented yet: {path}")
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _fields(data):
    return {f["fieldname"]: f for f in data.get("fields", []) if f.get("fieldname")}


def _make_user(roles):
    email = f"adm003_{_tag()}@example.com"
    user = frappe.get_doc(
        {"doctype": "User", "email": email, "first_name": "Adm003", "last_name": "Test", "send_welcome_email": 0,
         "roles": [{"role": r} for r in roles]}
    )
    user.insert(ignore_permissions=True)
    return user.name


class TestAdm003AccessGroupStructure(HiveFirmTestCase):
    def _factory(self):
        try:
            module = importlib.import_module("beeone_app.tests.factories.administration")
        except ImportError as exc:
            raise NotImplementedError("administration factories missing") from exc
        factory = getattr(module, "make_access_group", None)
        if factory is None:
            raise NotImplementedError("make_access_group is not defined")
        return factory

    def test_access_group_fields(self):
        data = _load("access_group")
        self.assertEqual(data.get("name"), "Access Group")
        self.assertEqual(str(data.get("module")).lower(), "administration")
        self.assertEqual(data.get("title_field"), "group_name")
        self.assertEqual(data.get("autoname"), "field:group_name")
        f = _fields(data)
        self.assertNotIn("title", f, "docs use group_name, not title")

        gn = f["group_name"]
        self.assertEqual(gn["fieldtype"], "Data")
        self.assertEqual(int(gn.get("length") or 0), 150)
        self.assertTrue(gn.get("reqd"))
        self.assertTrue(gn.get("unique"))

        self.assertEqual(f["profile"]["fieldtype"], "Link")
        self.assertEqual(f["profile"]["options"], "Access Profile")
        self.assertTrue(f["profile"].get("reqd"))

        self.assertEqual(f["responsible"]["fieldtype"], "Link")
        self.assertEqual(f["responsible"]["options"], "User")
        self.assertFalse(f["responsible"].get("reqd"))
        self.assertIn(f["comment"]["fieldtype"], ("Text", "Small Text", "Long Text"))
        self.assertFalse(f["comment"].get("reqd"))

        for name in ("all_organizations", "all_warehouses", "all_counterparty_groups",
                     "is_supplied", "deletion_mark"):
            self.assertEqual(f[name]["fieldtype"], "Check", name)
        self.assertTrue(f["is_supplied"].get("read_only"))

    def test_access_group_tables(self):
        f = _fields(_load("access_group"))
        expected = {
            "users": ("user", "User"),
            "organizations": ("organization", "Organization"),
            "warehouses": ("warehouse", "Business Unit"),
            "counterparty_groups": ("counterparty_access_group", "Counterparty Access Group"),
        }
        for table, (col, target) in expected.items():
            self.assertEqual(f[table]["fieldtype"], "Table", table)
            child = frappe.get_meta(f[table]["options"])
            self.assertTrue(child.istable, table)
            cf = child.get_field(col)
            self.assertIsNotNone(cf, f"{table}.{col}")
            self.assertEqual((cf.fieldtype, cf.options), ("Link", target))
            self.assertTrue(cf.reqd)
        self.assertEqual(f["users"]["options"], "Access Group User")
        user_json = _load("access_group_user")
        self.assertEqual(user_json.get("name"), "Access Group User")
        self.assertTrue(user_json.get("istable"))

    def test_factory_make_group(self):
        group = self._factory()()
        self.assertTrue(frappe.db.exists("Access Group", group.name))
        self.assertEqual(group.name, group.group_name)
        self.assertTrue(group.profile)
        self.assertFalse(group.deletion_mark)

    def test_factory_group_with_users(self):
        user = _make_user([])
        group = self._factory()(users=[{"user": user}])
        saved = frappe.get_doc("Access Group", group.name)
        self.assertEqual([r.user for r in saved.users], [user])

    def test_profile_is_required(self):
        doc = frappe.get_doc({"doctype": "Access Group", "group_name": f"NoProfile {_tag()}"})
        with self.assertRaises(frappe.MandatoryError):
            doc.insert(ignore_permissions=True)

    def test_group_name_unique(self):
        group = self._factory()()
        with self.assertRaises(frappe.DuplicateEntryError):
            frappe.get_doc({"doctype": "Access Group", "group_name": group.group_name,
                            "profile": group.profile}).insert(ignore_permissions=True)

    def test_system_manager_can_create_and_read(self):
        admin = _make_user(["System Manager"])
        profile = importlib.import_module("beeone_app.tests.factories.administration").make_access_profile().name
        frappe.set_user(admin)
        try:
            name = f"SM group {_tag()}"
            frappe.get_doc({"doctype": "Access Group", "group_name": name, "profile": profile}).insert()
            self.assertIn(name, frappe.get_list("Access Group", pluck="name"))
        finally:
            frappe.set_user("Administrator")

    def test_user_without_role_has_no_access(self):
        self._factory()()
        outsider = _make_user([])
        frappe.set_user(outsider)
        try:
            with self.assertRaises(frappe.PermissionError):
                frappe.get_list("Access Group")
            self.assertFalse(frappe.has_permission("Access Group", "create"))
        finally:
            frappe.set_user("Administrator")

    def test_responsible_reads_own_group_only_and_cannot_create(self):
        resp = _make_user([RESPONSIBLE_ROLE])
        own = self._factory()(responsible=resp)
        other = self._factory()()
        frappe.set_user(resp)
        try:
            names = frappe.get_list("Access Group", pluck="name")
            self.assertIn(own.name, names)
            self.assertNotIn(other.name, names)
            self.assertTrue(frappe.has_permission("Access Group", "read", doc=own.name))
            self.assertFalse(frappe.has_permission("Access Group", "read", doc=other.name))
            self.assertFalse(frappe.has_permission("Access Group", "create"))
            self.assertFalse(frappe.has_permission("Access Group", "delete", doc=own.name))
        finally:
            frappe.set_user("Administrator")

    def test_platform_and_translations(self):
        platform = importlib.import_module("beeone_app.administration.platform")
        self.assertIn("Access Group", desk_names(platform.DESK["administration"]))
        self.assertIn("Access Group", desk_names(platform.DESK["administration"]))
        rows = {}
        with (APP / "administration" / "translations" / "uk.csv").open(encoding="utf-8", newline="") as s:
            for row in csv.reader(s):
                if len(row) >= 2 and row[0].strip():
                    rows[row[0].strip()] = row[1].strip()
        for key in ("Access Group", "Group Name", "Profile", "Responsible", "Comment",
                    "All Organizations", "All Warehouses", "All Counterparty Groups",
                    "Users", "Organizations", "Warehouses", "Counterparty Groups"):
            self.assertTrue(rows.get(key), f"uk.csv lacks translation for {key!r}")
