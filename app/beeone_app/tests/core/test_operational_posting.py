# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Operational and non-operational posting as in 1C:УНФ; unposting the way a cancel does it.

Single source of truth: docs/05-платформа.md («Оперативне проведення»), beeone_app/core/posting_control.py.
"""

import frappe
from frappe.beeone.registers.posting import toggle_deletion_mark, unpost_document
from frappe.utils import add_days, today

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_business_unit, make_organization
from beeone_app.tests.factories.purchases import _order_row, make_purchase_receipt
from beeone_app.tests.factories.sales import _order_line, make_customer_order, make_sales_shipment
from beeone_app.tests.factories.products import make_item, make_vat_rate


class TestOperationalPosting(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.set_single_value("BeeOne Settings", {"use_multi_currency": 1, "allow_negative_stock": 0})
        clear_settings_cache()
        self.no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
        self.org = make_organization().name
        self.wh = make_business_unit(unit_type="warehouse").name
        self.item = make_item(vat_rate=self.no_vat)

    def receipt(self, day, qty, submit=True, **values):
        doc = make_purchase_receipt(
            organization=self.org, warehouse=self.wh, posting_date=day, supplier_date=day,
            inventory=[_order_row(self.item, qty=qty, price=10)], **values,
        )
        if submit:
            doc.submit()
        return doc

    def ship(self, day, qty, submit=True, **values):
        row = {"item": self.item.name, "stock_owner": "own", "qty": qty, "uom_doctype": "UOM", "uom": self.item.stock_uom,
               "conversion_factor": 1, "price": 100, "amount": 100 * qty, "vat_rate": self.no_vat, "vat_amount": 0, "total": 100 * qty}
        doc = make_sales_shipment(organization=self.org, warehouse=self.wh, posting_date=day, rows=[row], **values)
        if submit:
            doc.submit()
        return doc

    def stock_rows(self, doc):
        return frappe.db.count("Stock", {"registrar_type": doc.doctype, "registrar": doc.name})

    def test_a_document_of_today_is_posted_at_the_moment_of_the_posting(self):
        doc = self.receipt(today(), 5, submit=False, posting_time="00:00:01")
        doc.submit()
        self.assertNotIn(str(frappe.db.get_value(doc.doctype, doc.name, "posting_time")), ("0:00:01", "00:00:01"))

    def test_a_document_of_a_past_date_keeps_its_time(self):
        doc = self.receipt("2026-06-15", 5, submit=False, posting_time="10:30:00")
        doc.submit()
        self.assertEqual(str(frappe.db.get_value(doc.doctype, doc.name, "posting_time")), "10:30:00")

    def test_a_future_date_is_not_posted_operationally_but_an_order_is(self):
        doc = self.receipt(add_days(today(), 3), 5, submit=False)
        self.assertRaisesRegex(frappe.ValidationError, "майбутньою датою|future date", doc.submit)
        order = make_customer_order(
            organization=self.org, posting_date=add_days(today(), 3),
            inventory=[{**_order_line(self.item, qty=1, price=100), "vat_rate": self.no_vat, "vat_amount": 0, "total": 100}],
        )
        order.submit()
        self.assertEqual(order.docstatus, 1)

    def test_a_shipment_in_the_past_is_controlled_at_its_moment(self):
        self.receipt(today(), 10)
        doc = self.ship("2026-06-01", 3, submit=False)
        self.assertRaisesRegex(frappe.ValidationError, "Недостатньо залишку", doc.submit)

    def test_an_unposting_must_not_make_a_later_balance_negative(self):
        receipt = self.receipt("2026-06-01", 3)
        self.ship("2026-06-10", 3)
        self.assertRaises(frappe.ValidationError, unpost_document, receipt.doctype, receipt.name)
        self.assertEqual(frappe.db.get_value(receipt.doctype, receipt.name, "docstatus"), 1)

    def test_old_negative_history_blocks_only_a_worsening(self):
        from datetime import date, timedelta

        from frappe.beeone.registers.posting import Moment
        from beeone_app.tests.factories.inventory import put_bin_stock, put_stock

        # old data (as from 1C): the item went to -5 on 1 March
        old = Moment(date(2026, 3, 1), timedelta(hours=9), frappe.utils.now_datetime(), "old")
        put_stock(self.org, self.wh, self.item.name, 5, movement="expense", moment=old)
        put_bin_stock(self.org, self.wh, self.item.name, 5, movement="expense", moment=old)
        receipt = self.receipt("2026-04-01", 3)  # makes it better: passes
        self.assertEqual(receipt.docstatus, 1)
        shipment = self.ship("2026-04-02", 1, submit=False)  # makes it worse: refused
        self.assertRaisesRegex(frappe.ValidationError, "Недостатньо залишку", shipment.submit)
        self.assertRaises(frappe.ValidationError, unpost_document, receipt.doctype, receipt.name)

    def test_unposting_ends_in_a_draft_by_every_way(self):
        first = self.receipt("2026-06-01", 3)
        unpost_document(first.doctype, first.name)
        self.assertEqual((frappe.db.get_value(first.doctype, first.name, "docstatus"), self.stock_rows(first)), (0, 0))
        second = self.receipt("2026-06-02", 3)
        frappe.get_doc(second.doctype, second.name).cancel()
        self.assertEqual(frappe.db.get_value(second.doctype, second.name, "docstatus"), 0)
        # the draft is posted again with the same number
        again = frappe.get_doc(second.doctype, second.name)
        again.submit()
        self.assertEqual((again.name, self.stock_rows(again)), (second.name, 1))

    def test_a_basis_with_posted_documents_is_not_unposted(self):
        self.receipt("2026-06-01", 5)
        order = make_customer_order(
            organization=self.org,
            inventory=[{**_order_line(self.item, qty=2, price=100), "vat_rate": self.no_vat, "vat_amount": 0, "total": 200}],
        )
        order.submit()
        self.ship("2026-06-16", 2, contract=order.contract, counterparty=order.counterparty, customer_order=order.name)
        self.assertRaises(frappe.LinkExistsError, unpost_document, order.doctype, order.name)
        self.assertEqual(frappe.db.get_value(order.doctype, order.name, "docstatus"), 1)

    def test_deletion_mark_of_a_doctype_without_it_is_a_clear_refusal(self):
        doc = self.receipt("2026-06-01", 3)
        self.assertRaisesRegex(frappe.ValidationError, "позначки на видалення|no deletion mark", toggle_deletion_mark, doc.doctype, doc.name)
