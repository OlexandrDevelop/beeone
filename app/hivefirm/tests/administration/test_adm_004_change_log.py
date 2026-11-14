# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path
import unittest

try:
    from hivefirm.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass


class TestAdm004ChangeLog(HiveFirmTestCase):
    """Red tests for ADM-004: the administration change-log view."""

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parent.parent.parent

    def _platform(self):
        try:
            return importlib.import_module("hivefirm.administration.platform")
        except (ImportError, ModuleNotFoundError) as exc:
            raise NotImplementedError(
                "hivefirm.administration.platform is not implemented yet"
            ) from exc

    def _view_module(self):
        try:
            return importlib.import_module(
                "hivefirm.administration.doctype.change_log_view.change_log_view"
            )
        except (ImportError, ModuleNotFoundError) as exc:
            raise NotImplementedError("Change Log View is not implemented yet") from exc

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
        administration = desk.get("administration", [])
        if isinstance(administration, dict):
            administration = administration.get("commands", administration.get("items", []))
        return [item if isinstance(item, str) else item.get("target", item.get("name", ""))
                for item in administration]

    def test_change_log_registered(self):
        """Change Log View is a metadata view in Administration and uses versioning."""
        path = (
            self._app_root()
            / "administration"
            / "doctype"
            / "change_log_view"
            / "change_log_view.json"
        )
        if not path.is_file():
            raise NotImplementedError(f"Change Log View JSON is not implemented yet: {path}")
        with path.open(encoding="utf-8") as stream:
            metadata = json.load(stream)

        self.assertEqual(metadata.get("name"), "Change Log View")
        self.assertEqual(str(metadata.get("module", "")).lower(), "administration")
        fields = {
            field.get("fieldname"): field
            for field in metadata.get("fields", [])
            if field.get("fieldname")
        }
        for fieldname in (
            "timestamp", "user", "action", "ref_doctype", "ref_name",
            "field", "old_value", "new_value", "period_from", "period_to", "limit",
        ):
            self.assertIn(fieldname, fields, f"Change Log View is missing {fieldname}")

        self.assertEqual(fields["limit"].get("fieldtype"), "Int")
        self.assertTrue(bool(fields["limit"].get("reqd")))
        self.assertEqual(fields["period_from"].get("fieldtype"), "Datetime")
        self.assertEqual(fields["period_to"].get("fieldtype"), "Datetime")

        platform = self._platform()
        self.assertIn("Change Log View", self._desk_items(getattr(platform, "DESK", {})))
        change_log = getattr(platform, "CHANGE_LOG", None)
        self.assertIsNotNone(
            change_log,
            "administration.platform.CHANGE_LOG must expose the platform versioning hook",
        )
        self.assertIsInstance(change_log, (list, tuple, set))

        translations = self._translations()
        for label in (
            "Change Log View", "Timestamp", "User", "Action", "Object Type",
            "Object", "Field", "Old Value", "New Value", "Period From", "Period To", "Limit",
        ):
            self.assertTrue(
                translations.get(label),
                f"Missing Ukrainian translation for visible label {label}",
            )

    def test_version_diff(self):
        """Version comparison returns changed fields with old and new values."""
        module = self._view_module()
        compare = getattr(module, "compare_versions", None)
        if compare is None:
            compare = getattr(module, "get_version_diff", None)
        if compare is None or not callable(compare):
            raise NotImplementedError(
                "Change Log View must provide compare_versions(old, new) "
                "or get_version_diff(old, new)"
            )

        diff = compare(
            {"title": "Before", "amount": 10, "unchanged": "same"},
            {"title": "After", "amount": 25, "unchanged": "same"},
        )
        self.assertIsInstance(diff, (list, tuple))
        by_field = {}
        for row in diff:
            if isinstance(row, dict):
                by_field[row.get("field")] = row
            else:
                by_field[getattr(row, "field", None)] = row
        self.assertEqual(set(by_field), {"title", "amount"})
        for field, old, new in (("title", "Before", "After"), ("amount", 10, 25)):
            row = by_field[field]
            value = lambda name: row.get(name) if isinstance(row, dict) else getattr(row, name, None)
            self.assertEqual(value("old_value"), old)
            self.assertEqual(value("new_value"), new)


if __name__ == "__main__":
    unittest.main()

