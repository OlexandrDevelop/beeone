"""Source: docs/адміністрування/групи-доступу.md:43, 173–180.

An applicable access kind with no allowed values must not become unrestricted.
"""
import frappe
from unittest.mock import patch
from frappe.beeone.registers import rights
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.administration import make_access_profile, make_access_group
from beeone_app.counterparties.access import allowed_access_groups


class TestEmptyAccessGroup(HiveFirmTestCase):
    def test_empty_union_denies_nonempty_counterparty_groups(self):
        with self.as_user(["Менеджер з продажу"]):
            user = frappe.session.user
            profile = make_access_profile(access_kinds=[{"access_kind": "counterparty_group"}])
            group = make_access_group(
                profile=profile.name, users=[{"user": user}],
                all_counterparty_groups=0, counterparty_groups=[],
            )
            self.assertEqual(allowed_access_groups(user), [], "Empty allowed union must deny grouped counterparties")

            self.assertEqual(frappe.permissions.get_user_permissions(user)["Counterparty Access Group"], [])
            record = frappe.get_doc({"doctype": "Counterparty Access Group", "name": "forbidden"})
            self.assertFalse(frappe.permissions.has_user_permission(record, user))
            self.assertEqual(frappe.get_list("Counterparty Access Group", user=user), [])
            with patch.object(rights, "restricting_dimensions", return_value={"scope": "Counterparty Access Group"}), patch.object(rights, "_strict", return_value=False):
                self.assertEqual(rights.allowed_values("Stock", user), {"scope": []})
                self.assertEqual(rights.restrictions("Stock", user), {"scope": ([], True)})
                self.assertIn("1=0", rights.query_conditions("Stock", user))
                self.assertFalse(rights.has_row_access({"doctype": "Stock", "scope": "forbidden"}, user))
                self.assertTrue(rights.has_row_access({"doctype": "Stock", "scope": ""}, user))
                with self.assertRaises(frappe.PermissionError):
                    rights.check_write("Stock", [{"scope": "forbidden"}], user)
            group.all_counterparty_groups = 1
            group.save(ignore_permissions=True)
            self.assertIsNone(allowed_access_groups(user))
            group.all_counterparty_groups = 0
            group.deletion_mark = 1
            group.save(ignore_permissions=True)
            self.assertIsNone(allowed_access_groups(user))

    def test_last_slice_sql_accepts_empty_allowed_set(self):
        from frappe.beeone import db
        profile = make_access_profile()
        args = ("Access Profile", ["profile_name"], ["name", "profile_name"], "creation", frappe.utils.add_days(frappe.utils.nowdate(), 1))
        filters = {"name": profile.name}
        self.assertEqual(len(db.select_last(*args, filters=filters)), 1)
        self.assertEqual(db.select_last(*args, filters=filters, restrict={"profile_name": ([], False)}), [])
