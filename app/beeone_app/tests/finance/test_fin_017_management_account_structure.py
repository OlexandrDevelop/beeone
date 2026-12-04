# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None

from beeone_app.tests.base import HiveFirmTestCase


class TestFin017ManagementAccountStructure(HiveFirmTestCase):
    """Structure, permission, and factory contracts for FIN-017: Management Account and Subconto."""

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_path(self) -> Path:
        return (
            self._app_root()
            / "finance"
            / "doctype"
            / "management_account"
            / "management_account.json"
        )

    def _load_doctype(self) -> dict:
        path = self._doctype_path()
        self.assertTrue(
            path.is_file(),
            f"DocType 'Management Account' JSON definition is missing at {path}",
        )
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def _subconto_doctype_path(self) -> Path:
        return (
            self._app_root()
            / "finance"
            / "doctype"
            / "management_account_subconto"
            / "management_account_subconto.json"
        )

    def _load_subconto_doctype(self) -> dict:
        path = self._subconto_doctype_path()
        self.assertTrue(
            path.is_file(),
            f"DocType 'Management Account Subconto' JSON definition is missing at {path}",
        )
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def test_account_doctype_fields(self):
        """DocType Management Account has exact fields matching docs/фінанси/управлінський-план-рахунків.md."""
        meta = self._load_doctype()
        self.assertEqual(meta.get("name"), "Management Account")
        self.assertEqual(str(meta.get("module")).strip().lower(), "finance")
        self.assertEqual(meta.get("title_field"), "title")

        search_fields = [
            f.strip() for f in (meta.get("search_fields") or "").split(",") if f.strip()
        ]
        self.assertIn("code", search_fields, "search_fields must include 'code'")
        self.assertIn("title", search_fields, "search_fields must include 'title'")

        fields = {f.get("fieldname"): f for f in meta.get("fields", []) if f.get("fieldname")}

        self.assertNotIn("currency_tracking", fields, "Surrogate 'currency_tracking' must not exist; use 'currency_accounting'")
        self.assertNotIn("quantity_tracking", fields, "Surrogate 'quantity_tracking' must not exist; use 'quantity_accounting'")

        expected_fields = {
            "code": {"fieldtype": "Data", "length": 10, "reqd": 1, "unique": 1},
            "title": {"fieldtype": "Data", "length": 100, "reqd": 1},
            "is_group": {"fieldtype": "Check"},
            "parent_account": {"fieldtype": "Link", "options": "Management Account"},
            "account_type": {"fieldtype": "Select", "reqd": 1},
            "off_balance": {"fieldtype": "Check"},
            "currency_accounting": {"fieldtype": "Check"},
            "quantity_accounting": {"fieldtype": "Check"},
            "predefined_id": {"fieldtype": "Data"},
            "comment": {"fieldtype": ("Text", "Small Text", "Long Text")},
            "deletion_mark": {"fieldtype": "Check"},
            "lft": {"fieldtype": "Int"},
            "rgt": {"fieldtype": "Int"},
            "old_parent": {"fieldtype": "Link", "options": "Management Account"},
            "subconto": {"fieldtype": "Table", "options": "Management Account Subconto"},
        }

        for fieldname, expected in expected_fields.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(
                    fieldname,
                    fields,
                    f"Field '{fieldname}' is missing from Management Account",
                )
                actual = fields[fieldname]
                expected_type = expected["fieldtype"]
                if isinstance(expected_type, tuple):
                    self.assertIn(
                        actual.get("fieldtype"),
                        expected_type,
                    )
                else:
                    self.assertEqual(
                        actual.get("fieldtype"),
                        expected_type,
                        f"Field '{fieldname}' has wrong type",
                    )
                if expected.get("reqd"):
                    self.assertTrue(bool(actual.get("reqd")), f"Field '{fieldname}' must be required")
                if expected.get("unique"):
                    self.assertTrue(bool(actual.get("unique")), f"Field '{fieldname}' must be unique")
                if "options" in expected:
                    self.assertEqual(
                        actual.get("options"),
                        expected["options"],
                        f"Field '{fieldname}' options mismatch",
                    )

        account_type_options = [
            opt.strip()
            for opt in str(fields["account_type"].get("options", "")).splitlines()
            if opt.strip()
        ]
        for opt in ("active", "passive", "active_passive", "result"):
            self.assertIn(
                opt,
                account_type_options,
                f"account_type options must include '{opt}'",
            )

    def test_is_tree_hierarchy(self):
        """Management Account supports hierarchy with is_tree = 1, parent_account, and nested set columns."""
        meta = self._load_doctype()
        self.assertTrue(
            bool(meta.get("is_tree")),
            "Management Account must have is_tree = 1",
        )
        self.assertEqual(
            meta.get("nsm_parent_field"),
            "parent_account",
            "nsm_parent_field must be 'parent_account'",
        )

        fields = {f.get("fieldname"): f for f in meta.get("fields", []) if f.get("fieldname")}
        for nsm_field in ("lft", "rgt", "old_parent"):
            self.assertIn(
                nsm_field,
                fields,
                f"Nested set field '{nsm_field}' must be defined in fields",
            )

    def test_subconto_table(self):
        """Management Account Subconto child table has reference_doctype, is_dynamic, turnover_only."""
        meta = self._load_doctype()
        fields = {f.get("fieldname"): f for f in meta.get("fields", []) if f.get("fieldname")}
        self.assertIn("subconto", fields, "Field 'subconto' missing from Management Account")
        self.assertEqual(fields["subconto"].get("fieldtype"), "Table")
        self.assertEqual(
            fields["subconto"].get("options"),
            "Management Account Subconto",
        )

        child_meta = self._load_subconto_doctype()
        self.assertEqual(child_meta.get("name"), "Management Account Subconto")
        self.assertEqual(str(child_meta.get("module")).strip().lower(), "finance")
        self.assertTrue(bool(child_meta.get("istable")), "Management Account Subconto must have istable = 1")

        child_fields = {
            f.get("fieldname"): f for f in child_meta.get("fields", []) if f.get("fieldname")
        }

        self.assertNotIn("subconto_kind", child_fields, "Field 'subconto_kind' must not exist on Management Account Subconto")
        self.assertIn("reference_doctype", child_fields)
        self.assertIn("is_dynamic", child_fields)
        self.assertIn("turnover_only", child_fields)

        self.assertEqual(child_fields["reference_doctype"].get("fieldtype"), "Link")
        self.assertEqual(child_fields["reference_doctype"].get("options"), "DocType")
        self.assertEqual(child_fields["is_dynamic"].get("fieldtype"), "Check")
        self.assertEqual(child_fields["turnover_only"].get("fieldtype"), "Check")

    def test_factory_make_account(self):
        """make_management_account creates a valid account with correct fields."""
        from beeone_app.tests.factories.finance import make_management_account
        account = make_management_account(
            code="99.9",
            title="Тестовий рахунок",
            account_type="active",
            currency_accounting=1,
            quantity_accounting=0,
        )
        self.assertIsNotNone(account)
        val = lambda name: getattr(account, name, None) if not isinstance(account, dict) else account.get(name)
        self.assertEqual(val("code"), "99.9")
        self.assertEqual(val("title"), "Тестовий рахунок")
        self.assertEqual(val("currency_accounting"), 1)
        self.assertEqual(val("quantity_accounting"), 0)
