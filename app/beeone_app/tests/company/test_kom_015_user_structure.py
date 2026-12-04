"""KOM-015 contract: docs/компанія/користувачі.md, structure/fields/rights.

Employee, access groups and role synchronization belong to subsequent tasks.
Fixtures deliberately use core User insertion rather than the factory under test.
"""

from contextlib import contextmanager
from importlib.util import find_spec
from uuid import uuid4

import frappe
from frappe.tests.utils import FrappeTestCase


ROLES = (
    "Керівник", "Менеджер з продажу", "Закупівельник", "Комірник",
    "Касир", "Бухгалтер-обліковець", "Адміністратор",
)


class TestKOM015UserStructure(FrappeTestCase):
    def setUp(self):
        super().setUp()
        self.previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.savepoint = "kom015_" + uuid4().hex
        frappe.db.savepoint(self.savepoint)

    def tearDown(self):
        try:
            frappe.db.rollback(save_point=self.savepoint)
            frappe.clear_cache(doctype="User")
        finally:
            frappe.set_user(self.previous_user)
            super().tearDown()

    @contextmanager
    def as_user(self, name):
        previous = frappe.session.user
        frappe.set_user(name)
        try:
            yield
        finally:
            frappe.set_user(previous)

    def new_user(self, **values):
        data = dict(
            doctype="User", email=f"kom015-{uuid4().hex}@example.test",
            first_name="Іван", last_name="Тестовий", enabled=1,
            send_welcome_email=0, user_type="System User",
        )
        data.update(values)
        return frappe.get_doc(data)

    def fixture(self, role=None, **values):
        from beeone_app.tests.factories.administration import grant_roles

        with self.as_user("Administrator"):
            doc = self.new_user(**values)
            doc.insert(ignore_permissions=True)
            if role:
                # Roles come only from the profiles of the user's access groups (KOM-159).
                grant_roles(doc.name, [role])
                doc.reload()
        return doc

    def query(self, txt="", **filters):
        self.assertIsNotNone(find_spec("beeone_app.company.user_ext"), "Missing User extension")
        from beeone_app.company import user_ext

        self.assertTrue(callable(getattr(user_ext, "user_query", None)), "Missing User link query")
        return user_ext.user_query("User", txt, "full_name", 0, 100, filters)

    def test_documented_fields(self):
        meta = frappe.get_meta("User")
        for name, kind, length in (
            ("email", "Data", 140), ("last_name", "Data", 60),
            ("first_name", "Data", 60), ("middle_name", "Data", 60),
            ("full_name", "Data", 180), ("mobile_no", "Data", 20),
            ("comment", "Text", None), ("enabled", "Check", None),
            ("roles", "Table", None), ("language", "Data", 10),
        ):
            with self.subTest(field=name):
                field = meta.get_field(name)
                self.assertIsNotNone(field, f"User is missing {name}")
                self.assertEqual(field.fieldtype, kind)
                if length:
                    self.assertEqual(field.length, length)
        self.assertEqual(meta.get_field("roles").options, "Has Role")
        role = frappe.get_meta("Has Role").get_field("role")
        self.assertIsNotNone(role)
        self.assertEqual(role.fieldtype, "Link")
        self.assertEqual(role.options, "Role")
        self.assertTrue(role.reqd)
        self.assertTrue(meta.get_field("first_name").reqd)
        self.assertTrue(meta.get_field("last_name").reqd)
        self.assertFalse(meta.get_field("middle_name").reqd)
        self.assertTrue(meta.get_field("full_name").read_only)

    def test_native_middle_name_is_not_duplicated(self):
        self.assertTrue(frappe.db.exists("DocField", {"parent": "User", "fieldname": "middle_name"}))
        self.assertFalse(frappe.db.exists("Custom Field", {"dt": "User", "fieldname": "middle_name"}))

    def test_ensure_user_fields_idempotent(self):
        self.assertIsNotNone(find_spec("beeone_app.company.setup"), "Missing User field setup")
        self.assertIsNotNone(find_spec("beeone_app.company.setup.user_fields"), "Missing user_fields")
        from beeone_app.company.setup import user_fields

        self.assertTrue(callable(getattr(user_fields, "ensure_user_fields", None)))
        user_fields.ensure_user_fields()
        before = frappe.get_all("Custom Field", filters={"dt": "User"}, pluck="name")
        user_fields.ensure_user_fields()
        after = frappe.get_all("Custom Field", filters={"dt": "User"}, pluck="name")
        self.assertEqual(sorted(before), sorted(after))
        self.assertEqual(frappe.db.count("Custom Field", {"dt": "User", "fieldname": "comment"}), 1)

    def test_labels_translated(self):
        for name, label in (("middle_name", "По батькові"), ("email", "Електронна пошта (логін)")):
            field = frappe.get_meta("User").get_field(name)
            self.assertIsNotNone(field)
            self.assertEqual(frappe._(field.label, lang="uk"), label)

    def test_title_and_search_metadata(self):
        meta = frappe.get_meta("User")
        self.assertEqual(meta.title_field, "full_name")
        self.assertTrue({"full_name", "email", "username"}.issubset(
            {value.strip() for value in (meta.search_fields or "").split(",")}))

    def test_full_name_surname_first_and_persisted(self):
        user = self.fixture(middle_name="Петрович")
        self.assertEqual(user.full_name, "Тестовий Іван Петрович")
        self.assertEqual(frappe.db.get_value("User", user.name, "full_name"), user.full_name)

    def test_admin_creates_updates_and_disables(self):
        admin = self.fixture("Адміністратор")
        with self.as_user(admin.name):
            user = self.new_user()
            user.insert()
            user.last_name = "Змінений"
            user.save()
            user.enabled = 0
            user.save()
        self.assertEqual(frappe.db.get_value("User", user.name, "last_name"), "Змінений")
        self.assertEqual(frappe.db.get_value("User", user.name, "enabled"), 0)

    def test_non_admin_cannot_create_update_or_disable_others(self):
        target = self.fixture()
        for role in ROLES[:-1]:
            actor = self.fixture(role)
            with self.subTest(role=role), self.as_user(actor.name):
                candidate = self.new_user()
                with self.assertRaises(frappe.PermissionError):
                    candidate.insert()
                self.assertFalse(frappe.db.exists("User", candidate.email))
                for field, value in (("last_name", "Заборонений"), ("enabled", 0)):
                    doc = frappe.get_doc("User", target.name)
                    doc.set(field, value)
                    with self.assertRaises(frappe.PermissionError):
                        doc.save()
            self.assertEqual(frappe.db.get_value("User", target.name, "enabled"), 1)
            self.assertEqual(frappe.db.get_value("User", target.name, "last_name"), "Тестовий")

    def test_each_role_reads_selection_but_not_private_fields(self):
        from frappe.client import get

        target = self.fixture(mobile_no="+380501234567")
        for role in ROLES:
            actor = self.fixture(role)
            with self.subTest(role=role), self.as_user(actor.name):
                frappe.get_doc("User", target.name).check_permission("read")
                rows = frappe.get_list("User", filters={"name": target.name}, fields=["full_name"])
                self.assertEqual([row.full_name for row in rows], [target.full_name])
                payload = get("User", target.name)
                if role == "Адміністратор":
                    self.assertEqual(payload.get("email"), target.email)
                    self.assertEqual(payload.get("mobile_no"), target.mobile_no)
                else:
                    for field in ("email", "mobile_no", "roles"):
                        self.assertFalse(payload.get(field), f"{role} sees another user's {field}")

    def test_each_role_can_update_own_phone_and_language(self):
        for role in ROLES:
            actor = self.fixture(role)
            phone = f"+380{int(uuid4().hex[:10], 16) % 1000000000:09d}"
            with self.subTest(role=role), self.as_user(actor.name):
                doc = frappe.get_doc("User", actor.name)
                doc.mobile_no = phone
                doc.language = "uk"
                doc.save()
                doc.reload()
                self.assertEqual(doc.mobile_no, phone)
                self.assertEqual(doc.language, "uk")

    def test_non_admin_cannot_change_own_name(self):
        actor = self.fixture("Касир")
        with self.as_user(actor.name):
            doc = frappe.get_doc("User", actor.name)
            doc.first_name = "Заборонений"
            with self.assertRaises(frappe.PermissionError):
                doc.save()
        self.assertEqual(frappe.db.get_value("User", actor.name, "first_name"), "Іван")

    def test_query_excludes_system_users(self):
        self.assertTrue(self.fixture().name)
        for txt in ("", "Administrator", "Guest"):
            names = [row[0] for row in self.query(txt)]
            self.assertNotIn("Administrator", names)
            self.assertNotIn("Guest", names)

    def test_application_admin_cannot_edit_or_delete_system_users(self):
        admin = self.fixture("Адміністратор")
        with self.as_user(admin.name):
            for name in ("Administrator", "Guest"):
                with self.subTest(user=name):
                    doc = frappe.get_doc("User", name)
                    doc.first_name = "Заборонений"
                    with self.assertRaises(frappe.PermissionError):
                        doc.save()
                    with self.assertRaises(frappe.PermissionError):
                        frappe.delete_doc("User", name)
                    self.assertTrue(frappe.db.exists("User", name))

    def test_query_searches_documented_fields(self):
        token = uuid4().hex
        user = self.fixture(first_name=f"Імя{token}", username=f"login{token}")
        for txt in (user.first_name, user.email, user.username):
            with self.subTest(search=txt):
                self.assertIn(user.name, [row[0] for row in self.query(txt)])
        self.assertNotIn(user.name, [row[0] for row in self.query(uuid4().hex)])

    def test_factory_creates_unique_active_users(self):
        from beeone_app.tests.factories import company

        self.assertTrue(callable(getattr(company, "make_user", None)), "Missing make_user factory")
        first = company.make_user()
        second = company.make_user()
        self.assertNotEqual(first.name, second.name)
        for doc in (first, second):
            self.assertTrue(frappe.db.exists("User", doc.name))
            self.assertEqual(doc.enabled, 1)
            self.assertEqual(doc.first_name, "Іван")
            self.assertEqual(doc.last_name, "Тестовий")
            self.assertFalse(doc.roles)

    def test_migration_preserves_populated_users_and_references(self):
        from beeone_app.company.patches.add_user_fields import execute

        self.assertEqual(frappe.db.db_type, "postgres")
        user = self.fixture("Касир", comment="Existing comment", middle_name="Петрович")
        reference = frappe.get_doc(dict(doctype="ToDo", description="KOM015 migration reference",
                                        allocated_to=user.name)).insert(ignore_permissions=True)
        before = frappe.db.get_value("User", user.name,
                                     ["email", "first_name", "middle_name", "comment"], as_dict=True)
        for _ in range(2):
            execute()
            self.assertEqual(frappe.db.get_value("User", user.name, list(before), as_dict=True), before)
            self.assertEqual(frappe.db.get_value("ToDo", reference.name, "allocated_to"), user.name)
            self.assertTrue(frappe.db.exists("Has Role", {"parent": user.name, "role": "Касир"}))
        field = frappe.db.get_value("Custom Field", {"dt": "User", "fieldname": "comment"})
        self.assertTrue(field)
        frappe.db.set_value("Custom Field", field, "fieldtype", "Data")
        frappe.clear_cache(doctype="User")
        with self.assertRaisesRegex(RuntimeError, "reconcile existing data"):
            execute()
        self.assertEqual(frappe.db.get_value("User", user.name, "comment"), "Existing comment")
        self.assertEqual(frappe.db.get_value("ToDo", reference.name, "allocated_to"), user.name)

    def test_real_link_selection_for_each_role(self):
        from frappe.desk.search import search_link

        target = self.fixture(username="login" + uuid4().hex)
        disabled = self.fixture(enabled=0)
        # a user created disabled gets its automatic User Default (KOM-164, F-344)
        self.assertEqual(frappe.db.get_value("User", disabled.name, "enabled"), 0)
        self.assertTrue(frappe.db.exists("User Default", disabled.name))
        from beeone_app.company.doctype.user_default.user_default_form import user_choice

        self.assertEqual(user_choice(frappe.new_doc("User Default")).get("enabled"), 1)
        for role in ROLES:
            actor = self.fixture(role)
            with self.subTest(role=role), self.as_user(actor.name):
                for txt in (target.full_name, target.email, target.username):
                    rows = search_link("User", txt)
                    self.assertIn(target.name, [row["value"] for row in rows])
                for txt, excluded in (("Administrator", "Administrator"), ("Guest", "Guest"),
                                      (disabled.email, disabled.name)):
                    self.assertNotIn(excluded, [row["value"] for row in search_link("User", txt)])
                self.assertIn(target.name, [row[0] for row in self.query(target.username)])
                for row in self.query(target.username):
                    self.assertEqual(len(row), 2)
                    self.assertEqual(row[1], target.full_name)

    def test_language_and_required_role_persistence(self):
        user = self.fixture("Касир", language="uk")
        user.reload()
        self.assertEqual(user.language, "uk")
        user.language = "xx-invalid"
        with self.assertRaises(frappe.ValidationError):
            user.save()
        self.assertEqual(frappe.db.get_value("User", user.name, "language"), "uk")
        row = frappe.get_doc(dict(doctype="Has Role", parent=user.name, parenttype="User", parentfield="roles"))
        with self.assertRaises(frappe.MandatoryError):
            row.insert(ignore_permissions=True)

    def test_migration_preserves_legacy_missing_names_and_language(self):
        from beeone_app.company.patches.add_user_fields import execute

        self.assertEqual(frappe.db.db_type, "postgres")
        user = self.fixture("Касир", language="uk")
        reference = frappe.get_doc(dict(doctype="ToDo", description="Legacy user reference",
                                        allocated_to=user.name)).insert(ignore_permissions=True)
        # Reproduce a pre-KOM-015 row without inventing personal information.
        frappe.db.set_value("User", user.name, {"last_name": "", "first_name": ""})
        before = frappe.db.get_value("User", user.name, ["first_name", "last_name", "language"], as_dict=True)
        for _ in range(2):
            execute()
            self.assertEqual(frappe.db.get_value("User", user.name, list(before), as_dict=True), before)
            self.assertEqual(frappe.db.get_value("ToDo", reference.name, "allocated_to"), user.name)
        user.reload()
        user.comment = "Needs administrator name reconciliation"
        with self.assertRaises(frappe.MandatoryError):
            user.save()
        user.reload()
        user.first_name, user.last_name = "Іван", "Відновлений"
        user.save()
        self.assertEqual(frappe.db.get_value("User", user.name, "language"), "uk")
        self.assertEqual(frappe.db.get_value("ToDo", reference.name, "allocated_to"), user.name)
