"""Indexes of the documents and the registers (user 2026-11-23: «перевір чи всі індекси правильно проставлені»).

beeone `document_indexes`: the date of a submittable document, a link of a document or of its lines to another
document, the links to the catalogs of `beeone_indexed_link_doctypes` (Item). beeone `registers.indexes`: a register
dimension that links to a document (customer_order) gets (dimension, date). The tests read the plan and check that
after `ensure_*` no planned index is missing.
"""

import frappe
from frappe.beeone import db, document_indexes
from frappe.beeone.registers import indexes as register_indexes
from frappe.tests.utils import FrappeTestCase


class TestDocumentIndexes(FrappeTestCase):
    def test_the_plan_names_the_date_and_the_document_links(self):
        self.assertEqual(document_indexes.index_plan("Sales Shipment").get("date"), ["posting_date"])
        self.assertEqual(document_indexes.index_plan("Sales Shipment").get("lnk_customer_order"), ["customer_order"])
        self.assertEqual(document_indexes.index_plan("Customer Order Inventory").get("lnk_item"), ["item"])
        self.assertIn("Item", frappe.get_hooks("beeone_indexed_link_doctypes"))

    def test_a_register_dimension_of_a_document_gets_an_index(self):
        name = frappe.get_all("Register", {"register_doctype": "Customer Orders Register"}, pluck="name")[0]
        plan = register_indexes.index_plan(frappe.get_doc("Register", name))
        self.assertEqual(plan.get("doc_customer_order"), ["customer_order", "posting_date"])

    def test_no_planned_index_is_missing_after_ensure(self):
        register_indexes.ensure_all_register_indexes()
        document_indexes.ensure_all_document_indexes()
        self.assertEqual(document_indexes.missing_indexes(), [])
        self.assertTrue(db.dialect().index_on("tabCustomer Orders Register", ["customer_order"]))
