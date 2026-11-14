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
    from hivefirm.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass


class TestAdm002AccessProfileStructure(HiveFirmTestCase):
    """Red tests for ADM-002: Access Profile structure and factory."""

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parent.parent.parent

    def _doctype_path(self, folder: str, filename: str) -> Path:
        return self._app_root() / "administration" / "doctype" / folder / filename

    def _require_json(self, path: Path, label: str) -> dict:
        if not path.is_file():
            raise NotImplementedError(f"{label} DocType JSON is not implemented yet: {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self, data: dict) -> dict[str, dict]:
        return {
            field.get("fieldname"): field
            for field in data.get("fields", [])
            if field.get("fieldname")
        }

    def _translations(self) -> dict[str, str]:
        path = self._app_root() / "administration" / "translations" / "uk.csv"
        if not path.is_file():
            return {}
        result = {}
        with path.open(encoding="utf-8", newline="") as stream:
            for row in csv.reader(stream):
                if len(row) >= 2 and row[0].strip():
                    result[row[0].strip()] = row[1].strip()
        return result

    def _require_factory(self):
        try:
            module = importlib.import_module("hivefirm.tests.factories.administration")
        except (ImportError, ModuleNotFoundError) as exc:
            raise NotImplementedError(
                "Factory make_access_profile is not implemented yet in "
                "hivefirm.tests.factories.administration"
            ) from exc
        factory = getattr(module, "make_access_profile", None)
        if factory is None:
            raise NotImplementedError(
                "Function make_access_profile is not defined in "
                "hivefirm.tests.factories.administration"
            )
        return factory

    def test_access_profile_fields(self):
        """Access Profile and Access Profile Role metadata match ADM-002."""
        profile = self._require_json(
            self._doctype_path("access_profile", "access_profile.json"),
            "Access Profile",
        )
        role = self._require_json(
            self._doctype_path("access_profile_role", "access_profile_role.json"),
            "Access Profile Role",
        )

        self.assertEqual(profile.get("name"), "Access Profile")
        self.assertEqual(str(profile.get("module", "")).lower(), "administration")
        self.assertEqual(profile.get("title_field"), "title")
        fields = self._fields(profile)
        self.assertIn("title", fields)
        self.assertIn("description", fields)
        self.assertIn("deletion_mark", fields)
        self.assertIn("roles", fields)

        title = fields["title"]
        self.assertEqual(title.get("fieldtype"), "Data")
        self.assertEqual(int(title.get("length") or 0), 100)
        self.assertTrue(bool(title.get("reqd")))
        self.assertEqual(fields["description"].get("fieldtype"), "Text")
        self.assertEqual(fields["deletion_mark"].get("fieldtype"), "Check")

        roles = fields["roles"]
        self.assertEqual(roles.get("fieldtype"), "Table")
        self.assertEqual(roles.get("options"), "Access Profile Role")

        self.assertEqual(role.get("name"), "Access Profile Role")
        self.assertTrue(bool(role.get("istable") or role.get("is_child_table")))
        role_fields = self._fields(role)
        self.assertIn("role", role_fields)
        role_link = role_fields["role"]
        self.assertEqual(role_link.get("fieldtype"), "Link")
        self.assertEqual(role_link.get("options"), "Role")
        self.assertTrue(bool(role_link.get("reqd")))

        try:
            platform = importlib.import_module("hivefirm.administration.platform")
        except (ImportError, ModuleNotFoundError) as exc:
            raise NotImplementedError("hivefirm.administration.platform is not implemented yet") from exc
        desk = getattr(platform, "DESK", None)
        self.assertTrue(desk, "administration.platform.DESK must be defined")
        administration = desk.get("administration", []) if isinstance(desk, dict) else []
        items = administration.get("commands", administration.get("items", [])) if isinstance(administration, dict) else administration
        targets = [item if isinstance(item, str) else item.get("target", "") for item in items]
        self.assertIn("Access Profile", targets)

        translations = self._translations()
        self.assertTrue(translations.get("Access Profile"), "Access Profile needs a Ukrainian translation")
        for label, fieldname in (
            ("Title", "title"),
            ("Description", "description"),
            ("Deletion Mark", "deletion_mark"),
            ("Roles", "roles"),
            ("Role", "role"),
        ):
            self.assertTrue(
                translations.get(label) or translations.get(fieldname),
                f"Missing Ukrainian translation for {label} ({fieldname})",
            )

    def test_factory_make_profile(self):
        """make_access_profile creates a profile and retains supplied roles."""
        make_access_profile = self._require_factory()
        profile = make_access_profile(
            title="ADM-002 test profile",
            description="Profile created by ADM-002 tests",
            deletion_mark=0,
            roles=[{"role": "System Manager"}, {"role": "Administrator"}],
        )
        self.assertIsNotNone(profile)

        value = lambda name: getattr(profile, name, None) if not isinstance(profile, dict) else profile.get(name)
        self.assertEqual(value("title"), "ADM-002 test profile")
        self.assertEqual(value("description"), "Profile created by ADM-002 tests")
        self.assertTrue(value("name"), "Factory profile must be saved and have a document name")
        import frappe

        self.assertTrue(
            frappe.db.exists("Access Profile", value("name")),
            "Factory profile must be persisted as an Access Profile",
        )
        rows = value("roles")
        self.assertIsNotNone(rows)
        self.assertEqual([getattr(row, "role", None) if not isinstance(row, dict) else row.get("role") for row in rows], ["System Manager", "Administrator"])
