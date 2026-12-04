# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for NOM-010: Категорії номенклатури — структура: DocType Item Category.

Source of truth: docs/номенклатура/категорії-номенклатури.md
Sections:
- «Призначення»: Класифікація номенклатури для звітів і спільних налаштувань групи товарів; категорія не є групою.
- «Структура»: Ієрархія: немає (плоский список); код: Data(11) автоматичний унікальний послідовний;
  найменування: Data(100) обов'язкове, унікальне серед не позначених на видалення;
  подання в посиланнях: category_name; пошук за кодом і найменуванням.
- «Поля»: category_code Data(11), category_name Data(100), use_variants Check,
  description Text, comment Text, disabled Check.
  ТЧ: item_attributes, variant_attributes.
- «Права»: Керівник та Закупівельник створюють і змінюють; Менеджер з продажу, Комірник,
  Бухгалтер та інші ролі — лише читання.

Defect notice:
Task T-1022 / tasks/номенклатура/NOM-010-категорії-номенклатури-структура.md is defective:
1. It requests hierarchy and parent_item_category, contradicting docs «Структура» ("Ієрархія: немає (плоский список)").
2. It requests incorrect fields: title (surrogate instead of category_name), item_type (belongs to Item, not Item Category),
   deletion_mark (normative field is disabled), and omits category_code, use_variants, description.
