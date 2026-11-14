# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""ADM-006 structure contract; exchange execution belongs to the platform."""

import csv
import importlib
import json
from pathlib import Path

import frappe

from hivefirm.tests.base import HiveFirmTestCase


class TestAdm006ExchangeRuleStructure(HiveFirmTestCase):
    def _metadata(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "administration/doctype/exchange_rule/exchange_rule.json"
        )
        self.assertTrue(path.is_file(), "ADM-006 Exchange Rule metadata is missing")
        return json.loads(path.read_text(encoding="utf-8"))

    def _factory(self):
        module = importlib.import_module("hivefirm.tests.factories.administration")
        factory = getattr(module, "make_exchange_rule", None)
        self.assertTrue(callable(factory), "ADM-006 make_exchange_rule(**values) is missing")
        return factory

    def test_exchange_rule_fields(self):
        """The app owns the seven fields and exact types in the approved task."""
        meta = self._metadata()
        self.assertEqual(meta["name"], "Exchange Rule")
        self.assertEqual(meta["module"].lower(), "administration")
        fields = {field["fieldname"]: field for field in meta["fields"]}
        expected = {
            "title": "Data",
            "exchange_direction": "Select",
            "target_doctype": "Link",
            "format": "Select",
            "schedule": "Data",
            "is_active": "Check",
            "deletion_mark": "Check",
        }
        for name, fieldtype in expected.items():
            with self.subTest(field=name):
                self.assertIn(name, fields)
                self.assertEqual(fields[name]["fieldtype"], fieldtype)
        self.assertEqual(int(fields["title"].get("length") or 0), 100)
        self.assertTrue(fields["title"].get("reqd"))
        self.assertTrue(fields["exchange_direction"].get("reqd"))
        self.assertEqual(fields["exchange_direction"]["options"].splitlines(), ["import", "export", "sync"])
        self.assertEqual(fields["format"]["options"].splitlines(), ["xml", "json", "csv"])
        self.assertEqual(fields["target_doctype"]["options"], "DocType")
        self.assertEqual(int(fields["schedule"].get("length") or 0), 50)

    def test_exchange_rule_permissions(self):
        """System Manager can maintain rules; other roles cannot change them."""
        permissions = self._metadata().get("permissions", [])
        managers = [row for row in permissions if row.get("role") == "System Manager" and not row.get("permlevel")]
        self.assertTrue(managers, "Exchange Rule needs System Manager permissions")
        for action in ("read", "create", "write", "delete"):
            with self.subTest(action=action):
                self.assertTrue(any(row.get(action) for row in managers))
        for row in permissions:
            if row.get("role") != "System Manager":
                for action in ("create", "write", "delete"):
                    self.assertFalse(row.get(action), f"{row.get('role')} must not {action} rules")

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
        """New DocType and field labels have Ukrainian translations."""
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
        for doc in (first, second):
            self.assertTrue(frappe.db.exists("Exchange Rule", doc.name))
            saved = frappe.get_doc("Exchange Rule", doc.name)
            self.assertTrue(saved.title)
            self.assertIn(saved.exchange_direction, ("import", "export", "sync"))

        for direction, data_format in (("import", "xml"), ("export", "json"), ("sync", "csv")):
            with self.subTest(direction=direction, format=data_format):
                values = {
                    "title": f"ADM-006 {direction} {frappe.generate_hash(length=10)}",
                    "exchange_direction": direction,
                    "target_doctype": "User",
                    "format": data_format,
                    "schedule": "0 * * * *",
                    "is_active": 0 if direction == "export" else 1,
                    "deletion_mark": 1 if direction == "sync" else 0,
                }
                doc = factory(**values)
                self.assertEqual(doc.doctype, "Exchange Rule")
                self.assertTrue(frappe.db.exists("Exchange Rule", doc.name))
                saved = frappe.get_doc("Exchange Rule", doc.name)
                for name, value in values.items():
                    self.assertEqual(saved.get(name), value, name)
