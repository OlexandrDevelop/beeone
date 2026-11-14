# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path
import unittest

import frappe
from hivefirm.tests.base import HiveFirmTestCase


class TestNom014VatRateStructure(HiveFirmTestCase):
    """Червоні тести для NOM-014: Ставки ПДВ — структура: довідник VAT Rate."""

    module = "Products"

    def _doctype_json_path(self) -> Path:
        return (
            Path(__file__).resolve().parents[2]
            / "products"
            / "doctype"
            / "vat_rate"
            / "vat_rate.json"
        )

    def _doctype_json(self) -> dict:
        path = self._doctype_json_path()
        self.assertTrue(
            path.is_file(),
            f"DocType 'VAT Rate' JSON file is missing at {path}",
        )
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _require_controller_class(self):
        try:
            mod = importlib.import_module(
                "hivefirm.products.doctype.vat_rate.vat_rate"
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"VATRate controller module is missing: {exc}")

        cls = getattr(mod, "VATRate", getattr(mod, "VatRate", None))
        self.assertIsNotNone(
            cls,
            "Class VATRate (or VatRate) not found in hivefirm.products.doctype.vat_rate.vat_rate",
        )
        return cls

    def _make_vat_rate(self, *args, **kwargs):
        try:
            from hivefirm.tests.factories.products import make_vat_rate
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_vat_rate is missing: {exc}")
        return make_vat_rate(*args, **kwargs)

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = Path(__file__).resolve().parents[2] / "products" / "translations" / "uk.csv"
        self.assertTrue(csv_path.is_file(), f"Translations file is missing at {csv_path}")
        translations = {}
        with csv_path.open(encoding="utf-8") as stream:
            reader = csv.reader(stream)
            for row in reader:
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    def test_vat_rate_fields(self):
        """DocType VAT Rate має назву (50), відсоток (Float), ознаки звільнення від ПДВ та позначку видалення."""
        data = self._doctype_json()

        self.assertEqual(data.get("name"), "VAT Rate", "DocType name must be 'VAT Rate'")
        self.assertEqual(
            str(data.get("module")).strip().lower(),
            "products",
            "DocType module must be 'Products'",
        )
        self.assertFalse(
            bool(data.get("is_submittable")),
            "DocType 'VAT Rate' must not be submittable",
        )
        self.assertFalse(
            bool(data.get("is_tree")),
            "DocType 'VAT Rate' must not be a tree/hierarchical",
        )

        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}

        expected_fields = [
            ("title", "Data", 50, 1),
            ("rate", "Float", None, 1),
            ("is_vat_free", "Check", None, 0),
            ("not_subject_to_vat", "Check", None, 0),
            ("deletion_mark", "Check", None, 0),
        ]

        for fieldname, fieldtype, length, reqd in expected_fields:
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields, f"Field '{fieldname}' must be defined in VAT Rate fields")
                f = fields[fieldname]
                self.assertEqual(f.get("fieldtype"), fieldtype, f"{fieldname} fieldtype mismatch")
                if length is not None:
                    self.assertEqual(int(f.get("length") or 0), length, f"{fieldname} length mismatch")
                self.assertEqual(int(f.get("reqd") or 0), reqd, f"{fieldname} reqd mismatch")

        self.assertNotIn("disabled", fields, "Field 'disabled' must not be used; use 'deletion_mark'")

        table_fields = [f for f in data.get("fields", []) if f.get("fieldtype") == "Table"]
        self.assertEqual(len(table_fields), 0, "VAT Rate must have no child tables")

    def test_base_class_and_title(self):
        """VATRate наслідує HiveFirmCatalog; title_field = title, пошук за title."""
        controller_cls = self._require_controller_class()
        try:
            from hivefirm.core.catalog import HiveFirmCatalog
            self.assertTrue(
                issubclass(controller_cls, HiveFirmCatalog),
                "VATRate must inherit from HiveFirmCatalog",
            )
        except (ImportError, ModuleNotFoundError):
            base_names = [base.__name__ for base in controller_cls.__mro__]
            self.assertIn(
                "HiveFirmCatalog",
                base_names,
                "VATRate must inherit from HiveFirmCatalog",
            )

        data = self._doctype_json()
        self.assertEqual(data.get("title_field"), "title", "title_field must be 'title'")

        search_fields_raw = data.get("search_fields") or ""
        search_fields = [s.strip() for s in search_fields_raw.split(",") if s.strip()]
        self.assertIn("title", search_fields, f"search_fields must include 'title', got: '{search_fields_raw}'")

    def test_roles_permissions(self):
        """Керівник і Бухгалтер мають права запису; ролі продажу/закупівлі/складу/каси — лише читання."""
        data = self._doctype_json()
        permissions = data.get("permissions", [])
        self.assertTrue(bool(permissions), "Permissions array must not be empty in VAT Rate")

        perms_by_role = {p.get("role"): p for p in permissions if p.get("role")}

        for write_role in ("Керівник", "Бухгалтер"):
            with self.subTest(role=write_role):
                self.assertIn(write_role, perms_by_role, f"Role '{write_role}' must be in permissions")
                p = perms_by_role[write_role]
                self.assertTrue(bool(p.get("read")), f"{write_role} must have read permission")
                self.assertTrue(bool(p.get("write")), f"{write_role} must have write permission")
                self.assertTrue(bool(p.get("create")), f"{write_role} must have create permission")

        for read_role in ("Менеджер з продажу", "Закупівельник", "Комірник", "Касир"):
            with self.subTest(role=read_role):
                self.assertIn(read_role, perms_by_role, f"Role '{read_role}' must be in permissions")
                p = perms_by_role[read_role]
                self.assertTrue(bool(p.get("read")), f"{read_role} must have read permission")
                self.assertFalse(bool(p.get("write")), f"{read_role} must NOT have write permission")
                self.assertFalse(bool(p.get("create")), f"{read_role} must NOT have create permission")
                self.assertFalse(bool(p.get("delete")), f"{read_role} must NOT have delete permission")

    def test_desk_registered(self):
        """VAT Rate зареєстровано в platform.py модуля products."""
        try:
            from hivefirm.products import platform
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"hivefirm.products.platform module is missing: {exc}")

        self.assertTrue(hasattr(platform, "DESK"), "DESK dictionary must be defined in platform.py")
        desk = platform.DESK

        found = any(
            "VAT Rate" in (items if isinstance(items, (list, tuple)) else items.get("commands", items.get("items", [])))
            for items in desk.values()
        )
        self.assertTrue(
            found,
            f"'VAT Rate' must be registered in hivefirm.products.platform.DESK, found: {desk}",
        )

    def test_factory_make_vat_rate(self):
        """Фабрика make_vat_rate створює ставку ПДВ, підтримує унікальні назви та кастомні параметри."""
        doc1 = self._make_vat_rate()
        self.assertIsNotNone(doc1, "make_vat_rate() returned None")
        title1 = getattr(doc1, "title", None) or (doc1.get("title") if isinstance(doc1, dict) else None)
        rate1 = getattr(doc1, "rate", None) if not isinstance(doc1, dict) else doc1.get("rate")
        self.assertTrue(bool(title1), "Default VAT Rate must have a non-empty title")
        self.assertIsNotNone(rate1, "Default VAT Rate must have a rate")

        doc2 = self._make_vat_rate()
        self.assertIsNotNone(doc2, "Second make_vat_rate() returned None")
        title2 = getattr(doc2, "title", None) or (doc2.get("title") if isinstance(doc2, dict) else None)
        self.assertNotEqual(title1, title2, f"make_vat_rate() must produce unique titles: '{title1}' vs '{title2}'")

        doc3 = self._make_vat_rate(title="Без ПДВ", rate=0.0, is_vat_free=1, not_subject_to_vat=0)
        self.assertEqual(getattr(doc3, "title", None), "Без ПДВ")
        self.assertEqual(float(getattr(doc3, "rate", 0.0)), 0.0)
        self.assertEqual(int(getattr(doc3, "is_vat_free", 0)), 1)
        self.assertEqual(int(getattr(doc3, "not_subject_to_vat", 0)), 0)

        doc4 = self._make_vat_rate(title="Не об'єкт", rate=0.0, is_vat_free=0, not_subject_to_vat=1)
        self.assertEqual(getattr(doc4, "title", None), "Не об'єкт")
        self.assertEqual(float(getattr(doc4, "rate", 0.0)), 0.0)
        self.assertEqual(int(getattr(doc4, "is_vat_free", 0)), 0)
        self.assertEqual(int(getattr(doc4, "not_subject_to_vat", 0)), 1)

    def test_translations_uk(self):
        """Переклад DocType VAT Rate та його полів наявні в translations/uk.csv."""
        translations = self._load_uk_translations()

        self.assertIn(
            "VAT Rate",
            translations,
            "'VAT Rate' must be translated into Ukrainian in hivefirm/products/translations/uk.csv",
        )
        self.assertTrue(
            bool(translations["VAT Rate"].strip()),
            "Translation for 'VAT Rate' must not be empty",
        )

        required_terms = [
            ("rate", "Rate"),
            ("is_vat_free", "Is VAT Free"),
            ("not_subject_to_vat", "Not Subject to VAT"),
        ]
        for key_lower, key_title in required_terms:
            has_term = (
                (key_lower in translations)
                or (key_title in translations)
                or any(key_lower == k.lower() or key_title.lower() == k.lower() for k in translations)
            )
            self.assertTrue(
                has_term,
                f"Missing translation for '{key_title}' ('{key_lower}') in uk.csv",
            )
