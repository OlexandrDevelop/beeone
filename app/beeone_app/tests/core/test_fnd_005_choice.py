# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Acceptance tests for FND-005 choice filters and server-side validation."""

import unittest

try:
    import frappe
    from frappe.tests.utils import FrappeTestCase
except (ImportError, ModuleNotFoundError):
    frappe = None

    class FrappeTestCase(unittest.TestCase):
        pass

try:
    from beeone_app.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    HiveFirmTestCase = None

_BaseClass = HiveFirmTestCase or FrappeTestCase


class TestFnd005Choice(_BaseClass):
    TEST_DOCTYPE = "HF FND005 Choice Test"
    ROW_DOCTYPE = "HF FND005 Choice Row"
    REF_DOCTYPE = "HF FND005 Choice Ref"
    CHOICE_MESSAGE = 'Reference "{значення}" is not allowed'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if frappe is None:
            return
        cls._cleanup()
        cls._create_doctype(cls.REF_DOCTYPE, [
            {"fieldname": "deletion_mark", "label": "Deletion Mark", "fieldtype": "Check"},
            {"fieldname": "is_group", "label": "Is Group", "fieldtype": "Check"},
            {"fieldname": "category", "label": "Category", "fieldtype": "Data"},
        ])
        cls._create_doctype(cls.ROW_DOCTYPE, [
            {"fieldname": "selector", "label": "Selector", "fieldtype": "Data"},
            {"fieldname": "reference", "label": "Reference", "fieldtype": "Link", "options": cls.REF_DOCTYPE},
        ], istable=1)
        cls._create_doctype(cls.TEST_DOCTYPE, [
            {"fieldname": "selector", "label": "Selector", "fieldtype": "Data"},
            {"fieldname": "reference", "label": "Reference", "fieldtype": "Link", "options": cls.REF_DOCTYPE},
            {"fieldname": "open_reference", "label": "Open Reference", "fieldtype": "Link", "options": cls.REF_DOCTYPE},
            {"fieldname": "items", "label": "Items", "fieldtype": "Table", "options": cls.ROW_DOCTYPE},
        ])
        from beeone_app.core.choice import choice

        @choice(cls.TEST_DOCTYPE, "reference", message=cls.CHOICE_MESSAGE)
        def _header_choice(doc, row=None):
            value = doc.get("selector") if isinstance(doc, dict) else doc.selector
            return {"category": value}

        @choice(cls.TEST_DOCTYPE, "items.reference", message=cls.CHOICE_MESSAGE)
        def _row_choice(doc, row=None):
            value = row.get("selector") if isinstance(row, dict) else row.selector
            return {"category": value}

        @choice(cls.TEST_DOCTYPE, "open_reference", message=cls.CHOICE_MESSAGE, allow_groups=True)
        def _groups_allowed(doc, row=None):
            return {}

    @classmethod
    def tearDownClass(cls):
        if frappe is not None:
            cls._cleanup()
        super().tearDownClass()

    @classmethod
    def _create_doctype(cls, name, fields, istable=False):
        if frappe.db.exists("DocType", name):
            return
        doc = frappe.get_doc({
            "doctype": "DocType", "name": name, "module": "Core", "custom": 1,
            "istable": int(istable), "fields": fields,
            "permissions": [] if istable else [
                {"role": "System Manager", "read": 1, "write": 1, "create": 1, "delete": 1}
            ],
        })
        doc.insert(ignore_permissions=True)

    @classmethod
    def _cleanup(cls):
        for name in (cls.TEST_DOCTYPE, cls.ROW_DOCTYPE, cls.REF_DOCTYPE):
            if frappe.db.exists("DocType", name):
                try:
                    frappe.delete_doc("DocType", name, force=True, ignore_permissions=True)
                except Exception:
                    pass

    def _require_runtime(self):
        if frappe is None:
            self.skipTest("Run through dev/test.sh with the Frappe test site")
        from beeone_app.core import api
        return api

    def _ref(self, category, **extra):
        values = {"doctype": self.REF_DOCTYPE, "category": category, **extra}
        doc = frappe.get_doc(values)
        doc.insert(ignore_permissions=True)
        return doc.name

    def test_choice_filters_in_query(self):
        api = self._require_runtime()
        filters = api.choice_filters({"doctype": self.TEST_DOCTYPE, "selector": "stock"}, "reference")
        self.assertEqual(filters, {"category": "stock"})

    def test_server_rejects_value_outside_filter(self):
        self._require_runtime()
        allowed = self._ref("stock")
        denied = self._ref("service")
        doc = frappe.get_doc({"doctype": self.TEST_DOCTYPE, "selector": "stock", "reference": denied})
        with self.assertRaises(Exception) as error:
            doc.insert(ignore_permissions=True)
        self.assertIn(denied, str(error.exception))
        self.assertIn("not allowed", str(error.exception))
        self.assertTrue(frappe.db.exists(self.REF_DOCTYPE, allowed))

    def test_server_accepts_value_in_filter(self):
        self._require_runtime()
        allowed = self._ref("stock")
        doc = frappe.get_doc({"doctype": self.TEST_DOCTYPE, "selector": "stock", "reference": allowed})
        doc.insert(ignore_permissions=True)
        self.assertTrue(frappe.db.exists(self.TEST_DOCTYPE, doc.name))

    def test_child_column_filter_uses_row(self):
        api = self._require_runtime()
        filters = api.choice_filters(
            {"doctype": self.TEST_DOCTYPE, "items": [{"selector": "stock"}]},
            "items.reference", row_name=None,
        )
        self.assertEqual(filters, {"category": "stock"})

    def test_marked_for_deletion_not_offered(self):
        api = self._require_runtime()
        marked = self._ref("stock", deletion_mark=1)
        filters = api.choice_filters({"doctype": self.TEST_DOCTYPE, "selector": "stock"}, "reference")
        self.assertEqual(filters.get("deletion_mark"), 0)
        self.assertFalse(frappe.db.exists(self.REF_DOCTYPE, {**filters, "name": marked}))

    def test_new_reference_to_marked_rejected(self):
        self._require_runtime()
        marked = self._ref("stock", deletion_mark=1)
        doc = frappe.get_doc({"doctype": self.TEST_DOCTYPE, "selector": "stock", "reference": marked})
        with self.assertRaises(Exception) as error:
            doc.insert(ignore_permissions=True)
        self.assertIn("позначено на видалення", str(error.exception))

    def test_existing_reference_to_marked_kept(self):
        self._require_runtime()
        ref = self._ref("stock")
        doc = frappe.get_doc({"doctype": self.TEST_DOCTYPE, "selector": "stock", "reference": ref})
        doc.insert(ignore_permissions=True)
        frappe.db.set_value(self.REF_DOCTYPE, ref, "deletion_mark", 1)
        doc.reload()
        doc.selector = "stock"
        doc.save(ignore_permissions=True)
        self.assertEqual(doc.reference, ref)

    def test_group_not_selectable(self):
        self._require_runtime()
        group = self._ref("stock", is_group=1)
        doc = frappe.get_doc({"doctype": self.TEST_DOCTYPE, "selector": "stock", "reference": group})
        with self.assertRaises(Exception) as error:
            doc.insert(ignore_permissions=True)
        self.assertIn("Не можна вибрати групу", str(error.exception))

        allowed = frappe.get_doc({"doctype": self.TEST_DOCTYPE, "open_reference": group})
        allowed.insert(ignore_permissions=True)
        self.assertEqual(allowed.open_reference, group)


if __name__ == "__main__":
    unittest.main()
