# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path
import unittest

try:
    from beeone_app.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass


class TestAdm005ActivityLogReport(HiveFirmTestCase):
    """Structure tests for ADM-005: the administration Activity Log Report."""

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parent.parent.parent

    def _report_root(self) -> Path:
        return self._app_root() / "administration" / "report" / "activity_log_report"

    def _require_metadata(self) -> dict:
        path = self._report_root() / "activity_log_report.json"
        if not path.is_file():
            raise NotImplementedError(f"Activity Log Report JSON is not implemented yet: {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _report_module(self):
        try:
            return importlib.import_module(
                "beeone_app.administration.report.activity_log_report.activity_log_report"
            )
        except (ImportError, ModuleNotFoundError) as exc:
            raise NotImplementedError("Activity Log Report is not implemented yet") from exc

    def _translations(self) -> dict[str, str]:
        path = self._app_root() / "administration" / "translations" / "uk.csv"
        if not path.is_file():
            raise NotImplementedError(f"Ukrainian translations are not implemented: {path}")
        with path.open(encoding="utf-8", newline="") as stream:
            return {
                row[0].strip(): row[1].strip()
                for row in csv.reader(stream)
                if len(row) >= 2 and row[0].strip()
            }

    def _desk_items(self, desk):
        administration = desk.get("administration", []) if isinstance(desk, dict) else []
        if isinstance(administration, dict):
            administration = administration.get("commands", administration.get("items", []))
        return [
            item if isinstance(item, str) else item.get("target", item.get("name", ""))
            for item in administration
        ]

    def _spec(self, module, name: str):
        value = getattr(module, name.upper(), None)
        if value is None:
            getter = getattr(module, f"get_{name}", None)
            if callable(getter):
                value = getter()
        if value is None:
            raise NotImplementedError(
                f"Activity Log Report must expose {name.upper()} or get_{name}()"
            )
        return value

    def _fieldnames(self, entries) -> set[str]:
        names = set()
        for entry in entries:
            if isinstance(entry, str):
                names.add(entry)
            elif isinstance(entry, dict):
                names.add(str(entry.get("fieldname") or entry.get("field") or entry.get("id")))
            else:
                names.add(str(getattr(entry, "fieldname", None) or getattr(entry, "field", None)))
        return names - {"None"}

    def test_log_report_registered(self):
        """Activity Log Report is a standard report in Administration."""
        metadata = self._require_metadata()
        self.assertEqual(metadata.get("name"), "Activity Log Report")
        self.assertEqual(str(metadata.get("module", "")).lower(), "administration")
        self.assertEqual(metadata.get("report_type"), "Script Report")
        self.assertEqual(metadata.get("ref_doctype"), "Activity Log")

        try:
            platform = importlib.import_module("beeone_app.administration.platform")
        except (ImportError, ModuleNotFoundError) as exc:
            raise NotImplementedError("beeone_app.administration.platform is not implemented yet") from exc
        self.assertIn("Activity Log Report", self._desk_items(getattr(platform, "DESK", {})))

        translations = self._translations()
        for label in (
            "Activity Log Report", "Date and Time", "User", "IP Address",
            "Operation", "Log Level", "Status", "Subject", "Content", "Reference",
        ):
            self.assertTrue(
                translations.get(label),
                f"Missing Ukrainian translation for visible label {label}",
            )

    def test_log_columns(self):
        """Filters and columns expose the Activity Log fields from ADM-005."""
        module = self._report_module()
        filters = self._fieldnames(self._spec(module, "filters"))
        self.assertTrue(
            {
                "period_from", "period_to", "user", "operation", "status",
                "reference_doctype", "ip_address", "search", "limit",
            } <= filters,
            f"Activity Log Report filters are incomplete: {sorted(filters)}",
        )

        columns = self._fieldnames(self._spec(module, "columns"))
        self.assertTrue(
            {
                "communication_date", "user", "operation", "log_level", "status", "subject",
                "content", "reference", "ip_address",
            } <= columns,
            f"Activity Log Report columns are incomplete: {sorted(columns)}",
        )

        metadata = self._require_metadata()
        self.assertEqual(metadata["filters"], self._spec(module, "filters"))
        self.assertEqual(metadata["columns"], self._spec(module, "columns"))
        definitions = {entry["fieldname"]: entry for entry in module.get_filters()}
        self.assertEqual(definitions["log_level"]["options"].split(), ["info", "warning", "error"])
        self.assertEqual(definitions["status"]["options"].split(), ["Success", "Failed"])
        self.assertEqual(definitions["user"]["options"], "User")
        self.assertEqual(definitions["limit"]["default"], 200)
        for name in ("period_from", "period_to", "limit"):
            self.assertTrue(definitions[name]["reqd"])
        translations = self._translations()
        for entry in (*module.get_filters(), *module.get_columns()):
            self.assertTrue(translations.get(entry["label"]), entry["label"])
        # Getters must not let one caller mutate the shared report definition.
        module.get_columns()[0]["label"] = "changed"
        self.assertEqual(module.get_columns()[0]["label"], "Date and Time")
