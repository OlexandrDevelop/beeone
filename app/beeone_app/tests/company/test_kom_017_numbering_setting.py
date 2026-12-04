# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib

import frappe
from beeone_app.tests.base import HiveFirmTestCase, desk_names

TEST_DOCTYPE = "HF Test Numbered Doc"


def _ensure_test_doctype():
    """Test document type numbered by the platform numbering mechanism."""
    if frappe.db.exists("DocType", TEST_DOCTYPE):
        return
    frappe.get_doc(
        {
            "doctype": "DocType",
            "name": TEST_DOCTYPE,
            "module": "Company",
            "custom": 1,
            "autoname": "numbering",
            "fields": [
                {"fieldname": "title", "fieldtype": "Data", "label": "Title"},
                {"fieldname": "posting_date", "fieldtype": "Date", "label": "Posting Date"},
            ],
            "permissions": [{"role": "System Manager", "read": 1, "write": 1, "create": 1}],
        }
    ).insert(ignore_permissions=True)


class TestKom017NumberingSetting(HiveFirmTestCase):
    """Structure, permission and factory contracts for KOM-017: Numbering Setting
    (docs/компанія/нумерація.md, tasks/компанія/KOM-017-нумерація-документів.md)."""

    def setUp(self):
        super().setUp()
        _ensure_test_doctype()

    def _field(self, fieldname):
        field = frappe.get_meta("Numbering Setting").get_field(fieldname)
        self.assertIsNotNone(field, f"Field '{fieldname}' is missing in Numbering Setting")
        return field

    def _numbering_module(self):
        try:
            return importlib.import_module(
                "beeone_app.company.doctype.numbering_setting.numbering_setting"
            )
        except ImportError as exc:
            self.fail(f"Numbering Setting HiveFirm module is missing: {exc}")

    def test_fields_and_defaults(self):
        """Усі поля існують з типами зі специфікації; значення за замовчуванням."""
        expected = {
            "ref_doctype": ("Link", "DocType"),
            "scope": ("Data", None),
            "scope_field": ("Data", None),
            "date_field": ("Data", None),
            "prefix": ("Data", None),
            "separator": ("Data", None),
            "digits": ("Int", None),
            "scope_chars": ("Int", None),
            "reset": ("Select", None),
            "setting_key": ("Data", None),
        }
        for fieldname, (fieldtype, options) in expected.items():
            with self.subTest(fieldname=fieldname):
                field = self._field(fieldname)
                self.assertEqual(field.fieldtype, fieldtype)
                if options:
                    self.assertEqual(field.options, options)

        lengths = {"scope": 140, "scope_field": 140, "date_field": 140, "prefix": 50, "separator": 5, "setting_key": 140}
        for fieldname, length in lengths.items():
            with self.subTest(length=fieldname):
                self.assertEqual(int(self._field(fieldname).length or 140), length)

        self.assertTrue(self._field("ref_doctype").reqd)
        self.assertTrue(self._field("digits").reqd)
        self.assertTrue(self._field("reset").reqd)

        doc = frappe.new_doc("Numbering Setting")
        self.assertEqual(doc.separator, "-")
        self.assertEqual(int(doc.digits), 8)
        self.assertEqual(int(doc.scope_chars or 0), 0)
        self.assertEqual(doc.reset, "yearly")

    def test_reset_options_from_enum(self):
        """reset: never, yearly, monthly — з переліку numbering_reset."""
        from beeone_app.company import enums

        options = [o for o in (self._field("reset").options or "").split("\n") if o]
        self.assertEqual(options, ["never", "yearly", "monthly"])
        self.assertEqual("\n".join(options), enums.options("numbering_reset"))

    def test_setting_key_hidden_readonly_unique(self):
        field = self._field("setting_key")
        self.assertTrue(field.hidden)
        self.assertTrue(field.read_only)
        self.assertTrue(field.unique)

    def test_one_rule_per_doctype_and_scope(self):
        """Правило одне на пару (ref_doctype, scope) через setting_key."""
        first = self._make(scope="ORG-A")
        self.assertEqual(first.setting_key, f"{TEST_DOCTYPE}:ORG-A")
        with self.assertRaises(frappe.ValidationError):
            self._make(scope="ORG-A")
        # інша область — окреме правило
        self._make(scope="ORG-B")

    def test_permissions_admin_only_writes(self):
        """«Адміністратор» створює; «Бухгалтер» читає, але не створює."""
        with self.as_user(["Адміністратор"]):
            doc = frappe.get_doc(self._values(scope="ADM")).insert()
            self.assertTrue(frappe.db.exists("Numbering Setting", doc.name))
            self.assertTrue(frappe.has_permission("Numbering Setting", "write", doc=doc))
        with self.as_user(["Бухгалтер"]):
            self.assertTrue(frappe.has_permission("Numbering Setting", "read"))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_doc(self._values(scope="ACC")).insert()
            self.assertFalse(frappe.has_permission("Numbering Setting", "write"))

    def test_ensure_fields_idempotent(self):
        module = self._numbering_module()
        self.assertTrue(callable(getattr(module, "ensure_fields", None)), "ensure_fields() is missing")
        module.ensure_fields()
        before = frappe.get_all("Custom Field", filters={"dt": "Numbering Setting"}, pluck="name")
        module.ensure_fields()
        after = frappe.get_all("Custom Field", filters={"dt": "Numbering Setting"}, pluck="name")
        self.assertEqual(sorted(before), sorted(after))

    def test_desk_entry(self):
        from beeone_app.company import platform

        self.assertIn("Numbering Setting", desk_names(platform.DESK.get("company", [])))

    def test_factory(self):
        try:
            from beeone_app.tests.factories.company import make_numbering_setting
        except ImportError as exc:
            self.fail(f"Factory make_numbering_setting is missing: {exc}")
        doc = make_numbering_setting()
        self.assertEqual(doc.doctype, "Numbering Setting")
        self.assertTrue(frappe.db.exists("Numbering Setting", doc.name))
        self.assertEqual(doc.ref_doctype, TEST_DOCTYPE)
        self.assertEqual(doc.prefix, "ТЕСТ")
        self.assertEqual(int(doc.digits), 8)
        self.assertEqual(doc.reset, "yearly")

    def _values(self, **values):
        data = {
            "doctype": "Numbering Setting",
            "ref_doctype": TEST_DOCTYPE,
            "prefix": "ТЕСТ",
            "digits": 8,
            "reset": "yearly",
        }
        data.update(values)
        if data.get("scope") and "scope_field" not in values:
            # a rule with an area names the field the area is taken from: «Вкажіть поле області»
            data["scope_field"] = "title"
        return data

    def _make(self, **values):
        return frappe.get_doc(self._values(**values)).insert(ignore_permissions=True)
