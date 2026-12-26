# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2786: tolling through real documents.

Source of truth: docs/бухоблік/проводки-документів.md (ПН-6, ВН-6, ПЕР-1…4, ДЗ-1…3), docs/закупівлі/прибуткова-накладна.md
(вид «Прийом у переробку», `processing_receipt`), docs/продажі/видаткова-накладна.md (вид «Передача в переробку»),
docs/виробництво/звіт-переробника.md, docs/виробництво/звіт-давальцю.md.

The raw material of the customer goes to the processor by a shipment (ВН-6, account 206 at the warehouse of the processor), the
Processor Report reads its balance; the processor takes it by a receipt (ПН-6, off-balance 022), the Toller Report reads that.
"""

from datetime import date, datetime, timedelta
from unittest import mock

import frappe
from frappe.beeone.registers.posting import Moment

from beeone_app.tests.ledger.t2267_harness import _organization, _setup_site, posting_case_class

PostingCase = posting_case_class()


def _entries(doc):
    return frappe.get_all(
        "Ledger Entry",
        filters={"registrar_type": doc.doctype, "registrar": doc.name},
        fields=["rule_code", "account_dr", "account_cr", "amount", "qty_dr", "qty_cr", "subconto_dr_1", "subconto_dr_2",
            "subconto_cr_1", "subconto_cr_2", "subconto_cr_3"],
        order_by="line_no, rule_code",
    )


def _by_rule(doc):
    result = {}
    for row in _entries(doc):
        result.setdefault(row.rule_code, row)
    return result


class TestTollingThroughDocuments(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_business_unit
        from beeone_app.tests.factories.finance import make_business_line
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.inventory import put_record
        from beeone_app.tests.factories.products import make_item, make_vat_rate

        frappe.db.set_single_value("BeeOne Settings", "use_production", 1)
        clear_settings_cache()
        self.org = self.payer
        self.no_vat = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name") or make_vat_rate(vat_kind="exempt", rate=0).name
        self.partner = make_counterparty(is_supplier=1, is_customer=1).name
        self.contract_other = self.contract(self.org, self.partner, kind="other")
        self.processor_warehouse = make_business_unit(unit_type="warehouse").name
        self.raw = make_item(vat_rate=self.vat20)
        self.product = make_item(vat_rate=self.vat20)
        self.service = make_item(vat_rate=self.vat20, item_type="service")
        self.business_line = make_business_line().name
        moment = Moment(date(2026, 11, 1), timedelta(0), datetime(2026, 11, 1), "T2786")
        dims = {"organization": self.org, "warehouse": self.warehouse, "item": self.raw.name, "qty": 10}
        put_record("Stock In Warehouses", "receipt", moment=moment, bin="", **dims)
        put_record("Stock", "receipt", moment=moment, amount=500, **dims)

    def _row(self, item, qty, **extra):
        return {"item": item.name, "uom_doctype": "UOM", "uom": item.stock_uom, "quantity": qty, **extra}

    def _inventory_row(self, item, qty, price):
        return {"item": item.name, "qty": qty, "uom_doctype": "UOM", "uom": item.stock_uom, "conversion_factor": 1,
            "price": price, "amount": qty * price, "vat_rate": item.vat_rate, "vat_amount": 0, "total": qty * price,
            "stock_owner": "own"}

    def _shipment(self, qty=6, **values):
        doc = frappe.get_doc({
            "doctype": "Sales Shipment", "operation_kind": "processing_transfer", "posting_date": "2026-11-10",
            "organization": self.org, "counterparty": self.partner, "contract": self.contract_other,
            "currency": self.currency, "exchange_rate": 1, "exchange_multiplicity": 1, "vat_taxation": "not_taxable",
            "warehouse": self.warehouse, "processor_warehouse": self.processor_warehouse, "department": self.department,
            "business_line": self.business_line, "inventory": [{**self._inventory_row(self.raw, qty, 0), "vat_rate": self.no_vat}], **values,
        })
        doc.insert(ignore_permissions=True)
        return doc

    def _receipt(self, qty=5, **values):
        doc = frappe.get_doc({
            "doctype": "Purchase Receipt", "operation_kind": "processing_receipt", "posting_date": "2026-11-10",
            "supplier_number": "ДЗ-1", "supplier_date": "2026-11-10", "organization": self.org,
            "counterparty": self.partner, "contract": self.contract_other, "currency": self.currency,
            "exchange_rate": 1, "exchange_multiplicity": 1, "vat_taxation": "not_taxable", "warehouse": self.warehouse,
            "department": self.department, "inventory": [{**self._inventory_row(self.raw, qty, 100)}], **values,
        })
        doc.insert(ignore_permissions=True)
        return doc

    # ---------------------------------------------------------------- AC1

    def test_the_receipt_has_the_kind_and_posts_off_balance_022(self):
        options = frappe.get_meta("Purchase Receipt").get_field("operation_kind").options.split("\n")
        self.assertIn("processing_receipt", options)
        receipt = self._receipt()
        receipt.submit()
        entry = _by_rule(receipt)["ПН-6"]
        self.assertEqual((entry.account_dr, entry.account_cr, entry.amount, entry.qty_dr), ("022", None, 500, 5))
        self.assertEqual(entry.subconto_dr_2, self.partner)
        # no purchases, no debt, no stock of the processor on the balance
        self.assertFalse(frappe.db.exists("Stock", {"registrar_type": "Purchase Receipt", "registrar": receipt.name}))
        self.assertFalse(frappe.db.exists("Supplier Settlements", {"registrar": receipt.name}))

    def test_the_receipt_kind_needs_the_production_option_and_the_other_contract(self):
        frappe.db.set_single_value("BeeOne Settings", "use_production", 0)
        from beeone_app.company.settings import clear_settings_cache

        clear_settings_cache()
        with self.assertRaises(frappe.ValidationError):
            self._receipt()
        frappe.db.set_single_value("BeeOne Settings", "use_production", 1)
        clear_settings_cache()
        with self.assertRaises(frappe.ValidationError):
            self._receipt(contract=self.contract(self.org, self.partner, kind="with_supplier"))

    def test_the_shipment_has_the_processor_warehouse_and_posts_206(self):
        self.assertTrue(frappe.get_meta("Sales Shipment").has_field("processor_warehouse"))
        shipment = self._shipment()
        shipment.submit()
        entry = _by_rule(shipment)["ВН-6"]
        self.assertEqual((entry.account_dr, entry.account_cr, entry.amount), ("206", "281", 300))
        self.assertEqual((entry.qty_dr, entry.qty_cr), (6, 6))
        self.assertEqual((entry.subconto_dr_1, entry.subconto_dr_2), (self.raw.name, self.processor_warehouse))
        stock = frappe.get_all(
            "Stock", {"registrar": shipment.name, "warehouse": self.processor_warehouse}, ["qty", "amount"]
        )
        self.assertEqual([(r.qty, r.amount) for r in stock], [(6, 300)])

    def test_the_shipment_needs_the_processor_warehouse(self):
        with self.assertRaises(frappe.ValidationError):
            self._shipment(processor_warehouse=None)

    # ---------------------------------------------------------------- AC2

    def test_the_processor_report_is_made_of_the_data_of_the_shipment(self):
        shipment = self._shipment()
        shipment.submit()
        from beeone_app.manufacturing.doctype.processor_report import processor_report_form as form

        report = frappe.get_doc({
            "doctype": "Processor Report", "posting_date": "2026-11-12", "posting_time": "10:00:00",
            "organization": self.org, "reflect_in_ledger": 1, "reflect_in_management": 1, "counterparty": self.partner,
            "contract": self.contract_other, "processor_warehouse": self.processor_warehouse,
            "warehouse": self.warehouse, "processing_fee": 100, "vat_rate": self.vat20, "vat_amount": 20,
            "materials_used": [self._row(self.raw, 4)],
            "products": [self._row(self.product, 2, distribution_base=1)],
        })
        self.assertEqual(form.processor_balances(report), {self.raw.name: 6})
        report.insert(ignore_permissions=True)
        report.submit()
        result = _by_rule(report)
        # 4 of 6 pieces at 50 a piece, the fee 100
        self.assertEqual((result["ПЕР-1"].account_dr, result["ПЕР-1"].account_cr, result["ПЕР-1"].amount), ("23", "206", 200))
        self.assertEqual(result["ПЕР-2"].amount, 100)
        self.assertEqual(result["ПЕР-3"].amount, 20)
        self.assertEqual((result["ПЕР-4"].account_dr, result["ПЕР-4"].account_cr, result["ПЕР-4"].amount), ("281", "23", 300))

    def test_the_processor_report_writes_the_physical_stock_of_the_products(self):
        """T-3122: «Запаси на складах» gets the receipt of 2 products on `warehouse` as «Запаси» does; the raw material of
        the processor warehouse is not in it (the shipment to the processor wrote no receipt there); unposting removes it."""
        shipment = self._shipment()
        shipment.submit()
        report = frappe.get_doc({
            "doctype": "Processor Report", "posting_date": "2026-11-12", "posting_time": "10:00:00",
            "organization": self.org, "reflect_in_ledger": 1, "reflect_in_management": 1, "counterparty": self.partner,
            "contract": self.contract_other, "processor_warehouse": self.processor_warehouse,
            "warehouse": self.warehouse, "processing_fee": 100, "vat_rate": self.vat20, "vat_amount": 20,
            "materials_used": [self._row(self.raw, 4)],
            "products": [self._row(self.product, 2, distribution_base=1)],
        })
        report.insert(ignore_permissions=True)
        report.submit()
        physical = frappe.get_all("Stock In Warehouses", {"registrar_type": "Processor Report", "registrar": report.name},
            ["warehouse", "bin", "item", "qty", "direction"])
        self.assertEqual([(r.warehouse, r.bin or None, r.item, r.qty, r.direction) for r in physical],
            [(self.warehouse, None, self.product.name, 2, "receipt")])
        accounting = frappe.get_all("Stock", {"registrar_type": "Processor Report", "registrar": report.name},
            ["warehouse", "item", "qty"], order_by="qty")
        self.assertEqual([(r.warehouse, r.item, r.qty) for r in accounting],
            [(self.processor_warehouse, self.raw.name, -4), (self.warehouse, self.product.name, 2)])
        report.cancel()
        self.assertEqual(frappe.get_all("Stock In Warehouses", {"registrar_type": "Processor Report", "registrar": report.name}, ["qty", "direction"]), [])

    def test_the_toller_report_is_made_of_the_data_of_the_receipt(self):
        self._receipt().submit()
        report = frappe.get_doc({
            "doctype": "Toller Report", "posting_date": "2026-11-12", "posting_time": "10:00:00",
            "organization": self.org, "reflect_in_ledger": 1, "reflect_in_management": 1, "counterparty": self.partner,
            "contract": self.contract_other, "warehouse": self.warehouse, "service_item": self.service.name,
            "processing_fee": 100, "vat_rate": self.vat20, "vat_amount": 20, "business_line": self.business_line,
            "materials_used": [self._row(self.raw, 3)],
            "products": [self._row(self.product, 2)],
        })
        report.insert(ignore_permissions=True)
        report.submit()
        result = _by_rule(report)
        self.assertEqual((result["ДЗ-1"].account_cr, result["ДЗ-1"].amount, result["ДЗ-1"].qty_cr), ("022", 300, 3))
        self.assertEqual(result["ДЗ-2"].amount, 120)
        self.assertEqual(result["ДЗ-3"].amount, 20)
        self.assertTrue(result["ДЗ-3"].account_cr.startswith("643"))

    # ---------------------------------------------------------------- AC3

    def test_the_item_choices_of_the_reports_have_no_deletion_mark(self):
        from beeone_app.manufacturing.doctype.processor_report import processor_report_form as processor
        from beeone_app.manufacturing.doctype.toller_report import toller_report_form as toller

        doc = frappe._dict(organization=self.org, counterparty=self.partner)
        for filters in (
            processor.product_item_choice(doc), toller.product_item_choice(doc), toller.service_item_choice(doc)
        ):
            self.assertNotIn("deletion_mark", filters)
            # the filter runs against `tabItem` without an error
            frappe.get_all("Item", filters=filters, limit=1)


class TestDemoTolling(PostingCase):
    """AC4: the demo step creates and posts both reports through the documents; coverage no longer lists them."""

    def test_the_demo_creates_both_reports_and_coverage_does_not_hide_them(self):
        from beeone_app.company import first_run
        from beeone_app.company.demo_data import Scenarios, enable_options
        from beeone_app.company.demo_data.coverage import UNAVAILABLE, inventory
        from beeone_app.company.demo_data.extra_docs import tolling

        self.assertFalse({"Processor Report", "Toller Report"} & set(UNAVAILABLE))
        enable_options("use_production")
        with mock.patch.object(first_run, "_empty", return_value=True):
            demo = first_run._Demo(first_run._create(first_run.validate(dict(first_run.DEMO))))
        demo.run()
        for i in range(2):
            item = frappe.get_doc({"doctype": "Item", "item_name": f"Сировина демо {i}", "item_type": "stock",
                "stock_uom": demo.items[0].uom, "vat_rate": demo.vat}).insert(ignore_permissions=True)
            demo.items.append(frappe._dict(name=item.name, uom=demo.items[0].uom, buy=100, sell=150))
        demo.items[10:10] = []  # `stocked_items` takes the items 10 and 11
        while len(demo.items) < 12:
            demo.items.append(demo.items[-1])
        tolling(Scenarios(demo))
        for doctype in ("Processor Report", "Toller Report"):
            names = frappe.get_all(doctype, {"organization": demo.org, "docstatus": 1}, pluck="name")
            self.assertEqual(len(names), 1, doctype)
            self.assertTrue(frappe.db.exists("Ledger Entry", {"registrar_type": doctype, "registrar": names[0]}), doctype)
        statuses = {row["doctype"]: row["status"] for row in inventory()}
        self.assertEqual(statuses["Processor Report"], "data")
        self.assertEqual(statuses["Toller Report"], "data")
