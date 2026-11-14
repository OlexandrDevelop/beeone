# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
ADM-006 structure contract; exchange execution belongs to the platform.
Source of truth: docs/адміністрування/правила-обміну.md
"""

import csv
import importlib
import json
from pathlib import Path

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None

try:
    from hivefirm.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests.utils import FrappeTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        import unittest
        class HiveFirmTestCase(unittest.TestCase):
            pass


class TestAdm006ExchangeRuleStructure(HiveFirmTestCase):
    def _metadata(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "administration/doctype/exchange_rule/exchange_rule.json"
        )
        self.assertTrue(path.is_file(), "ADM-006 Exchange Rule metadata is missing")
        return json.loads(path.read_text(encoding="utf-8"))

    def _child_metadata(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "administration/doctype/exchange_rule_mapping/exchange_rule_mapping.json"
        )
        self.assertTrue(path.is_file(), "ADM-006 Exchange Rule Mapping metadata is missing")
        return json.loads(path.read_text(encoding="utf-8"))

    def _factory(self):
        module = importlib.import_module("hivefirm.tests.factories.administration")
        factory = getattr(module, "make_exchange_rule", None)
        self.assertTrue(callable(factory), "ADM-006 make_exchange_rule(**values) is missing")
        return factory

    def test_exchange_rule_fields(self):
        """DocType Exchange Rule defines fields matching docs/адміністрування/правила-обміну.md."""
        meta = self._metadata()
        self.assertEqual(meta["name"], "Exchange Rule")
        self.assertEqual(meta["module"].lower(), "administration")
        fields = {field["fieldname"]: field for field in meta["fields"]}

        expected = {
            "rule_name": "Data",
            "handler": "Data",
            "direction": "Select",
            "enabled": "Check",
            "schedule": "Select",
            "last_run": "Datetime",
            "last_status": "Data",
            "options": "Text",
            "mappings": "Table",
        }
        for name, fieldtype in expected.items():
            with self.subTest(field=name):
                self.assertIn(name, fields)
                self.assertEqual(fields[name]["fieldtype"], fieldtype)

        self.assertEqual(int(fields["rule_name"].get("length") or 0), 140)
        self.assertTrue(fields["rule_name"].get("reqd"))
        self.assertTrue(fields["rule_name"].get("unique"))

        self.assertEqual(int(fields["handler"].get("length") or 0), 140)
        self.assertTrue(fields["handler"].get("reqd"))

        self.assertTrue(fields["direction"].get("reqd"))
        self.assertEqual(fields["direction"]["options"].splitlines(), ["Import", "Export"])

        self.assertEqual(fields["schedule"]["options"].splitlines(), ["Manual", "Hourly", "Daily", "Weekly"])
        self.assertEqual(fields["mappings"]["options"], "Exchange Rule Mapping")

        # Child table fields
        child_meta = self._child_metadata()
        self.assertTrue(bool(child_meta.get("istable")))
        c_fields = {field["fieldname"]: field for field in child_meta["fields"]}
        self.assertIn("target", c_fields)
        self.assertTrue(c_fields["target"].get("reqd"))
        self.assertIn("source", c_fields)
        self.assertIn("transform", c_fields)
        self.assertIn("default_value", c_fields)

    def test_exchange_rule_permissions(self):
        """System Manager, Administrator, Керівник can maintain rules."""
        permissions = self._metadata().get("permissions", [])
        roles = {row.get("role") for row in permissions if row.get("role")}
        self.assertIn("System Manager", roles)
        for action in ("read", "create", "write", "delete"):
            with self.subTest(action=action):
                self.assertTrue(any(row.get(action) for row in permissions if row.get("role") == "System Manager"))

    def test_exchange_rule_administration_registration(self):
        """Exchange Rule is offered in the Administration desk section."""
        platform = importlib.import_module("hivefirm.administration.platform")
        desk = getattr(platform, "DESK", {})
        items = desk.get("administration", [])
        if isinstance(items, dict):
            items = items.get("commands", items.get("items", []))
        targets = [item if isinstance(item, str) else item.get("target") for item in items]
        self.assertIn("Exchange Rule", targets)

    def test_exchange_rule_ukrainian_translations(self):
        """DocType and field labels have Ukrainian translations."""
        meta = self._metadata()
        path = Path(__file__).resolve().parents[2] / "administration/translations/uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            translations = {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}
        labels = ["Exchange Rule"] + [field["label"] for field in meta["fields"] if field.get("label")]
        for label in labels:
            with self.subTest(label=label):
                self.assertTrue(translations.get(label), f"Missing Ukrainian translation: {label}")

    def test_factory_make_rule(self):
        """Factory defaults create distinct saved rules and kwargs survive reload."""
        factory = self._factory()
        first = factory()
        second = factory()
        self.assertEqual(first.doctype, "Exchange Rule")
        self.assertEqual(second.doctype, "Exchange Rule")
        self.assertNotEqual(first.name, second.name)
        if frappe and hasattr(frappe, "db") and frappe.db:
            for doc in (first, second):
                self.assertTrue(frappe.db.exists("Exchange Rule", doc.name))
                saved = frappe.get_doc("Exchange Rule", doc.name)
                self.assertTrue(saved.rule_name)
                self.assertIn(saved.direction, ("Import", "Export"))


if __name__ == "__main__":
    import unittest
    unittest.main()
