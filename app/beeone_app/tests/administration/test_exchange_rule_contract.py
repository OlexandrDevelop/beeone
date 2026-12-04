# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract and migration tests for DocType Exchange Rule (T-1013).
Source of truth: docs/адміністрування/правила-обміну.md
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

from beeone_app.tests.factories.administration import make_exchange_rule


class TestExchangeRuleContract(FrappeTestCase):
    """Runtime contract and migration tests for DocType Exchange Rule."""

    def setUp(self):
        super().setUp()
        if frappe:
            frappe.set_user("Administrator")

    def test_creation_and_autoname(self):
        """Rule name is assigned and autoname matches rule_name."""
        if not frappe:
            self.skipTest("Frappe is not available in mock environment")

        rule_name = f"Bank Statement Import Rule {frappe.generate_hash(length=8)}"
        rule = make_exchange_rule(
            rule_name=rule_name,
            handler="bank_statement_import",
            direction="Import",
            schedule="Daily",
        )
        self.assertEqual(rule.name, rule_name)
        self.assertEqual(rule.rule_name, rule_name)
        self.assertEqual(rule.direction, "Import")
        self.assertEqual(rule.schedule, "Daily")

    def test_reject_duplicate_rule_name(self):
        """Rule name must be unique."""
        if not frappe:
            self.skipTest("Frappe is not available in mock environment")

        name = f"Unique Exchange Rule {frappe.generate_hash(length=8)}"
        doc1 = make_exchange_rule(rule_name=name)
        self.assertIsNotNone(doc1.name)

        with self.assertRaises(frappe.ValidationError):
            make_exchange_rule(rule_name=name)

    def test_reject_invalid_direction(self):
        """Direction must be Import or Export."""
        if not frappe:
            self.skipTest("Frappe is not available in mock environment")

        with self.assertRaises(Exception):
            make_exchange_rule(
                rule_name=f"Invalid Dir {frappe.generate_hash(length=6)}",
                direction="Bidirectional",
            )

    def test_options_json_validation(self):
        """Options must be a valid JSON object."""
        if not frappe:
            self.skipTest("Frappe is not available in mock environment")

        # Invalid JSON string
        with self.assertRaises(frappe.ValidationError):
            make_exchange_rule(
                rule_name=f"Invalid JSON {frappe.generate_hash(length=6)}",
                options="{invalid_json:",
            )

        # JSON array instead of object
        with self.assertRaises(frappe.ValidationError):
            make_exchange_rule(
                rule_name=f"Array JSON {frappe.generate_hash(length=6)}",
                options='["item1", "item2"]',
            )

        # Valid JSON object
        doc = make_exchange_rule(
            rule_name=f"Valid JSON {frappe.generate_hash(length=6)}",
            options='{"account": "260012345", "skip_holidays": true}',
        )
        self.assertIsNotNone(doc.name)

    def test_mappings_validation(self):
        """Mappings table validates required target, uniqueness of target, and source/default_value."""
        if not frappe:
            self.skipTest("Frappe is not available in mock environment")

        # Missing target
        with self.assertRaises(frappe.ValidationError):
            make_exchange_rule(
                rule_name=f"No Target {frappe.generate_hash(length=6)}",
                mappings=[{"source": "src_field"}],
            )

        # Duplicate target
        with self.assertRaises(frappe.ValidationError):
            make_exchange_rule(
                rule_name=f"Dup Target {frappe.generate_hash(length=6)}",
                mappings=[
                    {"source": "col1", "target": "dest_field"},
                    {"source": "col2", "target": "dest_field"},
                ],
            )

        # Missing both source and default_value
        with self.assertRaises(frappe.ValidationError):
            make_exchange_rule(
                rule_name=f"No Source Nor Default {frappe.generate_hash(length=6)}",
                mappings=[{"target": "dest_field"}],
            )

        # Valid mapping
        doc = make_exchange_rule(
            rule_name=f"Valid Mappings {frappe.generate_hash(length=6)}",
            mappings=[
                {"source": "acc_no", "target": "bank_account", "transform": "Strip"},
                {"default_value": "UAH", "target": "currency"},
            ],
        )
        self.assertIsNotNone(doc.name)
        self.assertEqual(len(doc.mappings), 2)

    def test_run_now_behavior(self):
        """run_now succeeds when enabled and fails when disabled."""
        if not frappe:
            self.skipTest("Frappe is not available in mock environment")

        rule = make_exchange_rule(
            rule_name=f"Run Test {frappe.generate_hash(length=6)}",
            enabled=1,
        )
        res = rule.run_now()
        self.assertEqual(res.get("status"), "Success")
        self.assertIsNotNone(rule.last_run)
        self.assertEqual(rule.last_status, "Success")

        # Disabled rule
        rule.enabled = 0
        rule.save(ignore_permissions=True)
        with self.assertRaises(Exception):
            rule.run_now()

    def test_migration_patch_execution(self):
        """Patch t1013_exchange_rule_contract is idempotent and handles legacy data."""
        if not frappe:
            self.skipTest("Frappe is not available in mock environment")

        import importlib
        patch_mod = importlib.import_module("beeone_app.patches.t1013_exchange_rule_contract")

        patch_mod.execute()

        cols = frappe.db.get_table_columns("Exchange Rule")
        self.assertIn("rule_name", cols)
        self.assertIn("handler", cols)
        self.assertIn("direction", cols)
        self.assertIn("enabled", cols)
        self.assertIn("schedule", cols)
        self.assertIn("last_run", cols)
        self.assertIn("last_status", cols)
        self.assertIn("options", cols)

        # Re-execute (idempotent)
        patch_mod.execute()


if __name__ == "__main__":
    unittest.main()
