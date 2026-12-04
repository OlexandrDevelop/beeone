# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Business Unit"
ALL_ROLES = [
    "Керівник",
    "Менеджер з продажу",
    "Закупівельник",
    "Комірник",
    "Касир",
    "Бухгалтер-обліковець",
    "Адміністратор",
]
SUBSECTION = "Організації, підрозділи, склади"


class TestKom006BusinessUnitStructure(HiveFirmTestCase):
    """Structure, autonumbering, permission, desk and factory contracts for KOM-006: Business Unit."""

    # ------------------------------------------------------------------ helpers

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = self._app_root() / "company" / "doctype" / "business_unit" / "business_unit.json"
        self.assertTrue(path.is_file(), f"DocType 'Business Unit' JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _options(self, fieldname):
        field = self._fields()[fieldname]
        return [o.strip() for o in (field.get("options") or "").split("\n") if o.strip()]

    def _factory(self, name):
        try:
            module = importlib.import_module("beeone_app.tests.factories.company")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.company cannot be imported: {exc}")
        fn = getattr(module, name, None)
        self.assertIsNotNone(fn, f"Factory helper {name} is missing")
        return fn

    def _make_business_unit(self, **values):
        return self._factory("make_business_unit")(**values)

    def _values(self, **overrides):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType Business Unit is not installed")
        values = {
            "doctype": DOCTYPE,
            "title": "Склад тест " + frappe.generate_hash(length=6),
            "unit_type": "warehouse",
        }
        values.update(overrides)
        return values

    def _insert_raw(self, **overrides):
        return frappe.get_doc(self._values(**overrides)).insert(ignore_permissions=True)

    # ------------------------------------------------------------------ structure

    def test_doctype_fields(self):
        """Усі поля п. 1 є із заявленими типами й довжинами."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        fields = self._fields()

        expected = {
            "code": ("Data", 9),
            "title": ("Data", 100),
            "parent_business_unit": ("Link", None),
            "is_group": ("Check", None),
            "unit_type": ("Select", None),
            "retail_point_kind": ("Select", None),
            "retail_price_type": ("Link", None),
            "use_order_scheme": ("Check", None),
            "order_scheme_from": ("Date", None),
            "use_bins": ("Check", None),
            "address": ("Text", None),
            "comment": ("Text", None),
            "deletion_mark": ("Check", None),
        }
        for fieldname, (fieldtype, length) in expected.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields, f"Field '{fieldname}' is missing")
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
                if length is not None:
                    self.assertEqual(int(fields[fieldname].get("length") or 0), length)

        self.assertTrue(bool(fields["code"].get("read_only")), "code must be read-only")
        self.assertTrue(bool(fields["title"].get("reqd")), "title must be required")
        # «за умовою» обов'язковість у структурі не ставиться
        for fieldname in ("unit_type", "retail_point_kind", "retail_price_type", "order_scheme_from"):
            with self.subTest(conditional=fieldname):
                self.assertFalse(bool(fields[fieldname].get("reqd")), f"{fieldname} must not be required")
        self.assertIn(
            "use_order_scheme",
            fields["order_scheme_from"].get("depends_on") or "",
            "order_scheme_from must be visible only when use_order_scheme is set",
        )
        self.assertEqual(int(fields["deletion_mark"].get("permlevel") or 0), 1)

    def test_title_and_search_fields(self):
        """title_field = title, search_fields = title,code; контролер — HiveFirmCatalog."""
        data = self._doctype_json()
        self.assertEqual(data.get("title_field"), "title")
        search = [s.strip() for s in (data.get("search_fields") or "").split(",") if s.strip()]
        self.assertEqual(search, ["title", "code"])

        try:
            mod = importlib.import_module("beeone_app.company.doctype.business_unit.business_unit")
        except ImportError as exc:
            self.fail(f"Business Unit controller module is missing: {exc}")
        from beeone_app.core.catalog import HiveFirmCatalog

        cls = getattr(mod, "BusinessUnit", None)
        self.assertIsNotNone(cls, "Class BusinessUnit is missing")
        self.assertTrue(issubclass(cls, HiveFirmCatalog))

    def test_catalog_has_groups_no_owner(self):
        """Запис Catalog: has_groups, без власника; організації в полях немає."""
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType Business Unit is not installed")
        rows = frappe.get_all(
            "Catalog",
            filters={"catalog_doctype": DOCTYPE},
            fields=["has_groups", "has_owner_hierarchy"],
        )
        self.assertEqual(len(rows), 1, "Catalog record for Business Unit is missing")
        self.assertTrue(rows[0].has_groups)
        self.assertFalse(rows[0].has_owner_hierarchy)
        fields = self._fields()
        self.assertNotIn("organization", fields)
        self.assertFalse([f for f in fields.values() if f.get("options") == "Organization"])

    def test_no_child_tables(self):
        """Табличних частин немає."""
        tables = [
            f for f in self._doctype_json().get("fields", []) if f.get("fieldtype") in ("Table", "Table MultiSelect")
        ]
        self.assertEqual(tables, [])

    def test_unit_type_options(self):
        self.assertEqual(self._options("unit_type"), ["warehouse", "retail_store", "department"])

    def test_retail_point_kind_options(self):
        self.assertEqual(self._options("retail_point_kind"), ["automated", "non_automated"])

    def test_retail_price_type_links_to_price_type(self):
        field = self._fields()["retail_price_type"]
        self.assertEqual(field.get("fieldtype"), "Link")
        self.assertEqual(field.get("options"), "Price Type")

    def test_parent_links_to_self(self):
        field = self._fields()["parent_business_unit"]
        self.assertEqual(field.get("fieldtype"), "Link")
        self.assertEqual(field.get("options"), DOCTYPE)

    # ------------------------------------------------------------------ autonumbering

    def test_code_autonumber(self):
        """Перші дві одиниці: 00000001, 00000002; name == code."""
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType Business Unit is not installed")
        frappe.db.delete(DOCTYPE)
        first = self._make_business_unit()
        second = self._make_business_unit()
        self.assertEqual(first.code, "00000001")
        self.assertEqual(first.name, first.code)
        self.assertEqual(second.code, "00000002")
        self.assertEqual(second.name, second.code)
        self.assertTrue(frappe.db.exists(DOCTYPE, "00000001"))

    def test_group_without_type_saves(self):
        """Група без unit_type записується."""
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType Business Unit is not installed")
        doc = frappe.get_doc(
            {"doctype": DOCTYPE, "title": "Група " + frappe.generate_hash(length=6), "is_group": 1}
        ).insert(ignore_permissions=True)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertFalse(doc.unit_type)

    # ------------------------------------------------------------------ permissions

    def test_permissions(self):
        """«Керівник» створює; «Комірник» читає, але запис → PermissionError; усі 7 ролей читають."""
        with self.as_user(["Керівник"]):
            doc = self._make_business_unit()
            self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

        for role in ALL_ROLES:
            with self.subTest(role=role):
                with self.as_user([role]):
                    self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=doc.name))
                    names = frappe.get_list(DOCTYPE, filters={"name": doc.name}, pluck="name")
                    self.assertEqual(names, [doc.name])

        with self.as_user(["Комірник"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_doc(self._values()).insert()
            keeper_doc = frappe.get_doc(DOCTYPE, doc.name)
            keeper_doc.address = "змінено комірником"
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                keeper_doc.save()

    def test_deletion_mark_only_administrator(self):
        """«Адміністратор» ставить deletion_mark = 1; для «Керівника» поле не змінюється (permlevel)."""
        doc = self._make_business_unit()

        with self.as_user(["Керівник"]):
            boss_doc = frappe.get_doc(DOCTYPE, doc.name)
            boss_doc.deletion_mark = 1
            boss_doc.address = "адреса"
            boss_doc.save()
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark")), 0)

        with self.as_user(["Адміністратор"]):
            admin_doc = frappe.get_doc(DOCTYPE, doc.name)
            admin_doc.deletion_mark = 1
            admin_doc.save()
        self.assertEqual(int(frappe.db.get_value(DOCTYPE, doc.name, "deletion_mark")), 1)

    # ------------------------------------------------------------------ platform

    def test_desk_item(self):
        """Business Unit у підрозділі «Організації, підрозділи, склади» розділу «Компанія»."""
        from beeone_app.company.platform import DESK

        found = False
        for item in DESK["company"]:
            if item == DOCTYPE:
                self.fail("Business Unit must be placed in the subsection, not directly in the section")
            if isinstance(item, dict) and (item.get("doctype") or item.get("target")) == DOCTYPE:
                found = (item.get("subsection") or item.get("group")) == SUBSECTION
        self.assertTrue(found, f"Business Unit must be in DESK['Компанія'] subsection '{SUBSECTION}'")

        from beeone_app.core.desk import get_desk_sections

        with self.as_user(["Касир"]):
            items = get_desk_sections(user=frappe.session.user).get("company", [])
        mine = [i for i in items if i.get("doctype") == DOCTYPE]
        self.assertTrue(mine, "Business Unit is not visible to a user with read permission")
        self.assertEqual(mine[0].get("subsection"), SUBSECTION)

    def test_not_in_change_log(self):
        """CHANGE_LOG не змінюється: Business Unit у ньому немає."""
        from beeone_app.company import platform

        self.assertNotIn(DOCTYPE, getattr(platform, "CHANGE_LOG", []))

    # ------------------------------------------------------------------ factory

    def test_make_business_unit_variants(self):
        """Фабрика створює склад, магазин (з retail_point_kind = automated і видом цін) і групу."""
        warehouse = self._make_business_unit()
        self.assertEqual(warehouse.unit_type, "warehouse")
        self.assertTrue(warehouse.title.startswith("Склад "))
        self.assertFalse(int(warehouse.is_group or 0))

        store = self._make_business_unit(unit_type="retail_store")
        self.assertEqual(store.unit_type, "retail_store")
        self.assertEqual(store.retail_point_kind, "automated")
        self.assertTrue(store.retail_price_type)
        self.assertTrue(frappe.db.exists("Price Type", store.retail_price_type))

        group = self._make_business_unit(is_group=1)
        self.assertTrue(int(group.is_group))
        self.assertFalse(group.unit_type)
        self.assertTrue(frappe.db.exists(DOCTYPE, group.name))

        child = self._make_business_unit(parent_business_unit=group.name)
        self.assertEqual(child.parent_business_unit, group.name)

    # ------------------------------------------------------------------ translations

    def test_uk_labels(self):
        """_('Business Unit') = «Структурна одиниця»; retail_store = «Роздрібний магазин»; мітки полів перекладені."""
        csv_path = self._app_root() / "company" / "translations" / "uk.csv"
        with csv_path.open(encoding="utf-8", newline="") as stream:
            mapping = {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}

        self.assertEqual(mapping.get(DOCTYPE), "Структурна одиниця")
        for value, label in (
            ("warehouse", "Склад"),
            ("retail_store", "Роздрібний магазин"),
            ("department", "Підрозділ"),
            ("automated", "Автоматизована"),
            ("non_automated", "Неавтоматизована"),
        ):
            with self.subTest(option=value):
                self.assertEqual(mapping.get(value), label)

        for fieldname, field in self._fields().items():
            if field.get("label") and field.get("fieldtype") not in ("Section Break", "Column Break"):
                with self.subTest(label_of=fieldname):
                    self.assertTrue(mapping.get(field["label"]), f"No uk translation for label '{field['label']}'")

        previous = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        try:
            self.assertEqual(frappe._(DOCTYPE, context="company"), "Структурна одиниця")
            self.assertEqual(frappe._("retail_store", context="company"), "Роздрібний магазин")
        finally:
            if previous:
                frappe.local.lang = previous
