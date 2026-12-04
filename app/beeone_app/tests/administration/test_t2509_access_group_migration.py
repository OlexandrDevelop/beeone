"""Upgrade evidence for group-generated permissions; source: групи-доступу.md."""
import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.administration.access_group_migration import execute


class TestAccessGroupMigration(HiveFirmTestCase):
    def _permission(self):
        user = frappe.get_doc({
            "doctype": "User", "email": f"migration-{frappe.generate_hash(length=10)}@example.test",
            "first_name": "Migration", "last_name": "Test", "send_welcome_email": 0,
        }).insert(ignore_permissions=True)
        permission = frappe.get_doc({
            "doctype": "User Permission", "user": user.name, "allow": "User",
            "for_value": "Administrator", "apply_to_all_doctypes": 1,
        }).insert(ignore_permissions=True)
        return user, permission

    def test_populated_postgres_repeated_upgrade_preserves_manual_permissions_and_references(self):
        self.assertEqual(frappe.db.db_type, "postgres")
        user, permission = self._permission()
        before = frappe.db.get_value("User Permission", permission.name, "*", as_dict=True)
        execute()
        execute()
        self.assertEqual(frappe.db.get_value("User Permission", permission.name, "*", as_dict=True), before)
        self.assertEqual(frappe.db.get_value("User Permission", permission.name, "user"), user.name)
        self.assertEqual(frappe.db.get_value("User Permission", permission.name, "for_value"), "Administrator")
        self.assertFalse(before.access_group_source)

    def test_conflicting_field_is_rejected_without_rewriting_metadata_or_data(self):
        user, permission = self._permission()
        field = "User Permission-access_group_source"
        frappe.db.set_value("Custom Field", field, "label", "Existing user-owned flag", update_modified=False)
        before = frappe.db.get_value("User Permission", permission.name, "*", as_dict=True)
        with self.assertRaisesRegex(frappe.ValidationError, "conflicts with an existing custom field"):
            execute()
        self.assertEqual(frappe.db.get_value("Custom Field", field, "label"), "Existing user-owned flag")
        self.assertEqual(frappe.db.get_value("User Permission", permission.name, "*", as_dict=True), before)
        self.assertTrue(frappe.db.exists("User", user.name))
