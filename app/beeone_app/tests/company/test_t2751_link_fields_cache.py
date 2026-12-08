# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Fast «is the catalog entry used» check (T-2751).

- is_used stops at the first reference outside `ignore` and does not query the ignored sources;
- the map «doctype → Link fields» is kept in the site cache and follows a change of meta
  (a new DocType, a Custom Field, a deleted DocType, a rollback);
- the onload of Organization / Bank Account gives the same values as the full check.
"""

from unittest.mock import patch

import frappe

from beeone_app.company import utils
from beeone_app.company.doctype.organization.organization import OWN_RECORDS
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_bank_account, make_organization

REF_DOCTYPE = "HF Test Ref T2751"
CUSTOM_FIELD_DOCTYPE = "Note"


def _make_ref_doctype():
    """A custom DocType with the Link fields `organization` and `bank_account`."""
    if frappe.db.exists("DocType", REF_DOCTYPE):
        frappe.delete_doc("DocType", REF_DOCTYPE, force=True, ignore_permissions=True)
    frappe.get_doc({
        "doctype": "DocType", "name": REF_DOCTYPE, "module": "Company", "custom": 1, "autoname": "hash",
        "permissions": [{"role": "System Manager", "read": 1, "write": 1, "create": 1}],
        "fields": [
            {"fieldname": "organization", "fieldtype": "Link", "label": "Organization", "options": "Organization"},
            {"fieldname": "bank_account", "fieldtype": "Link", "label": "Bank Account", "options": "Bank Account"},
        ],
    }).insert(ignore_permissions=True)


class TestLinkFieldsCache(BeeOneTestCase):
    def test_is_used_stops_at_first_reference(self):
        links = [("Source A", "organization"), ("Source B", "organization"), ("Source C", "organization")]
        calls = []

        def exists(doctype, filters=None, *args, **kwargs):
            calls.append(doctype)
            return doctype in ("Source B", "Source C")

        with patch.object(utils, "link_fields", return_value=links), patch.object(frappe.db, "exists", exists):
            self.assertTrue(utils.is_used("Organization", "X"))
            self.assertEqual(calls, ["Source A", "Source B"])

            calls.clear()
            self.assertEqual(utils.used_in("Organization", "X"), ["Source B", "Source C"])
            self.assertEqual(calls, ["Source A", "Source B", "Source C"])

    def test_is_used_does_not_query_ignored_sources(self):
        links = [("Source A", "organization"), ("Source B", "organization"), ("Source B", "parent_org")]
        calls = []

        def exists(doctype, filters=None, *args, **kwargs):
            calls.append(doctype)
            return True

        with patch.object(utils, "link_fields", return_value=links), patch.object(frappe.db, "exists", exists):
            self.assertTrue(utils.is_used("Organization", "X", ignore=("Source A",)))
            self.assertEqual(calls, ["Source B"])
            calls.clear()
            self.assertFalse(utils.is_used("Organization", "X", ignore=("Source A", "Source B")))
            self.assertEqual(calls, [])

    def test_map_is_cached(self):
        utils.link_fields("Organization")
        with patch.object(frappe, "get_meta", side_effect=AssertionError("map rebuilt")), patch.object(
            frappe, "get_all", side_effect=AssertionError("map rebuilt")
        ):
            links = utils.link_fields("Organization")
        self.assertIn(("Accounting Policy", "organization"), links)
        self.assertTrue(all(source not in utils.USAGE_EXCLUDED for source, _ in links))

    def test_map_follows_new_and_deleted_doctype(self):
        self.assertNotIn((REF_DOCTYPE, "organization"), utils.link_fields("Organization"))
        _make_ref_doctype()
        self.assertIn((REF_DOCTYPE, "organization"), utils.link_fields("Organization"))
        frappe.delete_doc("DocType", REF_DOCTYPE, force=True, ignore_permissions=True)
        self.assertNotIn((REF_DOCTYPE, "organization"), utils.link_fields("Organization"))

    def test_map_follows_custom_field(self):
        fieldname = "t2751_organization"
        self.assertNotIn((CUSTOM_FIELD_DOCTYPE, fieldname), utils.link_fields("Organization"))
        frappe.get_doc({
            "doctype": "Custom Field", "dt": CUSTOM_FIELD_DOCTYPE, "fieldname": fieldname, "label": "T2751 Organization",
            "fieldtype": "Link", "options": "Organization",
        }).insert(ignore_permissions=True)
        self.assertIn((CUSTOM_FIELD_DOCTYPE, fieldname), utils.link_fields("Organization"))

    def test_map_is_dropped_on_rollback(self):
        _make_ref_doctype()
        self.assertIn((REF_DOCTYPE, "organization"), utils.link_fields("Organization"))
        frappe.db.rollback()
        self.assertFalse(frappe.db.exists("DocType", REF_DOCTYPE))
        self.assertNotIn((REF_DOCTYPE, "organization"), utils.link_fields("Organization"))
        # the table of the rolled back DocType is gone: the check must not query it
        self.assertFalse(utils.is_used("Organization", make_organization().name, ignore=OWN_RECORDS))

    def test_organization_onload_matches_full_check(self):
        org = make_organization()
        doc = frappe.get_doc("Organization", org.name)
        doc.run_method("onload")
        self.assertIs(doc.get_onload("has_documents"), False)
        self.assertTrue(set(utils.used_in("Organization", org.name)) <= set(OWN_RECORDS))

        _make_ref_doctype()
        frappe.get_doc({"doctype": REF_DOCTYPE, "organization": org.name}).insert(ignore_permissions=True)
        doc = frappe.get_doc("Organization", org.name)
        doc.run_method("onload")
        self.assertIs(doc.get_onload("has_documents"), True)
        self.assertIn(REF_DOCTYPE, utils.used_in("Organization", org.name))

    def test_bank_account_onload_is_used(self):
        account = make_bank_account()
        _make_ref_doctype()
        self.assertIn((REF_DOCTYPE, "bank_account"), utils.link_fields("Bank Account"))
        used = bool(utils.used_in("Bank Account", account.name))
        doc = frappe.get_doc("Bank Account", account.name)
        doc.run_method("onload")
        self.assertIs(doc.get_onload("is_used"), used)

        frappe.get_doc({"doctype": REF_DOCTYPE, "bank_account": account.name}).insert(ignore_permissions=True)
        doc = frappe.get_doc("Bank Account", account.name)
        doc.run_method("onload")
        self.assertIs(doc.get_onload("is_used"), True)
