# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path
import sys
import unittest

# Ensure HiveFirm repository root is in sys.path
_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None

try:
    from hivefirm.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass


class TestCin007DiscountTypeStructure(HiveFirmTestCase):
    """Червоні тести для CIN-007: Види знижок і націнок — структура: DocType Discount Type."""

    def _get_app_root(self) -> Path:
        return Path(__file__).resolve().parent.parent.parent

    def _get_doctype_json_path(self) -> Path:
        return (
            self._get_app_root()
            / "pricing"
            / "doctype"
            / "discount_type"
            / "discount_type.json"
        )

    def _require_doctype_json(self) -> dict:
        json_path = self._get_doctype_json_path()
        if not json_path.is_file():
            raise NotImplementedError(
                f"DocType 'Discount Type' JSON file does not exist yet at {json_path}"
            )
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _require_controller_class(self):
        try:
            mod = importlib.import_module(
                "hivefirm.pricing.doctype.discount_type.discount_type"
            )
        except (ImportError, ModuleNotFoundError) as e:
            raise NotImplementedError(
                "DiscountType controller is not implemented yet in hivefirm.pricing.doctype.discount_type.discount_type"
            ) from e

        cls = getattr(mod, "DiscountType", None)
        if cls is None:
            raise NotImplementedError(
                "Class 'DiscountType' not found in hivefirm.pricing.doctype.discount_type.discount_type"
            )
        return cls

    def _require_factory(self):
        try:
            mod = importlib.import_module("hivefirm.tests.factories.pricing")
        except (ImportError, ModuleNotFoundError) as e:
            try:
                from hivefirm.tests.factories import make_discount_type
                return make_discount_type
            except (ImportError, ModuleNotFoundError, AttributeError):
                raise NotImplementedError(
                    "Factory 'make_discount_type' is not implemented yet in hivefirm.tests.factories.pricing"
                ) from e

        fn = getattr(mod, "make_discount_type", None)
        if fn is None:
            raise NotImplementedError(
                "Function 'make_discount_type' not found in hivefirm.tests.factories.pricing"
            )
        return fn

    def _require_platform_desk(self) -> dict:
        try:
            mod = importlib.import_module("hivefirm.pricing.platform")
        except (ImportError, ModuleNotFoundError) as e:
            raise NotImplementedError("hivefirm.pricing.platform is not implemented yet") from e

        if not hasattr(mod, "DESK") or not getattr(mod, "DESK"):
            raise NotImplementedError("DESK is not defined or is empty in hivefirm.pricing.platform")
        return getattr(mod, "DESK")

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = self._get_app_root() / "pricing" / "translations" / "uk.csv"
        if not csv_path.is_file():
            return {}
        translations = {}
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    # -------------------------------------------------------------------------
    # 1. test_discount_type_fields (Вимога 1-2, AC1, специфікація CIN-007)
    # -------------------------------------------------------------------------
    def test_discount_type_fields(self):
        """Discount Type містить спосіб розрахунку (відсоток/сума) та значення."""
        data = self._require_doctype_json()

        # Загальні параметри DocType
        self.assertEqual(
            data.get("name"), "Discount Type", "DocType name must be 'Discount Type'"
        )
        self.assertEqual(
            str(data.get("module")).strip().lower(),
            "pricing",
            "DocType module must be 'pricing' (or 'Pricing')",
        )
        self.assertFalse(
            bool(data.get("is_submittable")),
            "DocType 'Discount Type' must not be submittable (is_submittable = 0)",
        )

        # Перевірка базового класу контролера DiscountType(HiveFirmCatalog)
        controller_cls = self._require_controller_class()
        try:
            from hivefirm.core.catalog import HiveFirmCatalog
            self.assertTrue(
                issubclass(controller_cls, HiveFirmCatalog),
                "DiscountType must inherit from HiveFirmCatalog",
            )
        except (ImportError, ModuleNotFoundError):
            base_names = [base.__name__ for base in controller_cls.__mro__]
            self.assertIn(
                "HiveFirmCatalog",
                base_names,
                "DiscountType must inherit from HiveFirmCatalog",
            )

        # Отримуємо словник полів
        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}

        expected_fields = [
            "title",
            "discount_method",
            "value",
            "is_markup",
            "comment",
            "deletion_mark",
        ]
        for fieldname in expected_fields:
            self.assertIn(
                fieldname,
                fields,
                f"Field '{fieldname}' must be defined in Discount Type fields",
            )

        # 1. title: Data(100, обов'язкове)
        f_title = fields["title"]
        self.assertEqual(f_title.get("fieldtype"), "Data", "title must be of type Data")
        self.assertEqual(int(f_title.get("length") or 100), 100, "title length must be 100")
        self.assertTrue(bool(f_title.get("reqd")), "title must be mandatory (reqd = 1)")
        self.assertTrue(bool(f_title.get("in_list_view")), "title must be visible in list view")

        # 2. discount_method: Select (percent, amount; обов'язкове)
        f_method = fields["discount_method"]
        self.assertEqual(
            f_method.get("fieldtype"), "Select", "discount_method must be of type Select"
        )
        self.assertTrue(
            bool(f_method.get("reqd")), "discount_method must be mandatory (reqd = 1)"
        )
        raw_options = f_method.get("options") or ""
        method_options = [opt.strip() for opt in raw_options.splitlines() if opt.strip()]
        self.assertIn(
            "percent",
            method_options,
            f"discount_method options must include 'percent', got: {method_options}",
        )
        self.assertIn(
            "amount",
            method_options,
            f"discount_method options must include 'amount', got: {method_options}",
        )
        self.assertTrue(
            bool(f_method.get("in_list_view")), "discount_method must be visible in list view"
        )

        # 3. value: Float (обов'язкове)
        f_val = fields["value"]
        self.assertEqual(f_val.get("fieldtype"), "Float", "value must be of type Float")
        self.assertTrue(bool(f_val.get("reqd")), "value must be mandatory (reqd = 1)")
        self.assertTrue(bool(f_val.get("in_list_view")), "value must be visible in list view")

        # 4. is_markup: Check
        f_markup = fields["is_markup"]
        self.assertEqual(f_markup.get("fieldtype"), "Check", "is_markup must be of type Check")
        self.assertEqual(
            str(f_markup.get("default", "0")).strip(), "0", "is_markup default must be 0"
        )
        self.assertTrue(
            bool(f_markup.get("in_list_view")), "is_markup must be visible in list view"
        )

        # 5. comment: Text
        f_comment = fields["comment"]
        self.assertIn(
            f_comment.get("fieldtype"),
            ("Text", "Small Text"),
            "comment must be of type Text or Small Text",
        )
        self.assertFalse(
            bool(f_comment.get("reqd")), "comment must not be mandatory"
        )

        # 6. deletion_mark: Check
        f_del = fields["deletion_mark"]
        self.assertEqual(
            f_del.get("fieldtype"), "Check", "deletion_mark must be of type Check"
        )
        self.assertTrue(
            bool(f_del.get("hidden")), "deletion_mark must be hidden"
        )

    # -------------------------------------------------------------------------
    # 2. test_title_and_search_fields
    # -------------------------------------------------------------------------
    def test_title_and_search_fields(self):
        """title_field = title; search_fields містить title (та name)."""
        data = self._require_doctype_json()

        self.assertEqual(
            data.get("title_field"),
            "title",
            "title_field must be 'title'",
        )

        search_fields_raw = data.get("search_fields", "")
        search_fields = [s.strip() for s in search_fields_raw.split(",") if s.strip()]
        self.assertIn(
            "title",
            search_fields,
            f"search_fields must include 'title', got: '{search_fields_raw}'",
        )

    # -------------------------------------------------------------------------
    # 3. test_roles_permissions
    # -------------------------------------------------------------------------
    def test_roles_permissions(self):
        """Перевірка прав доступу: читання, створення, зміна згідно docs/ціноутворення/види-знижок.md."""
        data = self._require_doctype_json()

        permissions = data.get("permissions", [])
        self.assertTrue(
            bool(permissions),
            "permissions array must be defined in Discount Type doctype JSON",
        )

        perms_by_role: dict[str, dict] = {}
        for p in permissions:
            role = p.get("role")
            if role:
                perms_by_role[role] = p

        # Керівник / Адміністратор має повні права або права на створення і редагування
        admin_or_director_roles = {
            "Адміністратор",
            "Administrator",
            "System Manager",
            "Керівник",
            "Price Manager",
            "Менеджер з цін",
        }
        matching_roles = [r for r in admin_or_director_roles if r in perms_by_role]
        self.assertTrue(
            len(matching_roles) > 0,
            f"At least one admin or pricing manager role {admin_or_director_roles} must be in permissions. Found: {list(perms_by_role.keys())}",
        )

        # Перевірка наявності ролі з правами запису (create, write)
        has_write_role = any(
            bool(p.get("write")) and bool(p.get("create")) for p in permissions
        )
        self.assertTrue(
            has_write_role,
            "At least one role must have write and create permissions on Discount Type",
        )

        # Перевірка ролі Менеджер з продажу (або Sales User / Manager): лише читання
        sales_roles = {"Менеджер з продажу", "Sales User", "Sales Manager"}
        sales_role_found = None
        for sr in sales_roles:
            if sr in perms_by_role:
                sales_role_found = sr
                break

        if sales_role_found:
            sales_perm = perms_by_role[sales_role_found]
            self.assertTrue(
                bool(sales_perm.get("read")),
                f"{sales_role_found} must have read permission",
            )
            self.assertFalse(
                bool(sales_perm.get("write")),
                f"{sales_role_found} must NOT have write permission",
            )
            self.assertFalse(
                bool(sales_perm.get("create")),
                f"{sales_role_found} must NOT have create permission",
            )
            self.assertFalse(
                bool(sales_perm.get("delete")),
                f"{sales_role_found} must NOT have delete permission",
            )

    # -------------------------------------------------------------------------
    # 4. test_desk_entry (Вимога 4, AC2)
    # -------------------------------------------------------------------------
    def test_desk_entry(self):
        """Discount Type зареєстровано у DESK модуля pricing: DESK = {"pricing": ["Discount Type"]}."""
        desk = self._require_platform_desk()

        self.assertIn(
            "pricing",
            desk,
            f"'pricing' section must be defined in DESK in hivefirm/pricing/platform.py. Found keys: {list(desk.keys())}",
        )

        pricing_desk = desk["pricing"]
        if isinstance(pricing_desk, dict):
            items = pricing_desk.get("commands", pricing_desk.get("items", []))
        elif isinstance(pricing_desk, (list, tuple)):
            items = pricing_desk
        else:
            self.fail(f"Unexpected DESK['pricing'] structure type: {type(pricing_desk)}")

        str_items = [
            item if isinstance(item, str) else item.get("target", "")
            for item in items
        ]
        self.assertIn(
            "Discount Type",
            str_items,
            f"'Discount Type' not found in DESK['pricing']: {str_items}",
        )

    # -------------------------------------------------------------------------
    # 5. test_factory_make_discount (Вимога 3, AC2, специфікація CIN-007)
    # -------------------------------------------------------------------------
    def test_factory_make_discount(self):
        """Фабрика make_discount_type(**values) створює вид знижки."""
        make_discount_type = self._require_factory()

        # 1. Створення зі значеннями за замовчуванням
        doc1 = make_discount_type()
        self.assertIsNotNone(doc1, "make_discount_type() returned None")

        doc1_title = getattr(doc1, "title", None) or (
            doc1.get("title") if isinstance(doc1, dict) else None
        )
        doc1_method = getattr(doc1, "discount_method", None) or (
            doc1.get("discount_method") if isinstance(doc1, dict) else None
        )
        doc1_val = getattr(doc1, "value", None) or (
            doc1.get("value") if isinstance(doc1, dict) else None
        )

        self.assertTrue(bool(doc1_title), "doc1 must have a non-empty 'title'")
        self.assertIn(
            doc1_method,
            ("percent", "amount"),
            f"doc1 discount_method must be 'percent' or 'amount', got '{doc1_method}'",
        )
        self.assertIsNotNone(doc1_val, "doc1 must have a 'value'")

        # 2. Двічі підряд створює два записи з різними назвами/кодами
        doc2 = make_discount_type()
        self.assertIsNotNone(doc2, "second make_discount_type() returned None")
        doc2_title = getattr(doc2, "title", None) or (
            doc2.get("title") if isinstance(doc2, dict) else None
        )
        self.assertNotEqual(
            doc1_title,
            doc2_title,
            f"make_discount_type() must generate unique titles: got '{doc1_title}' for both",
        )

        # 3. Перевірка передачі власних параметрів (відсоток)
        custom_title = f"Special Discount {doc1_title}"
        doc3 = make_discount_type(
            title=custom_title,
            discount_method="percent",
            value=7.5,
            is_markup=0,
            comment="Special seasonal discount",
        )
        doc3_title = getattr(doc3, "title", None) or (
            doc3.get("title") if isinstance(doc3, dict) else None
        )
        doc3_method = getattr(doc3, "discount_method", None) or (
            doc3.get("discount_method") if isinstance(doc3, dict) else None
        )
        doc3_val = getattr(doc3, "value", None) or (
            doc3.get("value") if isinstance(doc3, dict) else None
        )
        doc3_markup = getattr(doc3, "is_markup", None) or (
            doc3.get("is_markup") if isinstance(doc3, dict) else None
        )
        doc3_comment = getattr(doc3, "comment", None) or (
            doc3.get("comment") if isinstance(doc3, dict) else None
        )

        self.assertEqual(doc3_title, custom_title)
        self.assertEqual(doc3_method, "percent")
        self.assertEqual(float(doc3_val), 7.5)
        self.assertEqual(int(doc3_markup or 0), 0)
        self.assertEqual(doc3_comment, "Special seasonal discount")

        # 4. Перевірка передачі націнки на фіксовану суму
        markup_title = f"Urgency Markup {doc2_title}"
        doc4 = make_discount_type(
            title=markup_title,
            discount_method="amount",
            value=150.0,
            is_markup=1,
        )
        doc4_method = getattr(doc4, "discount_method", None) or (
            doc4.get("discount_method") if isinstance(doc4, dict) else None
        )
        doc4_val = getattr(doc4, "value", None) or (
            doc4.get("value") if isinstance(doc4, dict) else None
        )
        doc4_markup = getattr(doc4, "is_markup", None) or (
            doc4.get("is_markup") if isinstance(doc4, dict) else None
        )
        self.assertEqual(doc4_method, "amount")
        self.assertEqual(float(doc4_val), 150.0)
        self.assertEqual(int(doc4_markup), 1)

    # -------------------------------------------------------------------------
    # 6. test_translations (Вимога 5, AC2)
    # -------------------------------------------------------------------------
    def test_translations(self):
        """Переклади назви DocType і полів українською наявні в hivefirm/pricing/translations/uk.csv."""
        translations = self._load_uk_translations()

        # DocType translation
        self.assertIn(
            "Discount Type",
            translations,
            "'Discount Type' must be translated into Ukrainian in hivefirm/pricing/translations/uk.csv",
        )
        self.assertTrue(
            bool(translations["Discount Type"].strip()),
            "Translation for 'Discount Type' must not be empty",
        )

        # Field labels translations
        field_translations_to_check = [
            ("Title", "title"),
            ("Discount Method", "discount_method"),
            ("Value", "value"),
            ("Is Markup", "is_markup"),
            ("Comment", "comment"),
            ("Deletion Mark", "deletion_mark"),
        ]

        missing_fields = []
        for label, fieldname in field_translations_to_check:
            if label not in translations and fieldname not in translations:
                missing_fields.append(f"{label} ({fieldname})")

        self.assertEqual(
            missing_fields,
            [],
            f"Missing field translations in hivefirm/pricing/translations/uk.csv: {missing_fields}",
        )
