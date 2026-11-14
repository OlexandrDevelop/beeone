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
    from hivefirm.tests.base import HiveFirmTestCase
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
        """The DocType defines title, state_type and color with approved field metadata."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), "Supplier Order State")
        self.assertEqual(str(data.get("module", "")).lower(), "purchases")

        fields = {
            field.get("fieldname"): field
            for field in data.get("fields", [])
            if field.get("fieldname")
        }
        for fieldname in ("title", "state_type", "color", "deletion_mark"):
            self.assertIn(fieldname, fields, f"Missing {fieldname} field")

        title = fields["title"]
        self.assertEqual(title.get("fieldtype"), "Data")
        self.assertEqual(int(title.get("length") or 50), 50)
        self.assertTrue(bool(title.get("reqd")), "title must be required")

        state_type = fields["state_type"]
        self.assertEqual(state_type.get("fieldtype"), "Select")
        self.assertEqual(
            [value.strip() for value in (state_type.get("options") or "").splitlines() if value.strip()],
            ["open", "in_progress", "completed", "cancelled"],
        )

        color = fields["color"]
        self.assertEqual(color.get("fieldtype"), "Data")
        self.assertEqual(int(color.get("length") or 20), 20)
        self.assertEqual(fields["deletion_mark"].get("fieldtype"), "Check")

    def test_factory_make_state(self):
        """The purchases factory creates and saves a Supplier Order State document."""
        try:
            factories = importlib.import_module("hivefirm.tests.factories.purchases")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Purchases test factories are unavailable: {exc}")
        factory = getattr(factories, "make_supplier_order_state", None)
        self.assertTrue(callable(factory), "make_supplier_order_state(**values) is missing")

        state = factory(title="ZAK-002 test supplier state", state_type="in_progress", color="#336699")
        self.assertIsNotNone(state)
        self.assertEqual(state.doctype, "Supplier Order State")
        self.assertEqual(state.title, "ZAK-002 test supplier state")
        self.assertEqual(state.state_type, "in_progress")
        self.assertEqual(state.color, "#336699")
        self.assertTrue(state.name, "Factory must return a saved document")
        self.assertTrue(state.get("creation"), "Factory must insert the document")
