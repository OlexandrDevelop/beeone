# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase

PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)


class TestKom012AttributeSet(HiveFirmTestCase):
    """Structure, permission, and factory contracts for KOM-012: Additional Attribute (набір реквізитів)."""

    def _json_path(self, folder: str) -> Path:
        return Path(__file__).resolve().parents[2] / "company" / "doctype" / folder / f"{folder}.json"

    def _doctype_json(self) -> dict:
        path = self._json_path("additional_attribute")
        self.assertTrue(path.is_file(), f"DocType 'Additional Attribute' JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _child_json(self) -> dict:
        path = self._json_path("additional_attribute_item")
        self.assertTrue(path.is_file(), f"Child DocType 'Additional Attribute Item' JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    @staticmethod
    def _fields(data: dict) -> dict:
        return {f["fieldname"]: f for f in data.get("fields", []) if f.get("fieldname")}

    def _make_set(self, *args, **kwargs):
        try:
            from beeone_app.tests.factories.company import make_additional_attribute
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_additional_attribute is missing: {exc}")
        return make_additional_attribute(*args, **kwargs)

    def _make_kind(self, **values):
        from beeone_app.tests.factories.company import make_additional_attribute_kind

        return make_additional_attribute_kind(**values)

    def _set_dict(self, **values) -> dict:
        from beeone_app.tests.factories import make_tag

        data = {"doctype": "Additional Attribute", "title": f"Набір {make_tag(6)}", "scope": "item"}
        data.update(values)
        return data

    def test_class_is_catalog(self):
        """Additional Attribute: модуль Company, наслідує HiveFirmCatalog, без ієрархії, title_field=title, пошук code,title."""
        data = self._doctype_json()
        self.assertEqual(data.get("name"), "Additional Attribute")
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        self.assertFalse(bool(data.get("is_tree")), "Additional Attribute must not be a tree")
        self.assertEqual(data.get("title_field"), "title")
        search_fields = [s.strip() for s in (data.get("search_fields") or "").split(",") if s.strip()]
        self.assertIn("code", search_fields)
        self.assertIn("title", search_fields)

        mod = importlib.import_module("beeone_app.company.doctype.additional_attribute.additional_attribute")
        controller_cls = getattr(mod, "AdditionalAttribute", None)
        self.assertIsNotNone(controller_cls, "Class AdditionalAttribute is missing")
        from beeone_app.core.catalog import HiveFirmCatalog

        self.assertTrue(issubclass(controller_cls, HiveFirmCatalog))

    def test_doctype_fields(self):
        """Є поля code, title, scope, comment, disabled, deletion_mark, predefined і ТЧ attributes з колонками."""
        data = self._doctype_json()
        fields = self._fields(data)

        expected = [
            # fieldname, fieldtypes, length, read_only, reqd
            ("code", ("Data",), 9, True, False),
            ("title", ("Data",), 100, False, True),
            ("scope", ("Select",), None, False, True),
            ("comment", ("Text", "Small Text", "Long Text"), None, False, False),
            ("disabled", ("Check",), None, False, False),
            ("deletion_mark", ("Check",), None, False, False),
            ("predefined", ("Check",), None, True, False),
        ]
        for fieldname, fieldtypes, length, read_only, reqd in expected:
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields, f"Field '{fieldname}' is missing in Additional Attribute")
                f = fields[fieldname]
                self.assertIn(f.get("fieldtype"), fieldtypes)
                if length is not None:
                    self.assertEqual(int(f.get("length") or 0), length)
                self.assertEqual(bool(f.get("read_only")), read_only)
                self.assertEqual(bool(f.get("reqd")), reqd)
        self.assertTrue(bool(fields["predefined"].get("hidden")), "predefined must be hidden")
        self.assertTrue(bool(fields["code"].get("unique")), "code must be unique")

        self.assertIn("attributes", fields)
        self.assertEqual(fields["attributes"].get("fieldtype"), "Table")
        self.assertEqual(fields["attributes"].get("options"), "Additional Attribute Item")

        child = self._child_json()
        self.assertEqual(child.get("name"), "Additional Attribute Item")
        self.assertEqual(str(child.get("module")).strip().lower(), "company")
        self.assertTrue(bool(child.get("istable")), "Additional Attribute Item must be a child table")
        cfields = self._fields(child)
        for fieldname, fieldtype in (
            ("attribute_kind", "Link"),
            ("required_in_set", "Check"),
            ("read_only", "Check"),
            ("section", "Data"),
        ):
            with self.subTest(column=fieldname):
                self.assertIn(fieldname, cfields, f"Column '{fieldname}' is missing")
                self.assertEqual(cfields[fieldname].get("fieldtype"), fieldtype)

    def test_attribute_kind_is_link_required(self):
        """attribute_kind — Link на Additional Attribute Kind, обов'язкова; рядок без виду не записується."""
        cfields = self._fields(self._child_json())
        self.assertIn("attribute_kind", cfields)
        self.assertEqual(cfields["attribute_kind"].get("fieldtype"), "Link")
        self.assertEqual(cfields["attribute_kind"].get("options"), "Additional Attribute Kind")
        self.assertTrue(bool(cfields["attribute_kind"].get("reqd")))

        doc = frappe.get_doc(self._set_dict(attributes=[{"required_in_set": 1}]))
        # the documented check of the set rows runs on save, before the generic mandatory check
        with self.assertRaisesRegex(frappe.ValidationError, "Не заповнено поле „Вид реквізиту“"):
            doc.insert(ignore_permissions=True)

    def test_scope_options_from_enum(self):
        """Опції scope = enums.options('attribute_scope'); недопустиме значення не записується."""
        from beeone_app.company import enums

        expected = [o.strip() for o in enums.options("attribute_scope").splitlines() if o.strip()]
        fields = self._fields(self._doctype_json())
        self.assertIn("scope", fields)
        actual = [o.strip() for o in (fields["scope"].get("options") or "").splitlines() if o.strip()]
        self.assertEqual(actual, expected)
        self.assertEqual(actual, ["item", "item_variant", "counterparty", "contract", "organization", "document"])

        doc = frappe.get_doc(self._set_dict(scope="no_such_scope"))
        with self.assertRaises(frappe.ValidationError):
            doc.insert(ignore_permissions=True)

    def test_section_length_50(self):
        """section довший за 50 символів не записується; рівно 50 — записується."""
        cfields = self._fields(self._child_json())
        self.assertIn("section", cfields)
        self.assertEqual(int(cfields["section"].get("length") or 0), 50)

        kind = self._make_kind()
        ok = frappe.get_doc(self._set_dict(attributes=[{"attribute_kind": kind.name, "section": "я" * 50}]))
        ok.insert(ignore_permissions=True)
        self.assertEqual(frappe.get_doc("Additional Attribute", ok.name).attributes[0].section, "я" * 50)

        too_long = frappe.get_doc(self._set_dict(attributes=[{"attribute_kind": kind.name, "section": "я" * 51}]))
        with self.assertRaises(frappe.ValidationError):
            too_long.insert(ignore_permissions=True)

    def test_permissions(self):
        """«Адміністратор» створює набір; «Керівник» читає, але створити/змінити не може."""
        base = self._make_set()
        with self.as_user(["Адміністратор"]):
            admin_doc = self._make_set()
            self.assertTrue(frappe.db.exists("Additional Attribute", admin_doc.name))
            admin_doc = frappe.get_doc("Additional Attribute", admin_doc.name)
            admin_doc.comment = "змінено адміністратором"
            admin_doc.save()

        with self.as_user(["Керівник"]):
            self.assertEqual(
                frappe.get_list("Additional Attribute", filters={"name": base.name}, pluck="name"),
                [base.name],
            )
            self.assertEqual(frappe.get_doc("Additional Attribute", base.name).name, base.name)

            with self.assertRaises(PERMISSION_ERRORS):
                self._make_set()
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.get_doc(self._set_dict()).insert()

            boss_doc = frappe.get_doc("Additional Attribute", base.name)
            boss_doc.comment = "зміна керівником"
            with self.assertRaises(PERMISSION_ERRORS):
                boss_doc.save()

    def test_deletion_mark_admin_only(self):
        """Позначка на видалення: «Адміністратор» ставить, «Керівник» — ні."""
        doc = self._make_set()
        with self.as_user(["Керівник"]):
            boss_doc = frappe.get_doc("Additional Attribute", doc.name)
            boss_doc.deletion_mark = 1
            with self.assertRaises(PERMISSION_ERRORS):
                boss_doc.save()

        with self.as_user(["Адміністратор"]):
            admin_doc = frappe.get_doc("Additional Attribute", doc.name)
            admin_doc.deletion_mark = 1
            admin_doc.save()
        self.assertEqual(frappe.db.get_value("Additional Attribute", doc.name, "deletion_mark"), 1)

    def test_desk_entry(self):
        """Additional Attribute є в DESK['Адміністрування']."""
        from beeone_app.company import platform

        items = platform.DESK.get("company", [])
        names = [i["doctype"] if isinstance(i, dict) else i for i in items]
        self.assertIn("Additional Attribute", names)
        self.assertIn("Additional Attribute Kind", names, "existing KOM-011 entry must stay")

    def test_factory_defaults(self):
        """make_additional_attribute() повертає збережений набір: scope='item', унікальний title, порожня ТЧ."""
        first = self._make_set()
        second = self._make_set()
        self.assertEqual(first.doctype, "Additional Attribute")
        self.assertTrue(frappe.db.exists("Additional Attribute", first.name))
        self.assertEqual(first.scope, "item")
        self.assertTrue(first.title)
        self.assertNotEqual(first.title, second.title)
        self.assertEqual(len(first.get("attributes") or []), 0)
        self.assertTrue(first.code)
        self.assertLessEqual(len(first.code), 9)

    def test_factory_with_kinds(self):
        """make_additional_attribute(kinds=[k1, k2]) має 2 рядки ТЧ у порядку; kinds приймає документи й імена."""
        try:
            from beeone_app.tests.factories.company import make_additional_attribute  # noqa: F401
        except (ImportError, AttributeError) as exc:
            self.fail(f"Factory make_additional_attribute is missing: {exc}")
        k1, k2 = self._make_kind(), self._make_kind()
        doc = self._make_set(kinds=[k1, k2])
        loaded = frappe.get_doc("Additional Attribute", doc.name)
        self.assertEqual([r.attribute_kind for r in loaded.attributes], [k1.name, k2.name])

        doc_reversed = self._make_set(kinds=[k2.name, k1.name])
        loaded = frappe.get_doc("Additional Attribute", doc_reversed.name)
        self.assertEqual([r.attribute_kind for r in loaded.attributes], [k2.name, k1.name])
