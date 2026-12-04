# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib
import json
from pathlib import Path
import re

import frappe
from beeone_app.tests.base import HiveFirmTestCase


class TestKom004KvedStructure(HiveFirmTestCase):
    """Structure, permission, and factory contracts for KOM-004: Economic Activity (КВЕД)."""

    def _doctype_json_path(self) -> Path:
        return (
            Path(__file__).resolve().parents[2]
            / "company"
            / "doctype"
            / "economic_activity"
            / "economic_activity.json"
        )

    def _doctype_json(self) -> dict:
        path = self._doctype_json_path()
        self.assertTrue(
            path.is_file(),
            f"DocType 'Economic Activity' JSON file is missing at {path}",
        )
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _make_economic_activity(self, *args, **kwargs):
        try:
            from beeone_app.tests.factories.company import make_economic_activity
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_economic_activity is missing: {exc}")
        return make_economic_activity(*args, **kwargs)

    def test_doctype_is_tree(self):
        """DocType Economic Activity має is_tree == 1, nsm_parent_field == 'parent_kved', autoname == 'field:code', клас від HiveFirmCatalog."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), "Economic Activity")
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        self.assertTrue(bool(data.get("is_tree")), "Economic Activity must have is_tree = 1")
        self.assertEqual(
            data.get("nsm_parent_field"),
            "parent_kved",
            "nsm_parent_field must be 'parent_kved'",
        )
        self.assertEqual(
            data.get("autoname"),
            "field:code",
            "autoname must be 'field:code'",
        )

        # Tree DocType must explicitly define nested set fields in JSON so fresh site install/migrate creates DB columns
        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}
        for nsm_field in ("lft", "rgt", "old_parent"):
            self.assertIn(
                nsm_field,
                fields,
                f"Tree DocType JSON must define nested set field '{nsm_field}' in fields so fresh site migrations create DB columns",
            )

        try:
            mod = importlib.import_module(
                "beeone_app.company.doctype.economic_activity.economic_activity"
            )
            controller_cls = getattr(mod, "EconomicActivity", None)
            self.assertIsNotNone(
                controller_cls,
                "Class EconomicActivity not found in beeone_app.company.doctype.economic_activity.economic_activity",
            )
            from beeone_app.core.catalog import HiveFirmCatalog

            self.assertTrue(
                issubclass(controller_cls, HiveFirmCatalog),
                "EconomicActivity must inherit from HiveFirmCatalog",
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"EconomicActivity controller module is missing: {exc}")

    def test_fields_and_lengths(self):
        """DocType Economic Activity має поля code (5), title (500), is_group, parent_kved, is_active, comment, deletion_mark."""
        data = self._doctype_json()
        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}

        expected = [
            ("code", "Data", 5),
            ("title", ("Data", "Small Text"), 500),
            ("is_group", "Check", None),
            ("parent_kved", "Link", None),
            ("is_active", "Check", None),
            ("comment", ("Text", "Small Text", "Long Text"), None),
            ("deletion_mark", "Check", None),
        ]
        for fieldname, fieldtype, length in expected:
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields, f"Field '{fieldname}' is missing")
                f = fields[fieldname]
                if isinstance(fieldtype, tuple):
                    self.assertIn(f.get("fieldtype"), fieldtype, f"{fieldname} fieldtype mismatch")
                else:
                    self.assertEqual(f.get("fieldtype"), fieldtype, f"{fieldname} fieldtype mismatch")
                if length is not None:
                    self.assertEqual(int(f.get("length") or 0), length, f"{fieldname} length mismatch")

        self.assertEqual(fields["parent_kved"].get("options"), "Economic Activity")
        self.assertTrue(bool(fields["code"].get("unique")), "code must be unique")

        # Без табличних частин
        tables = [f for f in data.get("fields", []) if f.get("fieldtype") == "Table"]
        self.assertEqual(len(tables), 0, f"Child tables must not be present: {tables}")

        # Без власника
        self.assertNotIn("owner", fields, "Custom owner link field should not be present")

    def test_required_flags(self):
        """code, title, is_group — обов'язкові; parent_kved, comment, deletion_mark — ні."""
        data = self._doctype_json()
        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}

        required_fields = ["code", "title", "is_group"]
        optional_fields = ["parent_kved", "comment", "deletion_mark"]

        for fieldname in required_fields:
            with self.subTest(required=fieldname):
                self.assertIn(fieldname, fields)
                self.assertTrue(bool(fields[fieldname].get("reqd")), f"{fieldname} must be required")

        for fieldname in optional_fields:
            with self.subTest(optional=fieldname):
                self.assertIn(fieldname, fields)
                self.assertFalse(bool(fields[fieldname].get("reqd")), f"{fieldname} must not be required")

    def test_autoname_is_code(self):
        """make_economic_activity('47.11').name == '47.11'."""
        doc = self._make_economic_activity(code="47.11", title="Роздрібна торгівля")
        self.assertEqual(doc.name, "47.11")
        self.assertEqual(doc.code, "47.11")
        self.assertTrue(frappe.db.exists("Economic Activity", "47.11"))

    def test_defaults(self):
        """is_active == 1, deletion_mark == 0, is_group == 0."""
        data = self._doctype_json()
        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}

        self.assertEqual(str(fields["is_active"].get("default", "")), "1")
        self.assertIn(str(fields["deletion_mark"].get("default", "0")), ("0", ""))
        self.assertIn(str(fields["is_group"].get("default", "0")), ("0", ""))

        doc = self._make_economic_activity()
        self.assertEqual(int(doc.is_active), 1)
        self.assertEqual(int(doc.deletion_mark), 0)
        self.assertEqual(int(doc.is_group), 0)

    def test_search_fields_code_title(self):
        """search_fields містить code, title; title_field == 'title'."""
        data = self._doctype_json()
        search_fields = [s.strip() for s in (data.get("search_fields") or "").split(",") if s.strip()]
        self.assertIn("code", search_fields, "search_fields must contain 'code'")
        self.assertIn("title", search_fields, "search_fields must contain 'title'")
        self.assertEqual(data.get("title_field"), "title")
        self.assertTrue(bool(data.get("show_title_field_in_link", 1)))

    def test_tree_four_levels(self):
        """Можна створити секцію G -> розділ 47 -> групу 47.1 -> клас 47.11; предки дерева правильні."""
        from frappe.utils.nestedset import get_ancestors_of

        sec = self._make_economic_activity(code="G", title="Оптова та роздрібна торгівля", is_group=1)
        div = self._make_economic_activity(code="47", title="Роздрібна торгівля", is_group=1, parent_kved=sec.name)
        grp = self._make_economic_activity(code="47.1", title="Роздрібна торгівля в неспеціалізованих магазинах", is_group=1, parent_kved=div.name)
        cls = self._make_economic_activity(code="47.11", title="Роздрібна торгівля в неспеціалізованих магазинах переважно харчовими продуктами", is_group=0, parent_kved=grp.name)

        self.assertEqual(cls.parent_kved, "47.1")
        self.assertEqual(grp.parent_kved, "47")
        self.assertEqual(div.parent_kved, "G")
        self.assertFalse(sec.parent_kved)

        ancestors = get_ancestors_of("Economic Activity", cls.name)
        self.assertEqual(ancestors, ["47.1", "47", "G"])

    def test_permissions_read_all(self):
        """«Касир» читає КВЕД."""
        doc = self._make_economic_activity()
        with self.as_user(["Касир"]):
            items = frappe.get_list("Economic Activity", filters={"name": doc.name}, pluck="name")
            self.assertEqual(items, [doc.name])
            loaded = frappe.get_doc("Economic Activity", doc.name)
            self.assertEqual(loaded.name, doc.name)

    def test_permissions_write_roles(self):
        """«Бухгалтер» і «Керівник» створюють клас; «Касир» -> PermissionError."""
        with self.as_user(["Бухгалтер"]):
            buh_doc = self._make_economic_activity()
            self.assertTrue(frappe.db.exists("Economic Activity", buh_doc.name))

        with self.as_user(["Керівник"]):
            boss_doc = self._make_economic_activity()
            self.assertTrue(frappe.db.exists("Economic Activity", boss_doc.name))

        with self.as_user(["Касир"]):
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                self._make_economic_activity()

    def test_deletion_mark_admin_only(self):
        """«Бухгалтер» не змінює deletion_mark; «Адміністратор» — змінює."""
        data = self._doctype_json()
        fields = {f.get("fieldname"): f for f in data.get("fields", []) if f.get("fieldname")}
        self.assertIn("deletion_mark", fields)
        self.assertEqual(int(fields["deletion_mark"].get("permlevel") or 0), 1)

        doc = self._make_economic_activity()

        with self.as_user(["Бухгалтер"]):
            buh_doc = frappe.get_doc("Economic Activity", doc.name)
            buh_doc.deletion_mark = 1
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                buh_doc.save()

        with self.as_user(["Адміністратор"]):
            admin_doc = frappe.get_doc("Economic Activity", doc.name)
            admin_doc.deletion_mark = 1
            admin_doc.save()

        self.assertEqual(
            frappe.db.get_value("Economic Activity", doc.name, "deletion_mark"),
            1,
        )

    def test_desk_registration(self):
        """DESK['Компанія'] містить 'Economic Activity'."""
        from beeone_app.company.platform import DESK

        self.assertIn("company", DESK, "DESK must contain 'Компанія'")
        self.assertIn(
            "Economic Activity",
            DESK["company"],
            "Economic Activity must be registered in DESK['Компанія']",
        )

    def test_factory_unique_codes(self):
        """Два make_economic_activity() мають різні коди (NN.NN); parent=True створює батьківську групу (NN.N)."""
        doc1 = self._make_economic_activity()
        doc2 = self._make_economic_activity()

        self.assertNotEqual(doc1.code, doc2.code)
        self.assertNotEqual(doc1.name, doc2.name)

        # Клас за замовчуванням: формат NN.NN
        self.assertRegex(doc1.code, r"^\d{2}\.\d{2}$")
        self.assertRegex(doc2.code, r"^\d{2}\.\d{2}$")

        # parent=True створює групу NN.N
        child = self._make_economic_activity(parent=True)
        self.assertTrue(child.parent_kved)
        parent = frappe.get_doc("Economic Activity", child.parent_kved)
        self.assertTrue(parent.is_group)
        self.assertRegex(parent.code, r"^\d{2}\.\d$")
