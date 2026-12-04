# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract and migration tests for DocType Change Log View (T-1019).
Source of truth: docs/адміністрування/журнал-змін.md
"""

import unittest
from pathlib import Path
import sys

_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    import frappe
    from frappe.tests.utils import FrappeTestCase
except (ImportError, ModuleNotFoundError):
    frappe = None
    class FrappeTestCase(unittest.TestCase):
        pass

from beeone_app.administration.doctype.change_log_view.change_log_view import (
    ChangeLogView,
    compare_versions,
    get_log,
)


class TestChangeLogViewContract(FrappeTestCase):
    """Runtime contract and migration tests for DocType Change Log View."""

    def test_validation_period_order(self):
        """period_from must not be after period_to."""
        doc = ChangeLogView({
            "doctype": "Change Log View",
            "period_from": "2026-11-14 18:00:00",
            "period_to": "2026-11-14 10:00:00",
            "limit": 100,
        })
        with self.assertRaises(Exception):
            doc.validate()

        # Valid period order
        doc_valid = ChangeLogView({
            "doctype": "Change Log View",
            "period_from": "2026-11-14 10:00:00",
            "period_to": "2026-11-14 18:00:00",
            "limit": 100,
        })
        doc_valid.validate()

    def test_validation_limit_clamping(self):
        """Limit is clamped between 1 and 500 without error."""
        # Value < 1 becomes 1
        doc_low = ChangeLogView({
            "doctype": "Change Log View",
            "limit": -5,
        })
        doc_low.validate()
        self.assertEqual(doc_low.limit, 1)

        # Value > 500 becomes 500
        doc_high = ChangeLogView({
            "doctype": "Change Log View",
            "limit": 1500,
        })
        doc_high.validate()
        self.assertEqual(doc_high.limit, 500)

        # Empty/None becomes default 100
        doc_none = ChangeLogView({
            "doctype": "Change Log View",
            "limit": None,
        })
        doc_none.validate()
        self.assertEqual(doc_none.limit, 100)

    def test_validation_ref_name_requires_ref_doctype(self):
        """Specifying ref_name requires ref_doctype."""
        doc = ChangeLogView({
            "doctype": "Change Log View",
            "ref_name": "DOC-001",
            "ref_doctype": None,
            "limit": 100,
        })
        with self.assertRaises(Exception):
            doc.validate()

        # Valid when ref_doctype is present
        doc_valid = ChangeLogView({
            "doctype": "Change Log View",
            "ref_name": "DOC-001",
            "ref_doctype": "Sales Order",
            "limit": 100,
        })
        doc_valid.validate()

    def test_validation_action_allowed_values(self):
        """Action must be one of Create, Update, Submit, Cancel, Delete."""
        doc_invalid = ChangeLogView({
            "doctype": "Change Log View",
            "action": "InvalidAction",
            "limit": 100,
        })
        with self.assertRaises(Exception):
            doc_invalid.validate()

        for act in ("Create", "Update", "Submit", "Cancel", "Delete"):
            with self.subTest(action=act):
                doc_act = ChangeLogView({
                    "doctype": "Change Log View",
                    "action": act,
                    "limit": 100,
                })
                doc_act.validate()

    def test_compare_versions_behavior(self):
        """compare_versions detects field diffs and handles various types."""
        diff = compare_versions(
            {"status": "Draft", "total": 100, "customer": "Cust1"},
            {"status": "Submitted", "total": 100, "customer": "Cust2"},
        )
        fields_changed = {d["field"]: (d["old_value"], d["new_value"]) for d in diff}
        self.assertEqual(fields_changed["status"], ("Draft", "Submitted"))
        self.assertEqual(fields_changed["customer"], ("Cust1", "Cust2"))
        self.assertNotIn("total", fields_changed)

    def test_get_log_query(self):
        """get_log handles filters and limit safely."""
        if not frappe:
            self.skipTest("Frappe is not available in mock environment")

        res = get_log(limit=50)
        self.assertIsInstance(res, list)

    def test_migration_patch_execution(self):
        """Patch t1019_change_log_view_contract is idempotent."""
        if not frappe:
            self.skipTest("Frappe is not available in mock environment")

        import importlib
        patch_mod = importlib.import_module("beeone_app.patches.t1019_change_log_view_contract")

        patch_mod.execute()
        patch_mod.execute()


if __name__ == "__main__":
    unittest.main()
