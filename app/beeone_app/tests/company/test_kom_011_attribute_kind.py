# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase


class TestKom011AttributeKind(HiveFirmTestCase):
    """Structure, permission, and factory contracts for KOM-011: Additional Attribute Kind."""

    def _doctype_json_path(self) -> Path:
        return (
            Path(__file__).resolve().parents[2]
            / "company"
            / "doctype"
            / "additional_attribute_kind"
            / "additional_attribute_kind.json"
        )

    def _doctype_json(self) -> dict:
        path = self._doctype_json_path()
        self.assertTrue(
            path.is_file(),
            f"DocType 'Additional Attribute Kind' JSON file is missing at {path}",
        )
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _child_doctype_json_path(self) -> Path:
        return (
            Path(__file__).resolve().parents[2]
            / "company"
            / "doctype"
            / "additional_attribute_kind_list_value"
            / "additional_attribute_kind_list_value.json"
        )

    def _child_doctype_json(self) -> dict:
        path = self._child_doctype_json_path()
        self.assertTrue(
            path.is_file(),
            f"Child DocType 'Additional Attribute Kind List Value' JSON file is missing at {path}",
        )
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _make_additional_attribute_kind(self, *args, **kwargs):
        try:
            from beeone_app.tests.factories.company import make_additional_attribute_kind
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_additional_attribute_kind is missing: {exc}")
        return make_additional_attribute_kind(*args, **kwargs)

    def test_class_is_catalog(self):
        """DocType Additional Attribute Kind: клас наслідує HiveFirmCatalog; без ієрархії і власника."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), "Additional Attribute Kind")
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        self.assertFalse(bool(data.get("is_tree")), "Additional Attribute Kind must not be a tree")

        # Перевірка пошукових і заголовкових полів
        self.assertEqual(data.get("title_field"), "title", "title_field must be 'title'")
        search_fields = [s.strip() for s in (data.get("search_fields") or "").split(",") if s.strip()]
        self.assertIn("code", search_fields, "search_fields must contain 'code'")
        self.assertIn("title", search_fields, "search_fields must contain 'title'")
        self.assertTrue(bool(data.get("show_title_field_in_link", 1)))

        # Перевірка наслідування класу
        try:
            mod = importlib.import_module(
                "beeone_app.company.doctype.additional_attribute_kind.additional_attribute_kind"
            )
            controller_cls = getattr(mod, "AdditionalAttributeKind", None)
            self.assertIsNotNone(
                controller_cls,
                "Class AdditionalAttributeKind not found in beeone_app.company.doctype.additional_attribute_kind.additional_attribute_kind",
            )
            from beeone_app.core.catalog import HiveFirmCatalog

            self.assertTrue(
                issubclass(controller_cls, HiveFirmCatalog),
                "AdditionalAttributeKind must inherit from HiveFirmCatalog",
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"AdditionalAttributeKind controller module is missing: {exc}")

    def test_doctype_fields(self):
        """DocType має поля code, title, scope, hint, required, predefined, comment, disabled, deletion_mark та ТЧ value_types, list_values."""
        data = self._doctype_json()
        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}

        expected_header_fields = [
            ("code", "Data", 9, True, False),             # read_only, not reqd in JSON (auto/counter)
            ("title", "Data", 100, False, True),           # reqd
            ("scope", "Select", None, False, True),        # reqd
            ("hint", ("Data", "Small Text"), 255, False, False),
            ("required", "Check", None, False, False),
            ("predefined", "Check", None, True, False),    # read_only / hidden
            ("comment", ("Text", "Small Text", "Long Text"), None, False, False),
            ("disabled", "Check", None, False, False),
            ("deletion_mark", "Check", None, False, False),
        ]

        for fieldname, fieldtype, length, is_readonly, is_reqd in expected_header_fields:
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields, f"Field '{fieldname}' is missing in Additional Attribute Kind")
                f = fields[fieldname]
                if isinstance(fieldtype, tuple):
                    self.assertIn(f.get("fieldtype"), fieldtype, f"{fieldname} fieldtype mismatch")
                else:
                    self.assertEqual(f.get("fieldtype"), fieldtype, f"{fieldname} fieldtype mismatch")

                if length is not None and f.get("fieldtype") == "Data":
                    self.assertEqual(int(f.get("length") or 0), length, f"{fieldname} length mismatch")

                if is_readonly:
                    self.assertTrue(bool(f.get("read_only")), f"{fieldname} must be read_only")

                if is_reqd:
                    self.assertTrue(bool(f.get("reqd")), f"{fieldname} must be required")
                else:
                    self.assertFalse(bool(f.get("reqd")), f"{fieldname} must not be required")

        # Перевірка predefined (hidden)
        self.assertTrue(bool(fields["predefined"].get("hidden")), "predefined field must be hidden")

        # Перевірка deletion_mark permlevel 1
        self.assertEqual(
            int(fields["deletion_mark"].get("permlevel") or 0),
            1,
            "deletion_mark must have permlevel = 1",
        )

        # Перевірка ТЧ value_types
        self.assertIn("value_types", fields, "Table field 'value_types' is missing")
        self.assertEqual(fields["value_types"].get("fieldtype"), "Table")
        self.assertEqual(
            fields["value_types"].get("options"),
            "Characteristic Value Type",
            "value_types options must be 'Characteristic Value Type'",
        )

        # Перевірка ТЧ list_values
        self.assertIn("list_values", fields, "Table field 'list_values' is missing")
        self.assertEqual(fields["list_values"].get("fieldtype"), "Table")
        self.assertEqual(
            fields["list_values"].get("options"),
            "Additional Attribute Kind List Value",
            "list_values options must be 'Additional Attribute Kind List Value'",
        )

    def test_scope_options_from_enum(self):
        """Опції scope збігаються з enums.options('attribute_scope')."""
        from beeone_app.company import enums

        expected_options = enums.options("attribute_scope")
        expected_list = [opt.strip() for opt in expected_options.splitlines() if opt.strip()]

        data = self._doctype_json()
        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}
        self.assertIn("scope", fields, "Field 'scope' is missing")

        scope_field = fields["scope"]
        raw_options = scope_field.get("options") or ""
        actual_list = [opt.strip() for opt in raw_options.splitlines() if opt.strip()]

        self.assertEqual(actual_list, expected_list, "scope options must match enums.options('attribute_scope')")
        self.assertEqual(
            actual_list,
            ["item", "item_variant", "counterparty", "contract", "organization", "document"],
        )

    def test_list_values_child_fields(self):
        """Дочірній DocType Additional Attribute Kind List Value має list_value (Рядок 100, обов'язкове) і sort_order."""
        data = self._child_doctype_json()
        self.assertEqual(data.get("name"), "Additional Attribute Kind List Value")
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        self.assertTrue(bool(data.get("istable")), "Additional Attribute Kind List Value must have istable = 1")

        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}
        self.assertIn("list_value", fields, "Field 'list_value' missing in child DocType")
        self.assertEqual(fields["list_value"].get("fieldtype"), "Data")
        self.assertEqual(int(fields["list_value"].get("length") or 0), 100)
        self.assertTrue(bool(fields["list_value"].get("reqd")), "list_value must be required")

        self.assertIn("sort_order", fields, "Field 'sort_order' missing in child DocType")
        self.assertEqual(fields["sort_order"].get("fieldtype"), "Int")
        self.assertFalse(bool(fields["sort_order"].get("reqd")), "sort_order must not be required")

    def test_characteristic_chart_registered(self):
        """Запис платформи Characteristic Chart зареєстровано для Additional Attribute Kind."""
        from frappe.beeone import characteristic_chart as cc

        chart = cc.get_chart("Additional Attribute Kind")
        self.assertIsNotNone(chart, "Characteristic Chart for 'Additional Attribute Kind' is not registered")
        self.assertEqual(chart.chart_doctype, "Additional Attribute Kind")
        self.assertEqual(chart.value_types_field, "value_types")
        self.assertEqual(chart.predefined_field, "predefined")

        # Платформена валідація на відповідність структури
        cc.validate_chart(chart)

    def test_desk_entry(self):
        """Additional Attribute Kind є в DESK модуля; у CHANGE_LOG відсутній."""
        from beeone_app.company import platform
        from beeone_app.tests.base import desk_names

        desk = getattr(platform, "DESK", {})
        desk_items = []
        for items in desk.values():
            if isinstance(items, list):
                desk_items.extend(desk_names(items))

        self.assertIn(
            "Additional Attribute Kind",
            desk_items,
            "Additional Attribute Kind must be registered in beeone_app.company.platform.DESK",
        )

        change_log = getattr(platform, "CHANGE_LOG", [])
        self.assertNotIn(
            "Additional Attribute Kind",
            change_log,
            "Additional Attribute Kind must NOT be registered in CHANGE_LOG",
        )

    def test_factory_makes_valid_record(self):
        """make_additional_attribute_kind() повертає збережений документ з одним рядком value_types='Data'."""
        doc = self._make_additional_attribute_kind()

        self.assertEqual(doc.doctype, "Additional Attribute Kind")
        self.assertTrue(frappe.db.exists("Additional Attribute Kind", doc.name))
        self.assertEqual(doc.scope, "item")
        self.assertTrue(bool(doc.title), "title must be populated")

        # Перевірка наявності принаймні одного рядка в value_types зі значенням Data
        value_types = [row.value_type for row in (doc.get("value_types") or [])]
        self.assertIn("Data", value_types, "Default value_types must contain 'Data'")

    def test_permissions_admin_manager_write(self):
        """«Керівник» і «Адміністратор» створюють вид; «Бухгалтер» отримує PermissionError на створення, але читає."""
        doc = self._make_additional_attribute_kind()

        # Керівник створює вид
        with self.as_user(["Керівник"]):
            boss_doc = self._make_additional_attribute_kind()
            self.assertTrue(frappe.db.exists("Additional Attribute Kind", boss_doc.name))

        # Адміністратор створює вид
        with self.as_user(["Адміністратор"]):
            admin_doc = self._make_additional_attribute_kind()
            self.assertTrue(frappe.db.exists("Additional Attribute Kind", admin_doc.name))

        # Бухгалтер не може створити вид
        with self.as_user(["Бухгалтер"]):
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                self._make_additional_attribute_kind()

        # Але Бухгалтер може читати
        with self.as_user(["Бухгалтер"]):
            items = frappe.get_list("Additional Attribute Kind", filters={"name": doc.name}, pluck="name")
            self.assertEqual(items, [doc.name])
            loaded = frappe.get_doc("Additional Attribute Kind", doc.name)
            self.assertEqual(loaded.name, doc.name)

    def test_only_admin_deletes(self):
        """«Керівник» не може видалити вид, «Адміністратор» — може."""
        doc_to_delete_by_boss = self._make_additional_attribute_kind()
        with self.as_user(["Керівник"]):
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.delete_doc("Additional Attribute Kind", doc_to_delete_by_boss.name)

        doc_to_delete_by_admin = self._make_additional_attribute_kind()
        with self.as_user(["Адміністратор"]):
            frappe.delete_doc("Additional Attribute Kind", doc_to_delete_by_admin.name)
            self.assertFalse(frappe.db.exists("Additional Attribute Kind", doc_to_delete_by_admin.name))

    def test_deletion_mark_admin_only(self):
        """«Керівник» не може змінювати deletion_mark; «Адміністратор» — може."""
        doc = self._make_additional_attribute_kind()

        with self.as_user(["Керівник"]):
            boss_doc = frappe.get_doc("Additional Attribute Kind", doc.name)
            boss_doc.deletion_mark = 1
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                boss_doc.save()

        with self.as_user(["Адміністратор"]):
            admin_doc = frappe.get_doc("Additional Attribute Kind", doc.name)
            admin_doc.deletion_mark = 1
            admin_doc.save()

        self.assertEqual(
            frappe.db.get_value("Additional Attribute Kind", doc.name, "deletion_mark"),
            1,
        )

    def test_child_tables_persistence(self):
        """Табличні частини value_types і list_values коректно зберігаються та завантажуються."""
        doc = self._make_additional_attribute_kind(
            # list values are kept only with the type «Список» (KOM-143)
            value_types=[{"value_type": "Data"}, {"value_type": "List"}],
            list_values=[
                {"list_value": "Червоний", "sort_order": 1},
                {"list_value": "Синій", "sort_order": 2},
            ],
        )

        loaded = frappe.get_doc("Additional Attribute Kind", doc.name)
        vt = [row.value_type for row in (loaded.get("value_types") or [])]
        self.assertEqual(vt, ["Data", "List"])

        lv = [(row.list_value, row.sort_order) for row in (loaded.get("list_values") or [])]
        self.assertEqual(lv, [("Червоний", 1), ("Синій", 2)])
