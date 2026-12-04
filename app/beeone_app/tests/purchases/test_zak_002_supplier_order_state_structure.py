# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib
import json
from pathlib import Path
import sys
import unittest

_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    from beeone_app.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass


class TestZak002SupplierOrderStateStructure(HiveFirmTestCase):
    """Tests for the approved ZAK-002 Supplier Order State structure."""

    def _doctype_json(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "purchases"
            / "doctype"
            / "supplier_order_state"
            / "supplier_order_state.json"
        )
        self.assertTrue(path.is_file(), f"Supplier Order State DocType is missing: {path}")
        with path.open(encoding="utf-8") as source:
            return json.load(source)

    def test_order_state_fields(self):
        """The DocType defines code, title, state_group, color, sort_order, comment, deletion_mark."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), "Supplier Order State")
        self.assertEqual(str(data.get("module", "")).lower(), "purchases")
        self.assertEqual(data.get("autoname"), "field:code")
        self.assertEqual(data.get("title_field"), "title")

        fields = {
            field.get("fieldname"): field
            for field in data.get("fields", [])
            if field.get("fieldname")
        }
        for fieldname in ("code", "title", "state_group", "color", "sort_order", "comment", "deletion_mark", "predefined_id"):
            self.assertIn(fieldname, fields, f"Missing {fieldname} field")

        code = fields["code"]
        self.assertEqual(code.get("fieldtype"), "Data")
        self.assertEqual(int(code.get("length") or 9), 9)
        self.assertTrue(bool(code.get("read_only")), "code must be read-only")
        self.assertTrue(bool(code.get("unique")), "code must be unique")

        title = fields["title"]
        self.assertEqual(title.get("fieldtype"), "Data")
        self.assertEqual(int(title.get("length") or 60), 60)
        self.assertTrue(bool(title.get("reqd")), "title must be required")

        state_group = fields["state_group"]
        self.assertEqual(state_group.get("fieldtype"), "Select")
        self.assertEqual(
            [value.strip() for value in (state_group.get("options") or "").splitlines() if value.strip()],
            ["open", "in_progress", "completed", "canceled"],
        )
        self.assertEqual(state_group.get("default"), "open")

        color = fields["color"]
        self.assertEqual(color.get("fieldtype"), "Data")
        self.assertEqual(int(color.get("length") or 7), 7)

        sort_order = fields["sort_order"]
        self.assertEqual(sort_order.get("fieldtype"), "Int")
        self.assertEqual(int(sort_order.get("length") or 3), 3)

        self.assertEqual(fields["comment"].get("fieldtype"), "Text")
        self.assertEqual(fields["deletion_mark"].get("fieldtype"), "Check")

    def test_factory_make_state(self):
        """The purchases factory creates and saves a Supplier Order State document."""
        try:
            factories = importlib.import_module("beeone_app.tests.factories.purchases")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Purchases test factories are unavailable: {exc}")
        factory = getattr(factories, "make_supplier_order_state", None)
        self.assertTrue(callable(factory), "make_supplier_order_state(**values) is missing")

        state = factory(title="ZAK-002 test supplier state", state_group="in_progress", color="#336699")
        self.assertIsNotNone(state)
        self.assertEqual(state.doctype, "Supplier Order State")
        self.assertEqual(state.title, "ZAK-002 test supplier state")
        self.assertEqual(state.state_group, "in_progress")
        self.assertEqual(state.color, "#336699")
        self.assertTrue(state.name, "Factory must return a saved document")
        self.assertTrue(state.code, "Factory must set code")
        self.assertEqual(len(state.code), 9)
        self.assertTrue(state.get("creation"), "Factory must insert the document")
