# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2783 (F-390): the link queries of the forms filter catalogs by `deletion_mark: 0`, a permlevel 1 field readable only
by «Адміністратор». A user with the accounting roles but without «Адміністратор» must validate and search such links
(no 403), the marked items stay filtered out, and the permlevel 1 values do not become readable.
"""

from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.client import validate_link_and_fetch
from frappe.desk.search import search_link

from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_business_unit, make_organization

ROLES = ["Менеджер з продажу", "Комірник", "Бухгалтер-обліковець"]
WAREHOUSE_FILTERS = {"unit_type": ["in", ["warehouse", "retail_store"]], "deletion_mark": 0}


def validate(*args, **kwargs):
    """validate_link_and_fetch as the form calls it; it reads the method of the request (GET responses are cached)."""
    with patch.object(frappe.local, "request", SimpleNamespace(method="POST", path=""), create=True):
        return validate_link_and_fetch(*args, **kwargs)


def names(results) -> set:
    return {row["value"] for row in results}


class TestT2783LinkFilterDeletionMark(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(frappe.db.rollback)
        self.unit = make_business_unit()
        self.marked_unit = make_business_unit()
        self.org = make_organization()
        self.marked_org = make_organization()
        for doctype, name in (("Business Unit", self.marked_unit.name), ("Organization", self.marked_org.name)):
            frappe.db.set_value(doctype, name, "deletion_mark", 1)

    def cases(self):
        return (
            ("Business Unit", "warehouse", self.unit, self.marked_unit, WAREHOUSE_FILTERS),
            ("Organization", "organization", self.org, self.marked_org, {"deletion_mark": 0}),
        )

    def test_level_1_is_not_readable_by_the_roles(self):
        """The precondition of F-390: deletion_mark is permlevel 1 and the roles cannot read that level."""
        with self.as_user(ROLES):
            self.assertNotIn("Адміністратор", frappe.get_roles())
            for doctype, *_ in self.cases():
                self.assertEqual(frappe.get_meta(doctype).get_field("deletion_mark").permlevel, 1, doctype)
                self.assertNotIn(1, frappe.get_meta(doctype).get_permlevel_access("read"), doctype)

    def test_validate_link_and_fetch_with_the_deletion_mark_filter(self):
        """AC2: no PermissionError; the unmarked item is valid, the marked one is filtered out."""
        with self.as_user(ROLES):
            for doctype, link_fieldname, item, marked, filters in self.cases():
                with self.subTest(doctype=doctype):
                    kwargs = dict(reference_doctype="Sales Shipment", link_fieldname=link_fieldname)
                    self.assertEqual(
                        validate(doctype, item.name, filters=frappe.as_json(filters), **kwargs),
                        {"name": item.name},
                    )
                    self.assertEqual(
                        validate(doctype, marked.name, filters=frappe.as_json(filters), **kwargs), {}
                    )

    def test_search_link_with_the_deletion_mark_filter(self):
        """AC2: the link search of the field filters the marked items out without a 403."""
        with self.as_user(ROLES):
            for doctype, link_fieldname, item, marked, filters in self.cases():
                with self.subTest(doctype=doctype):
                    found = search_link(
                        doctype, item.title, filters=filters, page_length=50,
                        reference_doctype="Sales Shipment", link_fieldname=link_fieldname,
                    )
                    self.assertIn(item.name, names(found))
                    found = search_link(
                        doctype, marked.title, filters=filters, page_length=50,
                        reference_doctype="Sales Shipment", link_fieldname=link_fieldname,
                    )
                    self.assertNotIn(marked.name, names(found))

    def test_level_1_values_stay_unreadable(self):
        """AC3: the filter exemption does not let the roles select or fetch deletion_mark."""
        with self.as_user(ROLES):
            for doctype, link_fieldname, item, marked, filters in self.cases():
                with self.subTest(doctype=doctype):
                    rows = frappe.get_list(
                        doctype, filters={"name": marked.name}, fields=["name", "deletion_mark"],
                    )
                    self.assertTrue(all("deletion_mark" not in row for row in rows), rows)
                    rows = frappe.qb.get_query(
                        doctype, fields=["name", "deletion_mark"], filters={"name": marked.name},
                        ignore_permissions=False,
                    ).run(as_dict=True)
                    self.assertTrue(all("deletion_mark" not in row for row in rows), rows)
                    self.assertNotIn("deletion_mark", frappe.client.get_value(doctype, "deletion_mark", marked.name)
                                     or {})
                    # the document drops the unreadable value; as_dict then gives a Check its empty value 0
                    self.assertFalse(frappe.client.get(doctype, marked.name).get("deletion_mark"))
                    fetched = validate_link_and_fetch(
                        doctype, item.name, fields_to_fetch=["deletion_mark"], filters=frappe.as_json(filters),
                        reference_doctype="Sales Shipment", link_fieldname=link_fieldname,
                    )
                    self.assertNotIn("deletion_mark", fetched)
