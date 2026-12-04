"""Regression for documented disabled vs deletion_mark catalogs.

SQL projection is checked explicitly; full Discount Type integration tests
exercise real PostgreSQL with no deletion_mark column.
"""
from unittest.mock import patch
import frappe
from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.tests.base import HiveFirmTestCase


class TestCatalogDeletionContract(HiveFirmTestCase):
    def document(self, **values):
        doc = HiveFirmCatalog({"doctype": "Discount Type", "name": "test", **values})
        doc.flags.in_insert = False
        doc.__islocal = False
        return doc

    def test_no_predefined_metadata_does_not_read_missing_column(self):
        doc = self.document()
        with patch("frappe.beeone.catalog_meta.get_catalog", return_value=None), patch.object(frappe.db, "get_value", side_effect=AssertionError("Unexpected query")):
            doc._check_predefined_protection()

    def test_predefined_projection_only_reads_declared_field(self):
        doc = self.document(comment="preset")
        with patch("frappe.beeone.catalog_meta.get_catalog", return_value=frappe._dict(predefined_field="comment")), patch.object(frappe.db, "get_value", return_value=frappe._dict(comment="preset")) as query:
            doc._check_predefined_protection()
        self.assertEqual(query.call_args.args[2], ["comment"])

    def test_both_deletion_field_names_protect_predefined_elements(self):
        for field in ["deletion_mark", "disabled"]:
            with self.subTest(field=field):
                doc = self.document(comment="preset", **{field: 1})
                with patch("frappe.beeone.catalog_meta.get_catalog", return_value=frappe._dict(predefined_field="comment")), patch.object(frappe.db, "get_value", return_value=frappe._dict(comment="preset")):
                    with self.assertRaises(frappe.ValidationError):
                        doc._check_predefined_protection()

    def test_cannot_change_predefined_id(self):
        doc = self.document(comment="changed")
        with patch("frappe.beeone.catalog_meta.get_catalog", return_value=frappe._dict(predefined_field="comment")), patch.object(frappe.db, "get_value", return_value=frappe._dict(comment="preset")):
            with self.assertRaises(frappe.ValidationError):
                doc._check_predefined_protection()
