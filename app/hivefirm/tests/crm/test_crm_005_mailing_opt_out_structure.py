# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Specification tests for CRM-005: Регістр відмови від розсилок — структура: DocType Mailing Opt Out.
Source of truth: docs/crm/регістр-відмови-від-розсилок.md

Acceptance criteria:
- AC1: DocType Mailing Opt Out (channel, address, opted_out_at, source, mailing, comment) відповідає специфікації.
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
    # 1. test_opt_out_fields (docs/crm/регістр-відмови-від-розсилок.md)
    # -------------------------------------------------------------------------
    def test_opt_out_fields(self):
        """DocType Mailing Opt Out defines channel, address, opted_out_at, source, mailing, comment."""
        data = self._require_doctype_json()

        self.assertEqual(data.get("name"), "Mailing Opt Out")
        self.assertEqual(str(data.get("module", "")).strip().lower(), "crm")
        self.assertFalse(bool(data.get("is_submittable")))

        fields = {
            f.get("fieldname"): f
            for f in data.get("fields", [])
            if f.get("fieldname")
        }

        # 1. channel: Select (email, sms, viber), reqd=1
        self.assertIn("channel", fields, "Field 'channel' must be defined")
        f_chan = fields["channel"]
        self.assertEqual(f_chan.get("fieldtype"), "Select", "channel must be Select")
        self.assertTrue(bool(f_chan.get("reqd")), "channel must be mandatory (reqd = 1)")
        chan_opts = [
            opt.strip()
            for opt in (f_chan.get("options") or "").splitlines()
            if opt.strip()
        ]
        self.assertIn("email", chan_opts, "channel must contain 'email' option")
        self.assertIn("sms", chan_opts, "channel must contain 'sms' option")
        self.assertIn("viber", chan_opts, "channel must contain 'viber' option")

        # 2. address: Data(250), reqd=1
        self.assertIn("address", fields, "Field 'address' must be defined")
        f_addr = fields["address"]
        self.assertEqual(f_addr.get("fieldtype"), "Data", "address must be Data")
        self.assertEqual(int(f_addr.get("length") or 0), 250, "address length must be 250")
        self.assertTrue(bool(f_addr.get("reqd")), "address must be mandatory (reqd = 1)")

        # 3. opted_out_at: Datetime, reqd=1
        self.assertIn("opted_out_at", fields, "Field 'opted_out_at' must be defined")
        f_dt = fields["opted_out_at"]
        self.assertEqual(f_dt.get("fieldtype"), "Datetime", "opted_out_at must be Datetime")
        self.assertTrue(bool(f_dt.get("reqd")), "opted_out_at must be mandatory (reqd = 1)")

        # 4. source: Select (unsubscribe_link, stop_reply, manual), reqd=1, default=manual
        self.assertIn("source", fields, "Field 'source' must be defined")
        f_src = fields["source"]
        self.assertEqual(f_src.get("fieldtype"), "Select", "source must be Select")
        self.assertTrue(bool(f_src.get("reqd")), "source must be mandatory (reqd = 1)")
        self.assertEqual(f_src.get("default"), "manual", "source default must be 'manual'")
        src_opts = [
            opt.strip()
            for opt in (f_src.get("options") or "").splitlines()
            if opt.strip()
        ]
        self.assertIn("unsubscribe_link", src_opts)
        self.assertIn("stop_reply", src_opts)
        self.assertIn("manual", src_opts)

        # 5. mailing: Link (Mailing)
        self.assertIn("mailing", fields, "Field 'mailing' must be defined")
        f_mail = fields["mailing"]
        self.assertEqual(f_mail.get("fieldtype"), "Link", "mailing must be Link")
        self.assertEqual(f_mail.get("options"), "Mailing", "mailing options must be 'Mailing'")

        # 6. comment: Data(250)
        self.assertIn("comment", fields, "Field 'comment' must be defined")
        f_comm = fields["comment"]
        self.assertEqual(f_comm.get("fieldtype"), "Data", "comment must be Data")
        self.assertEqual(int(f_comm.get("length") or 0), 250, "comment length must be 250")

        # Title and search fields
        self.assertEqual(data.get("title_field"), "address")
        self.assertIn("address", data.get("search_fields", ""))

    # -------------------------------------------------------------------------
    # 2. test_factory_opt_out (CRM-005)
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
        self.assertTrue(bool(_get(doc1, "address")), "doc1 must have address")
        self.assertEqual(_get(doc1, "channel"), "email")

        # 2. Consecutive calls produce unique default addresses
        doc2 = make_mailing_opt_out()
        self.assertIsNotNone(doc2, "second make_mailing_opt_out() returned None")
        self.assertNotEqual(
            _get(doc1, "address"),
            _get(doc2, "address"),
            "Consecutive factory calls must produce unique address by default",
        )

        # 3. Custom attributes
        custom_addr = "optout_client@example.com"
        doc3 = make_mailing_opt_out(
            channel="email",
            address=custom_addr,
            opted_out_at="2026-11-14 12:00:00",
            source="manual",
            comment="Unsubscribed upon request",
        )
        self.assertEqual(_get(doc3, "doctype"), "Mailing Opt Out")
        self.assertEqual(_get(doc3, "address"), custom_addr)
        self.assertEqual(_get(doc3, "channel"), "email")
        self.assertEqual(str(_get(doc3, "opted_out_at")), "2026-11-14 12:00:00")
        self.assertEqual(_get(doc3, "source"), "manual")
        self.assertEqual(_get(doc3, "comment"), "Unsubscribed upon request")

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
            ("Channel", "channel"),
            ("Address", "address"),
            ("Opted Out At", "opted_out_at"),
            ("Source", "source"),
            ("Mailing", "mailing"),
            ("Comment", "comment"),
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
    # 5. test_controller_and_validation (docs/crm/регістр-відмови-від-розсилок.md)
    # -------------------------------------------------------------------------
    def test_controller_and_validation(self):
        """MailingOptOut controller enforces required fields and normalization."""
        controller_cls = self._require_controller_class()

        # Document without address must fail validation
        doc_no_val = controller_cls(
            {
                "doctype": "Mailing Opt Out",
                "channel": "email",
                "opted_out_at": "2026-11-14 12:00:00",
                "source": "manual",
            }
        )
        with self.assertRaises(
            Exception,
            msg="MailingOptOut.validate() must reject document without address",
        ):
            doc_no_val.validate()

        # Document without channel must fail validation
        doc_no_chan = controller_cls(
            {
                "doctype": "Mailing Opt Out",
                "address": "test@example.com",
                "opted_out_at": "2026-11-14 12:00:00",
                "source": "manual",
            }
        )
        with self.assertRaises(
            Exception,
            msg="MailingOptOut.validate() must reject document without channel",
        ):
            doc_no_chan.validate()

        # Document with valid fields normalizes address
        doc_valid = controller_cls(
            {
                "doctype": "Mailing Opt Out",
                "channel": "email",
                "address": " USER@Example.COM ",
                "opted_out_at": "2026-11-14 12:00:00",
                "source": "manual",
            }
        )
        try:
            doc_valid.validate()
        except Exception as exc:
            self.fail(f"MailingOptOut.validate() raised unexpected exception on valid doc: {exc}")
        self.assertEqual(doc_valid.address, "user@example.com")

    # -------------------------------------------------------------------------
    # 6. test_roles_permissions (docs/crm/регістр-відмови-від-розсилок.md)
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
