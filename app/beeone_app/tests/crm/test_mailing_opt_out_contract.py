# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract and migration tests for DocType Mailing Opt Out (T-1014).
Source of truth: docs/crm/регістр-відмови-від-розсилок.md
"""

import unittest
from datetime import timedelta
from pathlib import Path
import sys

_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    import frappe
    from frappe.tests.utils import FrappeTestCase
    from frappe.utils import now_datetime
except (ImportError, ModuleNotFoundError):
    frappe = None
    now_datetime = None
    class FrappeTestCase(unittest.TestCase):
        pass

from beeone_app.tests.factories.crm import make_mailing_opt_out


class TestMailingOptOutContract(FrappeTestCase):
    """Runtime contract and migration tests for DocType Mailing Opt Out."""

    def setUp(self):
        super().setUp()
        if frappe:
            frappe.set_user("Administrator")

    def test_normalization_and_autoname(self):
        """Address is normalized and autoname creates channel-address."""
        if not frappe:
            self.skipTest("Frappe is not available in mock environment")

        doc = make_mailing_opt_out(
            channel="email",
            address="  CLIENT.Audit@Example.COM  ",
            opted_out_at="2026-11-14 10:00:00",
            source="manual",
        )
        self.assertEqual(doc.address, "client.audit@example.com")
        self.assertEqual(doc.name, "email-client.audit@example.com")

        # SMS normalization
        doc_sms = make_mailing_opt_out(
            channel="sms",
            address="+380 (67) 123-45-67",
            opted_out_at="2026-11-14 10:00:00",
            source="stop_reply",
        )
        self.assertEqual(doc_sms.address, "+380671234567")
        self.assertEqual(doc_sms.name, "sms-+380671234567")

    def test_reject_future_date(self):
        """opted_out_at cannot be in the future."""
        if not frappe or not now_datetime:
            self.skipTest("Frappe is not available in mock environment")

        future_dt = now_datetime() + timedelta(days=2)
        with self.assertRaises(frappe.ValidationError):
            make_mailing_opt_out(
                channel="email",
                address="future@example.com",
                opted_out_at=future_dt,
                source="manual",
            )

    def test_reject_duplicate_channel_and_address(self):
        """Unique constraint on (channel, address) is enforced."""
        if not frappe:
            self.skipTest("Frappe is not available in mock environment")

        addr = "unique_optout_test@example.com"
        doc1 = make_mailing_opt_out(
            channel="email",
            address=addr,
            opted_out_at="2026-11-14 10:00:00",
            source="manual",
        )
        self.assertIsNotNone(doc1.name)

        # Re-adding same address for same channel must fail
        with self.assertRaises(frappe.ValidationError):
            make_mailing_opt_out(
                channel="email",
                address=addr.upper(),
                opted_out_at="2026-11-14 11:00:00",
                source="unsubscribe_link",
            )

    def test_delete_permission_restriction(self):
        """Only users with Керівник or Administrator role can delete opt out records."""
        if not frappe:
            self.skipTest("Frappe is not available in mock environment")

        doc = make_mailing_opt_out(
            channel="email",
            address="delete_perm_check@example.com",
            opted_out_at="2026-11-14 10:00:00",
            source="manual",
        )

        frappe.set_user("Guest")
        try:
            with self.assertRaises(frappe.PermissionError):
                doc.delete()
        finally:
            frappe.set_user("Administrator")
            doc.delete()

    def test_migration_patch_execution(self):
        """Patch t1014_mailing_opt_out_contract is idempotent and handles legacy data."""
        if not frappe:
            self.skipTest("Frappe is not available in mock environment")

        import importlib
        patch_mod = importlib.import_module("beeone_app.patches.t1014_mailing_opt_out_contract")

        # Execute once
        patch_mod.execute()

        # Check table columns
        cols = frappe.db.get_table_columns("Mailing Opt Out")
        self.assertIn("channel", cols)
        self.assertIn("address", cols)
        self.assertIn("opted_out_at", cols)
        self.assertIn("source", cols)
        self.assertIn("mailing", cols)
        self.assertIn("comment", cols)

        # Execute second time (idempotent)
        patch_mod.execute()


if __name__ == "__main__":
    unittest.main()