3. It requests write permissions for бухгалтер/комірник/менеджер з продажу, whereas docs «Права» restricts write to Керівник and Закупівельник.
This test suite enforces the normative documentation contract and includes negative assertions against the defective fields.
"""

import csv
import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag


class TestNom010ItemCategoryStructure(HiveFirmTestCase):
    """Specification and contract tests for DocType Item Category according to docs/номенклатура/категорії-номенклатури.md."""

    module = "Products"

    def _doctype_json_path(self) -> Path:
        return (
            Path(__file__).resolve().parents[2]
            / "products"
            / "doctype"
            / "item_category"
            / "item_category.json"
        )

    def _doctype_json(self) -> dict:
        path = self._doctype_json_path()
        self.assertTrue(
            path.is_file(),
            f"DocType 'Item Category' JSON file is missing at {path}",
        )
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _require_controller_class(self):
        try:
            mod = importlib.import_module(
                "beeone_app.products.doctype.item_category.item_category"
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"ItemCategory controller module is missing: {exc}")

        cls = getattr(mod, "ItemCategory", None)
        self.assertIsNotNone(
            cls,
            "Class ItemCategory not found in beeone_app.products.doctype.item_category.item_category",
        )
        return cls

    def _require_doctype(self):
        if not frappe.db.exists("DocType", "Item Category"):
            self.fail("DocType 'Item Category' is not installed in the database")

    def _make_item_category(self, *args, **kwargs):
        try:
            from beeone_app.tests.factories.products import make_item_category
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_item_category is missing: {exc}")
        return make_item_category(*args, **kwargs)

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

    def test_doctype_json_fields_and_types(self):
        """DocType Item Category має поля з документації та не містить хибних полів із дефектної задачі."""
        data = self._doctype_json()

        self.assertEqual(data.get("name"), "Item Category", "DocType name must be 'Item Category'")
        self.assertEqual(
            str(data.get("module")).strip().lower(),
            "products",
            "DocType module must be 'Products'",
        )
        self.assertFalse(bool(data.get("is_submittable")), "Item Category must not be submittable")
        self.assertFalse(bool(data.get("is_tree")), "Item Category must be flat (not is_tree) per docs")

        self.assertEqual(
            data.get("title_field"),
            "category_name",
            "title_field must be 'category_name' per docs",
        )

        search_fields = [f.strip() for f in str(data.get("search_fields", "")).split(",") if f.strip()]
        self.assertIn("category_name", search_fields, "search_fields must include 'category_name'")
        self.assertIn("category_code", search_fields, "search_fields must include 'category_code'")

        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}

        # Negative checks: verify incorrect fields from defective task are NOT present
        self.assertNotIn("title", fields, "Surrogate field 'title' must not exist; use 'category_name' per docs")
        self.assertNotIn("parent_item_category", fields, "Field 'parent_item_category' must not exist; catalog is flat per docs")
        self.assertNotIn("item_type", fields, "Field 'item_type' must not exist in Item Category; belongs to Item per docs")
        self.assertNotIn("deletion_mark", fields, "Field 'deletion_mark' must not exist; use 'disabled' per docs")

        # Positive checks: fields from docs/номенклатура/категорії-номенклатури.md
        self.assertIn("category_code", fields, "Field 'category_code' must exist per docs")
        self.assertIn("category_name", fields, "Field 'category_name' must exist per docs")
        self.assertIn("use_variants", fields, "Field 'use_variants' must exist per docs")
        self.assertIn("description", fields, "Field 'description' must exist per docs")
        self.assertIn("comment", fields, "Field 'comment' must exist per docs")
        self.assertIn("disabled", fields, "Field 'disabled' must exist per docs")

        # Field types and properties
        self.assertEqual(fields["category_code"].get("fieldtype"), "Data")
        self.assertEqual(int(fields["category_code"].get("length", 0)), 11)

        self.assertEqual(fields["category_name"].get("fieldtype"), "Data")
        self.assertEqual(int(fields["category_name"].get("length", 0)), 100)
        self.assertTrue(bool(fields["category_name"].get("reqd")), "category_name must be required")
        self.assertTrue(bool(fields["category_name"].get("unique")), "category_name must be unique")

        self.assertEqual(fields["use_variants"].get("fieldtype"), "Check")
        self.assertEqual(fields["description"].get("fieldtype"), "Text")
        self.assertEqual(fields["comment"].get("fieldtype"), "Text")
        self.assertEqual(fields["disabled"].get("fieldtype"), "Check")

    def test_base_class_and_title(self):
        """Контролер ItemCategory наслідує HiveFirmCatalog і повертає category_name як title."""
        cls = self._require_controller_class()
        self.assertIn(
            "HiveFirmCatalog",
            {base.__name__ for base in cls.__mro__},
            "ItemCategory must inherit from HiveFirmCatalog",
        )

        doc = frappe.get_doc({
            "doctype": "Item Category",
            "category_name": "Тестова категорія",
        })
        self.assertEqual(doc.get_title(), "Тестова категорія")

    def test_structure_flat_not_hierarchical(self):
        """Категорії номенклатури не мають ієрархії per docs «Структура»."""
        data = self._doctype_json()
        fields = {f.get("fieldname") for f in data.get("fields", []) if f.get("fieldname")}
        self.assertNotIn("parent_item_category", fields)
        self.assertNotIn("parent_category", fields)
        self.assertNotIn("is_group", fields)
        self.assertFalse(bool(data.get("is_tree")))

    def test_role_permissions_configuration(self):
        """Права в item_category.json: Керівник і Закупівельник мають запис; менеджери, комірники, бухгалтери — лише читання."""
        data = self._doctype_json()
        permissions = data.get("permissions", [])
        self.assertTrue(bool(permissions), "Permissions must be configured in item_category.json")

        roles_perms = {p.get("role"): p for p in permissions if p.get("role")}

        self.assertIn("Керівник", roles_perms)
        self.assertTrue(bool(roles_perms["Керівник"].get("read")))
        self.assertTrue(bool(roles_perms["Керівник"].get("create")))
        self.assertTrue(bool(roles_perms["Керівник"].get("write")))

        self.assertIn("Закупівельник", roles_perms)
        self.assertTrue(bool(roles_perms["Закупівельник"].get("read")))
        self.assertTrue(bool(roles_perms["Закупівельник"].get("create")))
        self.assertTrue(bool(roles_perms["Закупівельник"].get("write")))

        # Read-only roles: no create, no write
        for read_only_role in ["Менеджер з продажу", "Комірник", "Бухгалтер"]:
            if read_only_role in roles_perms:
                self.assertTrue(bool(roles_perms[read_only_role].get("read")))
                self.assertFalse(
                    bool(roles_perms[read_only_role].get("write")),
                    f"Role '{read_only_role}' must NOT have write permission per docs",
                )
                self.assertFalse(
                    bool(roles_perms[read_only_role].get("create")),
                    f"Role '{read_only_role}' must NOT have create permission per docs",
                )

    def test_role_actions_runtime(self):
        """Перевірка реальних дій під різними ролями (позитивні та негативні контракти)."""
        self._require_doctype()

        tag = make_tag()
        existing = frappe.get_doc({
            "doctype": "Item Category",
            "category_name": f"Категорія {tag}",
        }).insert(ignore_permissions=True)

        # 1. Керівник can create, write, and mark disabled
        with self.as_user(["Керівник"]):
            new_cat = frappe.get_doc({
                "doctype": "Item Category",
                "category_name": f"Керівник Cat {make_tag()}",
            }).insert()
            self.assertTrue(bool(new_cat.name))

            existing.comment = "Updated by manager"
            existing.disabled = 1
            existing.save()
            self.assertEqual(existing.disabled, 1)

        # 2. Закупівельник can create and write
        with self.as_user(["Закупівельник"]):
            purchaser_cat = frappe.get_doc({
                "doctype": "Item Category",
                "category_name": f"Закупівельник Cat {make_tag()}",
            }).insert()
            self.assertTrue(bool(purchaser_cat.name))

            existing.comment = "Updated by purchaser"
            existing.save()

        # 3. Менеджер з продажу can read, but cannot create or write
        with self.as_user(["Менеджер з продажу"]):
            read_cat = frappe.get_doc("Item Category", existing.name)
            self.assertEqual(read_cat.name, existing.name)

            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({
                    "doctype": "Item Category",
                    "category_name": f"Sales Cat {make_tag()}",
                }).insert()

            with self.assertRaises(frappe.PermissionError):
                read_cat.comment = "Sales change"
                read_cat.save()

        # 4. Комірник can read, but cannot create or write
        with self.as_user(["Комірник"]):
            read_cat = frappe.get_doc("Item Category", existing.name)
            self.assertEqual(read_cat.name, existing.name)

            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({
                    "doctype": "Item Category",
                    "category_name": f"Keeper Cat {make_tag()}",
                }).insert()

            with self.assertRaises(frappe.PermissionError):
                read_cat.comment = "Keeper change"
                read_cat.save()

        # 5. Бухгалтер can read, but cannot create or write
        with self.as_user(["Бухгалтер"]):
            read_cat = frappe.get_doc("Item Category", existing.name)
            self.assertEqual(read_cat.name, existing.name)

            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({
                    "doctype": "Item Category",
                    "category_name": f"Acc Cat {make_tag()}",
                }).insert()

            with self.assertRaises(frappe.PermissionError):
                read_cat.comment = "Acc change"
                read_cat.save()

    def test_validation_category_name_required_and_unique(self):
        """Серверні перевірки: обов'язковість та унікальність category_name."""
        self._require_doctype()

        # Required: empty category_name rejected
        empty_cat = frappe.get_doc({
            "doctype": "Item Category",
            "category_name": "",
        })
        with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)):
            empty_cat.insert(ignore_permissions=True)

        # Unique: duplicate active category_name rejected
        cat_name = f"Унікальна категорія {make_tag()}"
        first_cat = frappe.get_doc({
            "doctype": "Item Category",
            "category_name": cat_name,
        }).insert(ignore_permissions=True)
        self.assertTrue(bool(first_cat.name))

        second_cat = frappe.get_doc({
            "doctype": "Item Category",
            "category_name": cat_name,
        })
        with self.assertRaises(frappe.ValidationError):
            second_cat.insert(ignore_permissions=True)

    def test_factory_make_item_category(self):
        """Фабрика make_item_category створює валідну категорію номенклатури."""
        cat1 = self._make_item_category()
        self.assertIsNotNone(cat1)
        self.assertEqual(cat1.doctype, "Item Category")
        self.assertTrue(bool(cat1.category_name))

        cat2 = self._make_item_category()
        self.assertNotEqual(cat1.name, cat2.name)
        self.assertNotEqual(cat1.category_name, cat2.category_name)

    def test_desk_registration(self):
        """Item Category зареєстровано в platform.DESK."""
        from beeone_app.products.platform import DESK
        self.assertTrue(
            any("Item Category" in items for items in DESK.values()),
            "Item Category must be registered in beeone_app.products.platform.DESK",
        )

    def test_translations_uk(self):
        """Переклади для Item Category та його нормативних полів наявні в uk.csv."""
        translations = self._load_uk_translations()
        required_keys = [
            "Item Category",
            "Category Code",
            "Category Name",
            "Use Variants",
            "Description",
            "Disabled",
        ]
        for key in required_keys:
            self.assertIn(key, translations, f"Translation for '{key}' is missing in uk.csv")
