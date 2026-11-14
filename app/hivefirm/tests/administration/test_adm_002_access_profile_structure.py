"""Contract tests for the Access Profile structure (ADM-002)."""

import unittest

import frappe

from hivefirm.tests.factories.administration import make_access_profile


class TestAccessProfileStructure(unittest.TestCase):
    def test_access_profile_fields(self):
        profile_meta = frappe.get_meta("Access Profile")

        self.assertEqual(profile_meta.module, "administration")
        self.assertEqual(profile_meta.title_field, "title")

        title = profile_meta.get_field("title")
        self.assertIsNotNone(title)
        self.assertEqual(title.fieldtype, "Data")
        self.assertEqual(title.length, 100)
        self.assertTrue(title.reqd)

        description = profile_meta.get_field("description")
        self.assertIsNotNone(description)
        self.assertEqual(description.fieldtype, "Text")

        deletion_mark = profile_meta.get_field("deletion_mark")
        self.assertIsNotNone(deletion_mark)
        self.assertEqual(deletion_mark.fieldtype, "Check")

        roles = profile_meta.get_field("roles")
        self.assertIsNotNone(roles)
        self.assertEqual(roles.fieldtype, "Table")
        self.assertEqual(roles.options, "Access Profile Role")

        role_meta = frappe.get_meta("Access Profile Role")
        role = role_meta.get_field("role")
        self.assertIsNotNone(role)
        self.assertEqual(role.fieldtype, "Link")
        self.assertEqual(role.options, "Role")
        self.assertTrue(role.reqd)

    def test_factory_make_profile(self):
        profile = make_access_profile(
            title="ADM-002 Factory Profile",
            roles=[{"role": "System Manager"}],
        )

        self.assertEqual(profile.doctype, "Access Profile")
        self.assertEqual(profile.title, "ADM-002 Factory Profile")
        self.assertEqual(len(profile.roles), 1)
        self.assertEqual(profile.roles[0].role, "System Manager")
        self.assertTrue(profile.name)
        self.assertTrue(frappe.db.exists("Access Profile", profile.name))


if __name__ == "__main__":
    unittest.main()
