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


CUSTOM_FIELD = "t2751_organization"


def _drop_ref_doctype():
    if frappe.db.exists("DocType", REF_DOCTYPE):
        frappe.delete_doc("DocType", REF_DOCTYPE, force=True, ignore_permissions=True)
        frappe.db.commit()  # the table was committed by its DDL: a rollback would bring it back


def _drop_custom_field():
    name = frappe.db.get_value("Custom Field", {"dt": CUSTOM_FIELD_DOCTYPE, "fieldname": CUSTOM_FIELD})
    if name:
        frappe.delete_doc("Custom Field", name, force=True, ignore_permissions=True)
        frappe.db.commit()  # the column was committed by its DDL: a rollback would bring it back


def _make_ref_doctype():
    """A custom DocType with the Link fields `organization` and `bank_account` (the DDL commits it)."""
    _drop_ref_doctype()
    frappe.get_doc({
        "doctype": "DocType", "name": REF_DOCTYPE, "module": "Company", "custom": 1, "autoname": "hash",
        "permissions": [{"role": "System Manager", "read": 1, "write": 1, "create": 1}],
        "fields": [
            {"fieldname": "organization", "fieldtype": "Link", "label": "Organization", "options": "Organization"},
            {"fieldname": "bank_account", "fieldtype": "Link", "label": "Bank Account", "options": "Bank Account"},
        ],
    }).insert(ignore_permissions=True)


