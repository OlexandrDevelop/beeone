# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path
import sys
import unittest

_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None

try:
    from beeone_app.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass


class TestCrm002LeadStageStructure(HiveFirmTestCase):
    """Тести для CRM-002: Етапи воронки продажів — структура DocType Lead Stage згідно з docs/crm/етапи-воронки.md."""

    def _get_app_root(self) -> Path:
        return Path(__file__).resolve().parent.parent.parent

    def _get_doctype_json_path(self) -> Path:
        return (
            self._get_app_root()
            / "crm"
            / "doctype"
            / "lead_stage"
            / "lead_stage.json"
        )

    def _require_doctype_json(self) -> dict:
        json_path = self._get_doctype_json_path()
        if not json_path.is_file():
            raise NotImplementedError(
                f"DocType 'Lead Stage' JSON file does not exist yet at {json_path}"
            )
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _require_controller_class(self):
        try:
            mod = importlib.import_module(
                "beeone_app.crm.doctype.lead_stage.lead_stage"
            )
        except (ImportError, ModuleNotFoundError) as e:
            raise NotImplementedError(
                "LeadStage controller is not implemented yet in beeone_app.crm.doctype.lead_stage.lead_stage"
            ) from e

        cls = getattr(mod, "LeadStage", None)
        if cls is None:
            raise NotImplementedError(
                "Class 'LeadStage' not found in beeone_app.crm.doctype.lead_stage.lead_stage"
            )
        return cls

    def _require_factory(self):
        try:
            mod = importlib.import_module("beeone_app.tests.factories.crm")
        except (ImportError, ModuleNotFoundError) as e:
            raise NotImplementedError(
                "Factory 'make_lead_stage' is not implemented yet in beeone_app.tests.factories.crm"
            ) from e

        fn = getattr(mod, "make_lead_stage", None)
        if fn is None:
            raise NotImplementedError(
                "Function 'make_lead_stage' not found in beeone_app.tests.factories.crm"
            )
        return fn

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = self._get_app_root() / "crm" / "translations" / "uk.csv"
        if not csv_path.is_file():
            return {}
        translations = {}
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    def test_lead_stage_fields(self):
        """DocType Lead Stage містить поля: code, title, stage_kind, sort_order, probability, color, is_inactive, deletion_mark."""
        data = self._require_doctype_json()

        self.assertEqual(
            data.get("name"), "Lead Stage", "DocType name must be 'Lead Stage'"
        )
        self.assertEqual(
            str(data.get("module")).strip().lower(),
            "crm",
            "DocType module must be 'crm'",
        )
        self.assertEqual(data.get("title_field"), "title")
        self.assertEqual(data.get("sort_field"), "sort_order", "sort_field must be 'sort_order'")

        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}

        self.assertNotIn("stage_order", fields, "Surrogate field 'stage_order' must not exist; use 'sort_order'")
        self.assertNotIn("stage_type", fields, "Surrogate field 'stage_type' must not exist; use 'stage_kind'")

        expected_fields = [
            "code",
            "title",
            "stage_kind",
            "sort_order",
            "probability",
            "color",
            "is_inactive",
            "deletion_mark",
        ]
        for fieldname in expected_fields:
            self.assertIn(fieldname, fields, f"Missing required field: {fieldname}")

        self.assertTrue(bool(fields["title"].get("reqd")))
        self.assertTrue(bool(fields["title"].get("unique")))
        self.assertTrue(bool(fields["stage_kind"].get("reqd")))
        self.assertTrue(bool(fields["sort_order"].get("reqd")))

        opts = [o.strip() for o in str(fields["stage_kind"].get("options", "")).splitlines() if o.strip()]
        self.assertIn("open", opts)
        self.assertIn("won", opts)
        self.assertIn("lost", opts)

    def test_factory_make_stage(self):
        """Фабрика створює етап воронки з коректними полями."""
        make_stage = self._require_factory()
        stage = make_stage(
            title="Кваліфікація (тест)",
            stage_kind="open",
            sort_order=2,
            probability=30.0,
        )
        self.assertIsNotNone(stage)
        val = lambda name: getattr(stage, name, None) if not isinstance(stage, dict) else stage.get(name)
        self.assertEqual(val("title"), "Кваліфікація (тест)")
        self.assertEqual(val("stage_kind"), "open")
        self.assertEqual(int(val("sort_order")), 2)
        self.assertEqual(float(val("probability")), 30.0)
