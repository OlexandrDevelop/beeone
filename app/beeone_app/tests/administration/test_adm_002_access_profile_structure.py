# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
from beeone_app.tests.base import desk_names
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


class TestAdm002AccessProfileStructure(HiveFirmTestCase):
    """Contract tests for ADM-002: Access Profile structure, child tables, and factory."""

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
            module = importlib.import_module("beeone_app.tests.factories.administration")
        except (ImportError, ModuleNotFoundError) as exc:
            raise NotImplementedError(
                "Factory make_access_profile is not implemented yet in "
                "beeone_app.tests.factories.administration"
            ) from exc
        factory = getattr(module, "make_access_profile", None)
        if factory is None:
            raise NotImplementedError(
                "Function make_access_profile is not defined in "
                "beeone_app.tests.factories.administration"
            )
        return factory

    def test_access_profile_exact_fields(self):
        """Access Profile metadata matches ADM-002 and docs/адміністрування/профілі-доступу.md."""
        profile = self._require_json(
            self._doctype_path("access_profile", "access_profile.json"),
            "Access Profile",
        )

        self.assertEqual(profile.get("name"), "Access Profile")
        self.assertEqual(str(profile.get("module", "")).lower(), "administration")
        self.assertEqual(profile.get("title_field"), "profile_name")
        self.assertEqual(profile.get("autoname"), "field:profile_name")

        fields = self._fields(profile)
        self.assertNotIn("title", fields, "Surrogate field 'title' must not exist; use 'profile_name'")
        self.assertIn("profile_name", fields)
        self.assertIn("description", fields)
        self.assertIn("is_supplied", fields)
        self.assertIn("supplied_id", fields)
        self.assertIn("role_profile", fields)
        self.assertIn("roles", fields)
        self.assertIn("access_kinds", fields)
        self.assertIn("deletion_mark", fields)

        pname = fields["profile_name"]
        self.assertEqual(pname.get("fieldtype"), "Data")
        self.assertEqual(int(pname.get("length") or 0), 150)
        self.assertTrue(bool(pname.get("reqd")))
        self.assertTrue(bool(pname.get("unique")))

        self.assertEqual(fields["description"].get("fieldtype"), "Text")
        self.assertTrue(bool(fields["is_supplied"].get("read_only")))
        self.assertTrue(bool(fields["supplied_id"].get("read_only")))
        self.assertTrue(bool(fields["role_profile"].get("read_only")))
        self.assertEqual(fields["role_profile"].get("options"), "Role Profile")
        self.assertEqual(fields["deletion_mark"].get("fieldtype"), "Check")

    def test_access_profile_roles_table(self):
        """roles child table is Access Profile Role with required Link Role."""
        role = self._require_json(
            self._doctype_path("access_profile_role", "access_profile_role.json"),
            "Access Profile Role",
        )
        self.assertEqual(role.get("name"), "Access Profile Role")
        self.assertTrue(bool(role.get("istable")))
        role_fields = self._fields(role)
        self.assertIn("role", role_fields)
        role_link = role_fields["role"]
        self.assertEqual(role_link.get("fieldtype"), "Link")
        self.assertEqual(role_link.get("options"), "Role")
        self.assertTrue(bool(role_link.get("reqd")))

    def test_access_profile_access_kinds_table(self):
        """access_kinds child table is Access Profile Access Kind with access_kind and all_allowed."""
        ak = self._require_json(
            self._doctype_path("access_profile_access_kind", "access_profile_access_kind.json"),
            "Access Profile Access Kind",
        )
        self.assertEqual(ak.get("name"), "Access Profile Access Kind")
        self.assertTrue(bool(ak.get("istable")))
        ak_fields = self._fields(ak)
        self.assertIn("access_kind", ak_fields)
        self.assertIn("all_allowed", ak_fields)
        self.assertEqual(ak_fields["access_kind"].get("fieldtype"), "Select")
        self.assertTrue(bool(ak_fields["access_kind"].get("reqd")))
        opts = [o.strip() for o in str(ak_fields["access_kind"].get("options", "")).splitlines() if o.strip()]
        self.assertIn("organization", opts)
        self.assertIn("warehouse", opts)
        self.assertIn("counterparty_group", opts)
        self.assertEqual(ak_fields["all_allowed"].get("fieldtype"), "Check")

    def test_access_profile_factory_desk_permissions(self):
        make_access_profile = self._require_factory()
        profile = make_access_profile(profile_name="ADM-002 test profile", roles=[{"role": "Менеджер з продажу"}], access_kinds=[{"access_kind": "organization", "all_allowed": 1}])
        self.assertEqual(profile.profile_name, "ADM-002 test profile")
        import frappe
        self.assertTrue(frappe.db.exists("Access Profile", profile.name))
        platform = importlib.import_module("beeone_app.administration.platform")
        self.assertIn("Access Profile", desk_names(platform.DESK["administration"]))
        translations = self._translations()
        self.assertTrue(translations.get("Access Profile"))
        self.assertTrue(translations.get("Profile Name") or translations.get("profile_name"))
