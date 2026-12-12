# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2836: the tax invoice «на себе» / summary one for the compensating liabilities and the minimum base (Дт 643 Кт 641).

Source of truth: docs/пдв/податкова-накладна.md («ПН „на себе“»), docs/бухоблік/проводки-документів.md (ПДВ-1а, СЗ-4, ПЗ-3, СМ-5, ВН-9).
The lines of the invoice are the entries 949 / 643 of the document as they are posted; ПДВ-1а closes 643 of the document with the
counterparty and the document the liability was posted on.
"""

from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.ledger.postings import vat as vat_rules
from beeone_app.tests.ledger.t2267_harness import by_code, entries, ledger_on, make_doc, posting_case_class

PostingCase = posting_case_class()


class _Base(PostingCase):
    def setUp(self):
        super().setUp()
        frappe.local.message_log = []
        cost = mock.patch("beeone_app.ledger.postings.sales_shipment_cost.ledger_cost_on_posting", return_value=False)
        cost.start()
        self.addCleanup(cost.stop)

    def _stock(self, amount=-500, qty=-5):
        return {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": qty, "amount": amount, "line_no": 1}]}

    def _write_off(self, kind="spoilage", **values):
        data = {"operation_kind": kind, "warehouse": self.warehouse, "department": self.department, "compensating_vat": 1}
        data.update(values)
        return make_doc("Stock Write-off", self.payer, **data)

    def _shipment(self, amount, vat, **values):
        data = {
            "operation_kind": "sale", "counterparty": self.customer, "contract": self.customer_contract,
            "warehouse": self.warehouse, "currency": self.currency, "vat_taxation": "taxable",
            "inventory": [{"idx": 1, "item": self.item, "qty": 1, "amount": amount, "vat_rate": self.vat20, "vat_amount": vat,
                           "total": amount + vat, "stock_owner": "own"}],
        }
        data.update(values)
        return make_doc("Sales Shipment", self.payer, **data)

    def _lines(self, doc, registers):
        with ledger_on(registers):
            return vat_rules.self_vat_lines(doc)

    def _invoice(self, reason, items, **values):
        data = {
            "operation_kind": "summary_month", "tax_invoice_kind": "summary", "no_invoice_reason": reason, "currency": self.currency,
            "items": items,
        }
        data.update(values)
        return make_doc("Tax Invoice", self.payer, **data)


class TestSelfLines(_Base):
    def test_write_off_line_has_the_base_rate_quantity_and_reason(self):
        for kind in ("shortage", "spoilage", "to_expenses"):
            (line,) = self._lines(self._write_off(kind), self._stock())
            self.assertEqual((line["base"], line["vat"], line["reason"]), (Decimal(500), Decimal("100.00"), "non_business_use"), kind)
            self.assertEqual((line["item"], line["vat_rate"], line["qty"]), (self.item, self.vat20, 5))

    def test_transfer_to_a_department_is_the_own_non_production_use(self):
        doc = make_doc("Stock Transfer", self.payer, operation_kind="to_department", warehouse_from=self.warehouse,
                       department=self.department, compensating_vat=1)
        (line,) = self._lines(doc, self._stock(-250))
        self.assertEqual((line["base"], line["vat"], line["reason"]), (Decimal(250), Decimal("50.00"), "own_nonproduction"))

    def test_minimum_base_of_a_sale_and_a_free_supply(self):
        stock = {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -1, "amount": -600, "line_no": 1}]}
        (line,) = self._lines(self._shipment(500, 100), stock)
        self.assertEqual((line["base"], line["vat"], line["reason"]), (Decimal(100), Decimal("20.00"), "below_purchase_price"))
        (line,) = self._lines(self._shipment(0, 0), stock)
        self.assertEqual((line["base"], line["vat"], line["reason"]), (Decimal(600), Decimal("120.00"), "free_supply"))

    def test_nothing_without_the_liability(self):
        stock = {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -1, "amount": -600, "line_no": 1}]}
        self.assertEqual(self._lines(self._shipment(600, 120), stock), [])
        self.assertEqual(self._lines(self._write_off(compensating_vat=0), self._stock()), [])
        with mock.patch.object(vat_rules, "from_1c", return_value=True):
            self.assertEqual(self._lines(self._write_off(), self._stock()), [])

    def test_the_entry_carries_its_line(self):
        entry = by_code(entries(self._write_off(), self._stock()))["СЗ-4"]
        self.assertIn("vat_line", entry)


class TestSelfPosting(_Base):
    def _items(self, document_type, document, *vats):
        return [{"event_document_type": document_type, "event_document": document, "vat_rate": self.vat20, "base": v * 5,
                 "vat_amount": v, "total": v * 6} for v in vats]

    def test_pdv_1a_closes_643_of_the_document_per_base(self):
        doc = self._invoice("below_purchase_price", self._items("Sales Shipment", "ВН-T2836-1", 100, 20) + self._items("Sales Shipment", "ВН-T2836-2", 7))
        result = [e for e in entries(doc) if e["rule_code"] == "ПДВ-1а"]
        self.assertEqual([(e["account_dr"], e["account_cr"], e["amount"]) for e in result], [("643", "641", Decimal(120)), ("643", "641", Decimal(7))])
        first = result[0]
        self.assertEqual(first["subconto_dr"]["settlement_document"], ("Sales Shipment", "ВН-T2836-1"))
        self.assertEqual(first["subconto_cr"]["tax_kind"], vat_rules._vat_tax())

    def test_643_of_the_write_off_and_of_its_invoice_have_the_same_document(self):
        write_off = self._write_off()
        liability = by_code(entries(write_off, self._stock()))["СЗ-4"]
        invoice = self._invoice("non_business_use", self._items("Stock Write-off", write_off.name, 100))
        closing = by_code(entries(invoice))["ПДВ-1а"]
        self.assertEqual(liability["subconto_cr"], closing["subconto_dr"])

    def test_643_of_a_sale_keeps_the_counterparty_of_the_shipment(self):
        shipment = self._shipment(500, 100)
        stock = {"Stock": [{"item": self.item, "warehouse": self.warehouse, "qty": -1, "amount": -600, "line_no": 1}]}
        liability = by_code(entries(shipment, stock))["ВН-9"]
        real = frappe.db.get_value

        def get_value(*args, **kwargs):
            if args[:2] == ("Sales Shipment", shipment.name):
                return self.customer
            return real(*args, **kwargs)

        invoice = self._invoice("below_purchase_price", self._items("Sales Shipment", shipment.name, 20))
        with mock.patch.object(frappe.db, "get_value", side_effect=get_value):
            closing = by_code(entries(invoice))["ПДВ-1а"]
        self.assertEqual(liability["subconto_cr"], closing["subconto_dr"])
        self.assertEqual(closing["subconto_dr"]["counterparty"], self.customer)

    def test_a_summary_invoice_of_the_retail_sales_is_not_changed(self):
        doc = make_doc("Tax Invoice", self.payer, operation_kind="summary_month", tax_invoice_kind="summary",
                       no_invoice_reason="retail_fiscal", currency=self.currency, total_vat=300,
                       bases=[{"document_type": "Sales Shipment", "document": "ВН-T2836-1"}])
        entry = by_code(entries(doc))["ПДВ-1"]
        self.assertEntry(entry, "643", "641", 300)
        self.assertEqual(entry["subconto_dr"]["settlement_document"], ("Sales Shipment", "ВН-T2836-1"))

    def test_reasons_of_the_invoice_and_of_the_rules_agree(self):
        self.assertEqual(sorted(vat_rules.SELF_REASONS), sorted(__import__("beeone_app.vat.doctype.tax_invoice.tax_invoice", fromlist=["x"]).SELF_REASONS))

    def test_a_non_payer_has_no_liability(self):
        doc = self._invoice("non_business_use", self._items("Stock Write-off", "СЗ-T2836-1", 100))
        doc.organization = self.non_payer
        self.assertEqual(entries(doc), [])


class TestMakeSelfInvoice(_Base):
    def _source(self):
        source = frappe._dict(doctype="Stock Write-off", name="СЗ-T2836-9", docstatus=1, organization=self.payer, posting_date="2026-11-10")
        line = {"base": Decimal(500), "vat": Decimal("100.00"), "vat_rate": self.vat20, "item": self.item, "asset": None, "qty": 5,
                "reason": "non_business_use", "content": "Компенсуюче податкове зобов'язання (ст. 198.5 ПКУ)"}
        other = {**line, "base": Decimal(10), "vat": Decimal("2.00"), "reason": "own_nonproduction"}
        return source, [line, other]

    def _make(self, **kwargs):
        from beeone_app.vat.doctype.tax_invoice import tax_invoice_self as module

        source, lines = self._source()
        with self._get_doc(source), mock.patch.object(module, "_lines", return_value=lines):
            return module.make_self_invoice("Stock Write-off", source.name, **kwargs)

    def _get_doc(self, source):
        """The source document is the stub; every other call is the real one."""
        real = frappe.get_doc

        def get_doc(*args, **kwargs):
            return source if args[:2] == (source.doctype, source.name) else real(*args, **kwargs)

        return mock.patch.object(frappe, "get_doc", side_effect=get_doc)

    def test_rows_and_bases_follow_the_lines_of_the_liability(self):
        doc = self._make(reason="non_business_use")
        self.assertEqual((doc.operation_kind, doc.tax_invoice_kind, doc.no_invoice_reason), ("summary_month", "summary", "non_business_use"))
        (row,) = doc.items
        self.assertEqual((row.base, row.vat_amount, row.total, row.qty, row.price, row.vat_rate), (500, 100, 600, 5, 100, self.vat20))
        self.assertEqual((row.event_document_type, row.event_document), ("Stock Write-off", "СЗ-T2836-9"))
        (base,) = doc.bases
        self.assertEqual((base.document_type, base.document, base.document_amount, base.document_vat), ("Stock Write-off", "СЗ-T2836-9", 600, 100))
        self.assertEqual(str(doc.invoice_date), "2026-11-10")

    def test_the_first_reason_by_default_and_a_foreign_one_is_refused(self):
        self.assertEqual(self._make().no_invoice_reason, "non_business_use")
        with self.assertRaises(frappe.ValidationError):
            self._make(reason="free_supply")

    def test_the_invoice_passes_the_checks_of_the_summary_invoice(self):
        doc = self._make(reason="non_business_use")
        doc.items[0].uktzed_code = "1234"
        doc.validate()
        self.assertEqual((doc.total_base, doc.total_vat, doc.total_amount), (500, 100, 600))

    def test_a_draft_document_and_other_documents_are_refused(self):
        from beeone_app.vat.doctype.tax_invoice import tax_invoice_self as module

        with self.assertRaises(frappe.ValidationError):
            module.make_self_invoice("Item", "x")
        source, lines = self._source()
        source.docstatus = 0
        with self._get_doc(source):
            with self.assertRaises(frappe.ValidationError):
                module.make_self_invoice("Stock Write-off", source.name)