class TestLinkFieldsCache(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        # a DocType or a Custom Field is committed with its table / column: removed after every test
        _drop_ref_doctype()
        _drop_custom_field()
        self.addCleanup(_drop_custom_field)
        self.addCleanup(_drop_ref_doctype)

    def test_is_used_stops_at_first_reference(self):
        links = [("Source A", "organization"), ("Source B", "organization"), ("Source C", "organization")]
        calls = []

        def refers(source, fieldname, name, doctype):
            calls.append(source)
            return source in ("Source B", "Source C")

        with patch.object(utils, "link_fields", return_value=links), patch.object(utils, "_refers", refers):
            self.assertTrue(utils.is_used("Organization", "X"))
            self.assertEqual(calls, ["Source A", "Source B"])

            calls.clear()
            self.assertEqual(utils.used_in("Organization", "X"), ["Source B", "Source C"])
            self.assertEqual(calls, ["Source A", "Source B", "Source C"])

    def test_is_used_does_not_query_ignored_sources(self):
        links = [("Source A", "organization"), ("Source B", "organization"), ("Source B", "parent_org")]
        calls = []

        def refers(source, fieldname, name, doctype):
            calls.append(source)
            return True

        with patch.object(utils, "link_fields", return_value=links), patch.object(utils, "_refers", refers):
            self.assertTrue(utils.is_used("Organization", "X", ignore=("Source A",)))
            self.assertEqual(calls, ["Source B"])
            calls.clear()
            self.assertFalse(utils.is_used("Organization", "X", ignore=("Source A", "Source B")))
            self.assertEqual(calls, [])

    def test_map_is_cached(self):
        utils.link_fields("Organization")
        with patch.object(utils, "_read_link_fields", side_effect=AssertionError("map rebuilt")):
            links = utils.link_fields("Organization")
        self.assertIn(("Accounting Policy", "organization"), links)
        self.assertTrue(all(source not in utils.USAGE_EXCLUDED for source, _ in links))

    def test_map_equals_meta(self):
        """The map read from the stored meta is the one the meta of every DocType gives (the former full scan)."""
        for target in ("Organization", "Bank Account", "Business Unit", "Cash Box", "Economic Activity"):
            expected = []
            for source in frappe.get_all("DocType", filters={"issingle": 0, "is_virtual": 0}, pluck="name"):
                if source in utils.USAGE_EXCLUDED:
                    continue
                for field in frappe.get_meta(source).fields:
                    if field.fieldtype == "Link" and field.options == target and not field.get("is_virtual"):
                        expected.append((source, field.fieldname))
            self.assertEqual(sorted(utils._read_link_fields(target)), sorted(expected), target)

    def test_map_follows_property_setter(self):
        """A Property Setter of options turns a Link field to another DocType into a reference."""
        _make_ref_doctype()
        self.assertNotIn((REF_DOCTYPE, "bank_account"), utils.link_fields("Organization"))
        frappe.make_property_setter({
            "doctype": REF_DOCTYPE, "fieldname": "bank_account", "property": "options", "value": "Organization",
            "property_type": "Text",
        })
        self.assertIn((REF_DOCTYPE, "bank_account"), utils.link_fields("Organization"))
        self.assertNotIn((REF_DOCTYPE, "bank_account"), utils.link_fields("Bank Account"))

    def test_self_reference_is_not_usage(self):
        """A Link field of the DocType to itself (consolidation_parent) counts other records only."""
        self.assertIn(("Organization", "consolidation_parent"), utils.link_fields("Organization"))
        parent = make_organization()
        self.assertFalse(utils._refers("Organization", "consolidation_parent", parent.name, "Organization"))
        child = make_organization()
        frappe.db.set_value("Organization", child.name, "consolidation_parent", parent.name)
        self.assertTrue(utils._refers("Organization", "consolidation_parent", parent.name, "Organization"))
        self.assertIn("Organization", utils.used_in("Organization", parent.name))

    def test_map_follows_new_and_deleted_doctype(self):
        self.assertNotIn((REF_DOCTYPE, "organization"), utils.link_fields("Organization"))
        _make_ref_doctype()
        self.assertIn((REF_DOCTYPE, "organization"), utils.link_fields("Organization"))
        frappe.delete_doc("DocType", REF_DOCTYPE, force=True, ignore_permissions=True)
        self.assertNotIn((REF_DOCTYPE, "organization"), utils.link_fields("Organization"))

    def test_map_follows_custom_field(self):
        fieldname = CUSTOM_FIELD
        self.assertNotIn((CUSTOM_FIELD_DOCTYPE, fieldname), utils.link_fields("Organization"))
        frappe.get_doc({
            "doctype": "Custom Field", "dt": CUSTOM_FIELD_DOCTYPE, "fieldname": fieldname, "label": "T2751 Organization",
            "fieldtype": "Link", "options": "Organization",
        }).insert(ignore_permissions=True)
        self.assertIn((CUSTOM_FIELD_DOCTYPE, fieldname), utils.link_fields("Organization"))

    def test_map_is_dropped_on_rollback(self):
        """A change of meta drops the map now and once more after the commit or the rollback of its transaction,
        so a map another request built from the meta before the commit does not stay."""
        utils.link_fields("Organization")
        self.assertIsNotNone(frappe.cache.hget(utils.LINK_FIELDS_CACHE, "Organization"))
        utils.drop_link_fields()
        self.assertIsNone(frappe.cache.hget(utils.LINK_FIELDS_CACHE, "Organization"))
        utils.link_fields("Organization")
        self.assertIsNotNone(frappe.cache.hget(utils.LINK_FIELDS_CACHE, "Organization"))
        frappe.db.rollback()
        self.assertIsNone(frappe.cache.hget(utils.LINK_FIELDS_CACHE, "Organization"))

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

    def test_kind_change_and_deletion_forbidden_with_documents(self):
        """The save-time checks use the same fast path: the kind of a person and the deletion stay forbidden."""
        org = make_organization()
        _make_ref_doctype()
        frappe.get_doc({"doctype": REF_DOCTYPE, "organization": org.name}).insert(ignore_permissions=True)
        doc = frappe.get_doc("Organization", org.name)
        doc._doc_before_save = frappe.get_doc("Organization", org.name)  # as save() sets it
        doc.legal_entity_kind = "individual_entrepreneur"
        with self.assertRaisesRegex(frappe.ValidationError, "Вид особи не можна змінити: за організацією є документи"):
            doc._check_kind_unchanged()
        with self.assertRaisesRegex(frappe.ValidationError, "не можна видалити: на неї є посилання"):
            frappe.get_doc("Organization", org.name).run_method("on_trash")
