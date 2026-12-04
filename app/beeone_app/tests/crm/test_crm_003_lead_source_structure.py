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


class TestCrm003LeadSourceStructure(HiveFirmTestCase):
    """Specification tests for the Lead Source DocType and its factory."""

    def _doctype_json(self) -> dict:
        path = (
            Path(__file__).resolve().parent.parent.parent
            / "crm"
            / "doctype"
            / "lead_source"
            / "lead_source.json"
        )
        self.assertTrue(path.is_file(), f"Lead Source DocType JSON is missing: {path}")
        return json.loads(path.read_text(encoding="utf-8"))

    def test_lead_source_fields(self):
        """Lead Source defines code, title, description, monthly_cost, is_inactive, deletion_mark."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), "Lead Source")
        self.assertEqual(str(data.get("module", "")).lower(), "crm")
        self.assertEqual(data.get("title_field"), "title")
        self.assertEqual(data.get("autoname"), "field:code")

        fields = {
            field.get("fieldname"): field
            for field in data.get("fields", [])
            if field.get("fieldname")
        }

        for fieldname in ("code", "title", "description", "monthly_cost", "is_inactive", "deletion_mark"):
            self.assertIn(fieldname, fields, f"Missing {fieldname} field")

        code = fields["code"]
        self.assertEqual(code.get("fieldtype"), "Data")
        self.assertEqual(int(code.get("length") or 9), 9)
        self.assertTrue(bool(code.get("read_only")), "code must be read-only")
        self.assertTrue(bool(code.get("unique")), "code must be unique")

        title = fields["title"]
        self.assertEqual(title.get("fieldtype"), "Data")
        self.assertEqual(int(title.get("length") or 0), 100)
        self.assertTrue(bool(title.get("reqd")), "title must be required")

        self.assertEqual(fields["description"].get("fieldtype"), "Text")
        self.assertIn(fields["monthly_cost"].get("fieldtype"), ("Currency", "Float"))
        self.assertEqual(fields["is_inactive"].get("fieldtype"), "Check")
        self.assertEqual(fields["deletion_mark"].get("fieldtype"), "Check")

    def test_factory_make_source(self):
        """make_lead_source(**values) creates a Lead Source with supplied values."""
        try:
            factory_module = importlib.import_module("beeone_app.tests.factories.crm")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"CRM test factories must be importable: {exc}")
        make_lead_source = getattr(factory_module, "make_lead_source", None)
        self.assertTrue(callable(make_lead_source), "make_lead_source must be defined")

        title = "CRM-003 referral source test"
        source = make_lead_source(title=title, description="Referrals from partners")
        self.assertIsNotNone(source)
        get_value = (
            (lambda key: source.get(key))
            if isinstance(source, dict)
            else (lambda key: getattr(source, key, None))
        )
        self.assertEqual(get_value("doctype"), "Lead Source")
        self.assertEqual(get_value("title"), title)
        self.assertEqual(get_value("description"), "Referrals from partners")
        self.assertTrue(get_value("code"))
        self.assertEqual(len(get_value("code")), 9)
