# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path

import frappe
from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.tests.base import HiveFirmTestCase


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
        """DocType Management Account has fields code, title, is_group, parent_account, account_type, off_balance, currency_tracking, quantity_tracking, comment, deletion_mark, lft, rgt, old_parent."""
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

        expected_fields = {
            "code": {"fieldtype": "Data", "length": 10, "reqd": 1, "unique": 1},
            "title": {"fieldtype": "Data", "length": 100, "reqd": 1},
            "is_group": {"fieldtype": "Check"},
            "parent_account": {"fieldtype": "Link", "options": "Management Account"},
            "account_type": {"fieldtype": "Select", "reqd": 1},
            "off_balance": {"fieldtype": "Check"},
            "currency_tracking": {"fieldtype": "Check"},
            "quantity_tracking": {"fieldtype": "Check"},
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
                        f"Field '{fieldname}' fieldtype must be one of {expected_type}",
                    )
                else:
                    self.assertEqual(
                        actual.get("fieldtype"),
                        expected_type,
                        f"Field '{fieldname}' fieldtype mismatch",
                    )

                if "length" in expected:
                    self.assertEqual(
                        int(actual.get("length") or 0),
                        expected["length"],
                        f"Field '{fieldname}' length mismatch",
                    )
                if "reqd" in expected:
                    self.assertTrue(
                        bool(actual.get("reqd")),
                        f"Field '{fieldname}' must be required",
                    )
                if "unique" in expected:
                    self.assertTrue(
                        bool(actual.get("unique")),
                        f"Field '{fieldname}' must be unique",
                    )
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
        for opt in ("active", "passive", "active_passive"):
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

        if frappe and hasattr(frappe, "db") and frappe.db and frappe.db.exists("DocType", "Management Account"):
            parent = frappe.get_doc({
                "doctype": "Management Account",
                "code": "G10",
                "title": "Грошові кошти (група)",
                "is_group": 1,
                "account_type": "active",
            }).insert(ignore_permissions=True)

            child = frappe.get_doc({
                "doctype": "Management Account",
                "code": "G10.1",
                "title": "Каса в гривні",
                "is_group": 0,
                "parent_account": parent.name,
                "account_type": "active",
            }).insert(ignore_permissions=True)

            self.assertEqual(child.parent_account, parent.name)
            self.assertEqual(int(parent.is_group or 0), 1)
            self.assertEqual(int(child.is_group or 0), 0)

    def test_subconto_table(self):
        """Management Account Subconto child table allows assigning analytic kinds."""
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
        self.assertIn(
            "subconto_kind",
            child_fields,
            "Field 'subconto_kind' missing from Management Account Subconto",
        )
        self.assertEqual(child_fields["subconto_kind"].get("fieldtype"), "Link")
        self.assertEqual(child_fields["subconto_kind"].get("options"), "Subconto Kind")
        self.assertTrue(
            bool(child_fields["subconto_kind"].get("reqd")),
            "Field 'subconto_kind' must be required",
        )

        if frappe and hasattr(frappe, "db") and frappe.db and frappe.db.exists("DocType", "Management Account"):
            subconto_kind_name = frappe.db.get_value("Subconto Kind", {}, "name")
            if not subconto_kind_name:
                from hivefirm.tests.factories.ledger import make_subconto_kind
                subconto_kind_name = make_subconto_kind().name

            acc = frappe.get_doc({
                "doctype": "Management Account",
                "code": "S20.1",
                "title": "Рахунок з субконто",
                "is_group": 0,
                "account_type": "active",
                "subconto": [{"subconto_kind": subconto_kind_name}],
            }).insert(ignore_permissions=True)

            self.assertEqual(len(acc.subconto), 1)
            self.assertEqual(acc.subconto[0].subconto_kind, subconto_kind_name)

    def test_subconto_controller(self):
        """ManagementAccountSubconto child table controller exists and inherits from Document."""
        try:
            mod = importlib.import_module(
                "hivefirm.finance.doctype.management_account_subconto.management_account_subconto"
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(
                f"ManagementAccountSubconto controller module is missing (required by Frappe DocType sync and bench migrate): {exc}"
            )

        cls = getattr(mod, "ManagementAccountSubconto", None)
        self.assertIsNotNone(
            cls,
            "Class ManagementAccountSubconto not found in hivefirm.finance.doctype.management_account_subconto.management_account_subconto",
        )
        from frappe.model.document import Document

        self.assertTrue(
            issubclass(cls, Document),
            "ManagementAccountSubconto must inherit from frappe.model.document.Document",
        )

    def test_factory_make_account(self):
        """Factory make_management_account returns valid Management Account documents with defaults and overrides."""
        try:
            finance_factories = importlib.import_module("hivefirm.tests.factories.finance")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Factory module hivefirm.tests.factories.finance is missing: {exc}")

        factory = getattr(finance_factories, "make_management_account", None)
        self.assertTrue(
            callable(factory),
            "Factory make_management_account is missing from hivefirm.tests.factories.finance",
        )

        doc1 = factory()
        doc2 = factory()
        self.assertTrue(doc1.name, "Factory returned doc without name")
        self.assertTrue(doc2.name, "Factory returned doc without name")
        self.assertEqual(doc1.doctype, "Management Account")
        self.assertEqual(doc2.doctype, "Management Account")
        self.assertNotEqual(doc1.code, doc2.code, "Factory must generate unique codes")
        self.assertNotEqual(doc1.title, doc2.title, "Factory must generate unique titles")

        custom = factory(code="99.9", title="Custom Account", account_type="passive", is_group=1)
        self.assertEqual(custom.code, "99.9")
        self.assertEqual(custom.title, "Custom Account")
        self.assertEqual(custom.account_type, "passive")
        self.assertEqual(int(custom.is_group or 0), 1)

        if frappe and hasattr(frappe, "db") and frappe.db:
            self.assertTrue(frappe.db.exists("Management Account", doc1.name))

    def test_base_class(self):
        """ManagementAccount controller inherits from HiveFirmCatalog."""
        try:
            mod = importlib.import_module(
                "hivefirm.finance.doctype.management_account.management_account"
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"ManagementAccount controller module is missing: {exc}")

        cls = getattr(mod, "ManagementAccount", None)
        self.assertIsNotNone(cls, "ManagementAccount controller class is missing")
        self.assertTrue(
            issubclass(cls, HiveFirmCatalog),
            "ManagementAccount must inherit from HiveFirmCatalog",
        )

    def test_permissions_accountant_and_leader(self):
        """Бухгалтер-обліковець and Керівник have full access (create, write, read)."""
        meta = self._load_doctype()
        permissions = {
            perm.get("role"): perm for perm in meta.get("permissions", []) if "role" in perm
        }
        for role in ("Бухгалтер-обліковець", "Керівник"):
            self.assertIn(role, permissions, f"Role '{role}' is missing from permissions")
            self.assertTrue(
                permissions[role].get("read"),
                f"Role '{role}' must have read permission",
            )
            self.assertTrue(
                permissions[role].get("write"),
                f"Role '{role}' must have write permission",
            )
            self.assertTrue(
                permissions[role].get("create"),
                f"Role '{role}' must have create permission",
            )

        self.assertIn("Адміністратор", permissions)
        self.assertTrue(permissions["Адміністратор"].get("read"))
        self.assertTrue(permissions["Адміністратор"].get("write"))
        self.assertTrue(permissions["Адміністратор"].get("create"))

        if frappe and hasattr(frappe, "db") and frappe.db and frappe.db.exists("DocType", "Management Account"):
            with self.as_user(["Бухгалтер-обліковець"]):
                doc = frappe.get_doc({
                    "doctype": "Management Account",
                    "code": "B01",
                    "title": "Accountant Test Account",
                    "account_type": "active",
                }).insert()
                doc.title = "Accountant Test Account Updated"
                doc.save()
                self.assertEqual(doc.title, "Accountant Test Account Updated")

            with self.as_user(["Керівник"]):
                doc = frappe.get_doc({
                    "doctype": "Management Account",
                    "code": "K01",
                    "title": "Leader Test Account",
                    "account_type": "active",
                }).insert()
                doc.title = "Leader Test Account Updated"
                doc.save()
                self.assertEqual(doc.title, "Leader Test Account Updated")

    def test_permissions_other_roles_read_only(self):
        """Other roles have read-only access to Management Account."""
        meta = self._load_doctype()
        permissions = {
            perm.get("role"): perm for perm in meta.get("permissions", []) if "role" in perm
        }
        other_roles = [
            role for role in permissions if role not in {"Бухгалтер-обліковець", "Керівник", "Адміністратор"}
        ]
        self.assertTrue(other_roles, "Expected at least one non-privileged role in permissions")
        for role in other_roles:
            self.assertTrue(
                permissions[role].get("read"),
                f"Role '{role}' must have read permission",
            )
            self.assertFalse(
                permissions[role].get("write"),
                f"Role '{role}' must not have write permission",
            )
            self.assertFalse(
                permissions[role].get("create"),
                f"Role '{role}' must not have create permission",
            )

        if frappe and hasattr(frappe, "db") and frappe.db and frappe.db.exists("DocType", "Management Account"):
            with self.as_user(["Менеджер з продажу"]):
                self.assertTrue(frappe.has_permission("Management Account", "read"))
                with self.assertRaises((frappe.PermissionError, PermissionError)):
                    frappe.get_doc({
                        "doctype": "Management Account",
                        "code": "FORBID",
                        "title": "Forbidden Account",
                        "account_type": "active",
                    }).insert()

    def test_platform_desk_registration(self):
        """Management Account is registered in platform.DESK['Фінанси']."""
        try:
            platform = importlib.import_module("hivefirm.finance.platform")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"hivefirm.finance.platform is missing: {exc}")

        self.assertTrue(hasattr(platform, "DESK"), "DESK dictionary missing in platform.py")
        self.assertIn("Фінанси", platform.DESK, "'Фінанси' section missing in platform.DESK")
        self.assertIn(
            "Management Account",
            platform.DESK["Фінанси"],
            "'Management Account' not registered in platform.DESK['Фінанси']",
        )

    def test_translations(self):
        """Ukrainian translations for Management Account and Management Account Subconto are present in uk.csv."""
        trans_path = self._app_root() / "finance" / "translations" / "uk.csv"
        self.assertTrue(trans_path.is_file(), f"Translations file missing: {trans_path}")
        with trans_path.open("r", encoding="utf-8") as f:
            reader = csv.reader(f)
            translations = {row[0]: row[1] for row in reader if len(row) >= 2}

        self.assertIn(
            "Management Account",
            translations,
            "Ukrainian translation for 'Management Account' is missing in uk.csv",
        )
        self.assertIn(
            "Management Account Subconto",
            translations,
            "Ukrainian translation for 'Management Account Subconto' is missing in uk.csv",
        )
