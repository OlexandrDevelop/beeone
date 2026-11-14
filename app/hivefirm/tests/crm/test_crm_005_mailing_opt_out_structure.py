# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Specification tests for CRM-005: Регістр відмови від розсилок — структура: DocType Mailing Opt Out.

Acceptance criteria:
- AC1: DocType Mailing Opt Out (channel_value, channel_type select email/sms, counterparty dynamic link, opt_out_date date) відповідає специфікації.
- AC2: Реалізовано фабрику make_mailing_opt_out у hivefirm/tests/factories/crm.py, реєстрацію в platform.py та переклади в uk.csv.
- AC3: Усі тести test_crm_005_mailing_opt_out_structure.py проходять (кожен ≤ 20 с).
- AC4: Незалежне рев’ю та повний dev/test-all.sh успішні; немає відкритих блокувальних зауважень.
"""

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
        from frappe.tests.utils import FrappeTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass


class TestCrm005MailingOptOutStructure(HiveFirmTestCase):
    """Specification tests for DocType Mailing Opt Out and factory (CRM-005)."""

    def _get_app_root(self) -> Path:
        return Path(__file__).resolve().parent.parent.parent

    def _get_doctype_json_path(self) -> Path:
        return (
            self._get_app_root()
            / "crm"
            / "doctype"
            / "mailing_opt_out"
            / "mailing_opt_out.json"
        )

    def _require_doctype_json(self) -> dict:
        json_path = self._get_doctype_json_path()
        if not json_path.is_file():
            self.fail(f"DocType 'Mailing Opt Out' JSON file is missing: {json_path}")
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _require_controller_class(self):
        try:
            mod = importlib.import_module(
                "hivefirm.crm.doctype.mailing_opt_out.mailing_opt_out"
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(
                f"MailingOptOut controller module is not implemented yet: {exc}"
            )
        cls = getattr(mod, "MailingOptOut", None)
        if cls is None:
            self.fail(
                "Class 'MailingOptOut' not found in hivefirm.crm.doctype.mailing_opt_out.mailing_opt_out"
            )
        return cls

    def _require_factory(self):
        try:
            mod = importlib.import_module("hivefirm.tests.factories.crm")
        except (ImportError, ModuleNotFoundError) as exc:
            try:
                from unittest.mock import MagicMock
                sys.modules.setdefault("frappe", MagicMock())
                mod = importlib.import_module("hivefirm.tests.factories.crm")
            except Exception:
                self.fail(f"CRM test factories module is not importable: {exc}")
        fn = getattr(mod, "make_mailing_opt_out", None)
        if fn is None or not callable(fn):
            self.fail(
                "Factory 'make_mailing_opt_out' is not implemented in hivefirm.tests.factories.crm"
            )
        return fn

    def _require_platform_desk(self) -> dict:
        try:
            mod = importlib.import_module("hivefirm.crm.platform")
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"hivefirm.crm.platform is not importable: {exc}")
        desk = getattr(mod, "DESK", None)
        if desk is None or not isinstance(desk, dict):
            self.fail("DESK dictionary is missing or empty in hivefirm.crm.platform")
        return desk

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = self._get_app_root() / "crm" / "translations" / "uk.csv"
        if not csv_path.is_file():
            self.fail(f"Translations file missing: {csv_path}")
        translations: dict[str, str] = {}
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    # -------------------------------------------------------------------------
    # 1. test_opt_out_fields (Специфікація CRM-005, AC1)
    # -------------------------------------------------------------------------
    def test_opt_out_fields(self):
        """DocType Mailing Opt Out defines channel_value, channel_type, counterparty, opt_out_date."""
        data = self._require_doctype_json()

        self.assertEqual(data.get("name"), "Mailing Opt Out")
        self.assertEqual(str(data.get("module", "")).strip().lower(), "crm")
        self.assertFalse(bool(data.get("is_submittable")))

        fields = {
            f.get("fieldname"): f
            for f in data.get("fields", [])
            if f.get("fieldname")
        }

        # 1. channel_value: Data(100, reqd=1)
        self.assertIn("channel_value", fields, "Field 'channel_value' must be defined")
        f_val = fields["channel_value"]
        self.assertEqual(f_val.get("fieldtype"), "Data", "channel_value must be Data")
        self.assertEqual(int(f_val.get("length") or 0), 100, "channel_value length must be 100")
        self.assertTrue(bool(f_val.get("reqd")), "channel_value must be mandatory (reqd = 1)")

        # 2. channel_type: Select (email, sms)
        self.assertIn("channel_type", fields, "Field 'channel_type' must be defined")
        f_type = fields["channel_type"]
        self.assertEqual(f_type.get("fieldtype"), "Select", "channel_type must be Select")
        options = [
            opt.strip()
            for opt in (f_type.get("options") or "").splitlines()
            if opt.strip()
        ]
        self.assertIn("email", options, "channel_type must contain 'email' option")
        self.assertIn("sms", options, "channel_type must contain 'sms' option")

        # 3. counterparty: Dynamic Link
        self.assertIn("counterparty", fields, "Field 'counterparty' must be defined")
        f_cp = fields["counterparty"]
        self.assertEqual(
            f_cp.get("fieldtype"),
            "Dynamic Link",
            "counterparty must be Dynamic Link",
        )

        # 4. opt_out_date: Date
        self.assertIn("opt_out_date", fields, "Field 'opt_out_date' must be defined")
        f_date = fields["opt_out_date"]
        self.assertEqual(f_date.get("fieldtype"), "Date", "opt_out_date must be Date")

    # -------------------------------------------------------------------------
    # 2. test_factory_opt_out (Специфікація CRM-005, AC2)
    # -------------------------------------------------------------------------
    def test_factory_opt_out(self):
        """make_mailing_opt_out(**values) creates a Mailing Opt Out record with supplied values."""
        make_mailing_opt_out = self._require_factory()

        def _get(obj, key):
            if isinstance(obj, dict):
                return obj.get(key)
            if hasattr(obj, "get"):
                v = obj.get(key)
                if v is not None:
                    return v
            return getattr(obj, key, None)

        # 1. Default creation
        doc1 = make_mailing_opt_out()
        self.assertIsNotNone(doc1, "make_mailing_opt_out() returned None")
        self.assertEqual(_get(doc1, "doctype"), "Mailing Opt Out")
        self.assertTrue(bool(_get(doc1, "channel_value")), "doc1 must have channel_value")

        # 2. Consecutive calls produce unique default values
        doc2 = make_mailing_opt_out()
        self.assertIsNotNone(doc2, "second make_mailing_opt_out() returned None")
        self.assertNotEqual(
            _get(doc1, "channel_value"),
            _get(doc2, "channel_value"),
            "Consecutive factory calls must produce unique channel_value by default",
        )

        # 3. Custom attributes
        custom_val = "optout_client@example.com"
        doc3 = make_mailing_opt_out(
            channel_value=custom_val,
            channel_type="email",
            opt_out_date="2026-11-14",
        )
        self.assertEqual(_get(doc3, "doctype"), "Mailing Opt Out")
        self.assertEqual(_get(doc3, "channel_value"), custom_val)
        self.assertEqual(_get(doc3, "channel_type"), "email")
        self.assertEqual(str(_get(doc3, "opt_out_date")), "2026-11-14")

    # -------------------------------------------------------------------------
    # 3. test_desk_registration (AC2, platform.py)
    # -------------------------------------------------------------------------
    def test_desk_registration(self):
        """Mailing Opt Out is registered in DESK['crm'] in hivefirm/crm/platform.py."""
        desk = self._require_platform_desk()
        self.assertIn(
            "crm",
            desk,
            f"'crm' section must be in DESK in hivefirm/crm/platform.py. Found: {list(desk.keys())}",
        )
        crm_items = desk["crm"]
        if isinstance(crm_items, dict):
            items = crm_items.get("commands", crm_items.get("items", []))
        elif isinstance(crm_items, (list, tuple)):
            items = crm_items
        else:
            self.fail(f"Unexpected DESK['crm'] structure type: {type(crm_items)}")

        str_items = [
            item if isinstance(item, str) else item.get("target", "")
            for item in items
        ]
        self.assertIn(
            "Mailing Opt Out",
            str_items,
            f"'Mailing Opt Out' not found in DESK['crm']: {str_items}",
        )

    # -------------------------------------------------------------------------
    # 4. test_translations (AC2, translations/uk.csv)
    # -------------------------------------------------------------------------
    def test_translations(self):
        """Translations for Mailing Opt Out and its fields are defined in uk.csv."""
        translations = self._load_uk_translations()

        self.assertTrue(
            "Mailing Opt Out" in translations or "mailing_opt_out" in translations,
            "'Mailing Opt Out' must be translated in hivefirm/crm/translations/uk.csv",
        )

        expected_terms = [
            ("Channel Value", "channel_value"),
            ("Channel Type", "channel_type"),
            ("Opt Out Date", "opt_out_date"),
        ]
        missing = []
        for label, fieldname in expected_terms:
            if label not in translations and fieldname not in translations:
                missing.append(f"{label} ({fieldname})")

        self.assertEqual(
            missing,
            [],
            f"Missing field translations in hivefirm/crm/translations/uk.csv: {missing}",
        )

    # -------------------------------------------------------------------------
    # 5. test_controller_and_validation (AC1)
    # -------------------------------------------------------------------------
    def test_controller_and_validation(self):
        """MailingOptOut controller enforces required channel_value."""
        controller_cls = self._require_controller_class()

        # Document without channel_value must fail validation
        doc_no_val = controller_cls(
            {
                "doctype": "Mailing Opt Out",
                "channel_type": "email",
                "opt_out_date": "2026-11-14",
            }
        )
        with self.assertRaises(
            Exception,
            msg="MailingOptOut.validate() must reject document without channel_value",
        ):
            doc_no_val.validate()

        # Document with channel_value must pass validation
        doc_valid = controller_cls(
            {
                "doctype": "Mailing Opt Out",
                "channel_value": "user@example.com",
                "channel_type": "email",
                "opt_out_date": "2026-11-14",
            }
        )
        try:
            doc_valid.validate()
        except Exception as exc:
            self.fail(f"MailingOptOut.validate() raised unexpected exception on valid doc: {exc}")

    # -------------------------------------------------------------------------
    # 6. test_roles_permissions (AC1, docs/crm/регістр-відмови-від-розсилок.md)
    # -------------------------------------------------------------------------
    def test_roles_permissions(self):
        """Mailing Opt Out permissions define admin/manager access and restrict deletion."""
        data = self._require_doctype_json()
        permissions = data.get("permissions", [])
        self.assertTrue(bool(permissions), "Permissions must be configured in DocType JSON")

        perms_by_role = {p.get("role"): p for p in permissions if p.get("role")}

        admin_roles = {"Адміністратор", "Administrator", "System Manager", "Керівник"}
        has_admin_role = any(r in perms_by_role for r in admin_roles)
        self.assertTrue(
            has_admin_role,
            f"At least one admin/lead role {admin_roles} must have permissions. Found: {list(perms_by_role.keys())}",
        )

        has_write_role = any(bool(p.get("write")) and bool(p.get("create")) for p in permissions)
        self.assertTrue(has_write_role, "At least one role must have write and create permissions")

        sales_roles = {"Менеджер з продажу", "Sales User", "Sales Manager"}
        for sr in sales_roles:
            if sr in perms_by_role:
                p = perms_by_role[sr]
                self.assertTrue(bool(p.get("read")), f"{sr} must have read permission")
                self.assertFalse(
                    bool(p.get("delete")),
                    f"{sr} must NOT have delete permission (delete is restricted to lead/admin)",
                )


if __name__ == "__main__":
    unittest.main()

