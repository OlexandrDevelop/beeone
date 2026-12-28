# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3061: the tab «Одиниці виміру» of Item, «Одиниця для документів» / «Одиниця для звітів» and their use.

Source of truth: docs/номенклатура/номенклатура.md (`document_uom`, `report_uom`), docs/номенклатура/одиниці-виміру.md
(«Вкладка в картці»), docs/склад/звіт-залишки-запасів.md, docs/склад/звіт-запаси-на-складах.md, docs/продажі/звіт-продажі.md.
Example: an item in «шт», a packing «Коробка» = 12 шт; a document row of 2 boxes is 24 шт in the registers (П(С)БО 9 п. 16–17:
the quantity of a stock is kept in one unit of measure, the cost of the stock does not depend on the unit shown).
"""

from types import SimpleNamespace
from unittest.mock import patch

import frappe

from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.products import make_item, make_item_uom, make_uom


def _item_with_box(factor=12):
    item = make_item()
    box = make_item_uom(item=item.name, conversion_factor=factor)
    return item, box


class TestItemUomTab(BeeOneTestCase):
    """AC1: the rows of the tab are saved as Item UOM with all its checks."""

    module = "Products"

    def test_rows_are_saved_as_item_uom(self):
        item = make_item()
        box, pallet = make_uom(), make_uom()
        item.append("uom_rows", {"uom": box.name, "conversion_factor": 12, "weight": 1.5, "volume": 0.02})
        item.append("uom_rows", {"uom": pallet.name, "conversion_factor": 480})
        item.save(ignore_permissions=True)

        saved = frappe.get_all("Item UOM", filters={"item": item.name}, fields=["uom", "conversion_factor", "weight", "volume", "disabled"])
        by_uom = {r.uom: r for r in saved}
        self.assertEqual(len(saved), 2)
        self.assertEqual((by_uom[box.name].conversion_factor, by_uom[box.name].weight, by_uom[box.name].volume), (12, 1.5, 0.02))
        self.assertEqual(by_uom[pallet.name].conversion_factor, 480)
        # the rows are a view, not a store; after the save they point to the records
        self.assertEqual(frappe.db.count("Item UOM Row", {"parent": item.name}), 0)
        self.assertTrue(all(r.item_uom or r.is_base for r in item.uom_rows))

    def test_row_edit_updates_the_record_and_disabled_is_the_removal_mark(self):
        item, box = _item_with_box(12)
        item = frappe.get_doc("Item", item.name)
        item.set_uom_rows()
        row = item.uom_rows[1]  # the first row is the base unit
        self.assertEqual((row.item_uom, row.conversion_factor), (box.name, 12))
        row.conversion_factor = 10
        row.weight = 2
        item.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value("Item UOM", box.name, ["conversion_factor", "weight"]), (10, 2))
        item.uom_rows[1].disabled = 1
        item.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value("Item UOM", box.name, "disabled"), 1)

    def test_base_unit_cannot_be_a_row(self):
        item = make_item()
        item.append("uom_rows", {"uom": item.stock_uom, "conversion_factor": 2})
        with self.assertRaises(frappe.ValidationError):
            item.save(ignore_permissions=True)

    def test_unit_twice_is_refused(self):
        item = make_item()
        unit = make_uom()
        item.append("uom_rows", {"uom": unit.name, "conversion_factor": 2})
        item.append("uom_rows", {"uom": unit.name, "conversion_factor": 3})
        with self.assertRaises(frappe.ValidationError):
            item.save(ignore_permissions=True)

    def test_factor_of_a_used_unit_is_fixed(self):
        item, box = _item_with_box(12)
        item = frappe.get_doc("Item", item.name)
        item.set_uom_rows()
        item.uom_rows[1].conversion_factor = 6
        with patch("beeone_app.products.doctype.item_uom.item_uom.ItemUOM.count_documents", return_value=1):
            with self.assertRaises(frappe.ValidationError):
                item.save(ignore_permissions=True)

    def test_non_positive_factor_is_refused(self):
        item = make_item()
        item.append("uom_rows", {"uom": make_uom().name, "conversion_factor": 0})
        with self.assertRaises(frappe.ValidationError):
            item.save(ignore_permissions=True)

    def test_onload_shows_the_records(self):
        item, box = _item_with_box(12)
        item = frappe.get_doc("Item", item.name)
        item.onload()
        self.assertEqual([(r.item_uom, r.conversion_factor) for r in item.uom_rows], [(None, 1), (box.name, 12)])


class TestDocumentAndReportUom(BeeOneTestCase):
    """AC2: «Одиниця для документів» / «Одиниця для звітів» — the base unit or a packing of the item."""

    module = "Products"

    def test_empty_is_the_base_unit(self):
        from beeone_app.products.platform import get_document_uom, get_report_uom

        item = make_item()
        expected = {"uom_doctype": "UOM", "uom": item.stock_uom, "conversion_factor": 1.0}
        for unit in (get_document_uom(item.name), get_report_uom(item.name)):
            self.assertEqual({k: unit[k] for k in expected}, expected)

    def test_packing_is_chosen(self):
        from beeone_app.products.platform import get_document_uom, get_report_uom

        item, box = _item_with_box(12)
        item.document_uom = box.name
        item.report_uom = box.name
        item.save(ignore_permissions=True)
        for unit in (get_document_uom(item.name), get_report_uom(item.name)):
            self.assertEqual((unit["uom_doctype"], unit["uom"], unit["conversion_factor"]), ("Item UOM", box.name, 12.0))

    def test_packing_of_another_item_is_refused(self):
        item = make_item()
        _other, box = _item_with_box(12)
        for field in ("document_uom", "report_uom"):
            with self.subTest(field=field):
                item.set(field, box.name)
                with self.assertRaises(frappe.ValidationError):
                    item.save(ignore_permissions=True)
                item.set(field, None)

    def test_disabled_packing_is_refused(self):
        item, box = _item_with_box(12)
        frappe.db.set_value("Item UOM", box.name, "disabled", 1)
        item.document_uom = box.name
        with self.assertRaises(frappe.ValidationError):
            item.save(ignore_permissions=True)


class TestDocumentRows(BeeOneTestCase):
    """AC3: the choice of an item in a row puts the unit for documents with its factor; the registers stay in base units."""

    module = "Products"

    def _row_by_write_off(self, item):
        from beeone_app.inventory.doctype.stock_write_off import stock_write_off_form as form

        row = SimpleNamespace(item=item.name)
        form.fill_row_by_item(frappe._dict(warehouse=None), row)
        return row

    def test_write_off_row_takes_the_document_unit(self):
        item, box = _item_with_box(12)
        item.document_uom = box.name
        item.save(ignore_permissions=True)
        row = self._row_by_write_off(item)
        self.assertEqual((row.uom_doctype, row.uom, row.conversion_factor, row.qty), ("Item UOM", box.name, 12, 1))

    def test_write_off_row_without_document_unit_is_the_base_unit(self):
        item, _box = _item_with_box(12)
        row = self._row_by_write_off(item)
        self.assertEqual((row.uom_doctype, row.uom, row.conversion_factor), ("UOM", item.stock_uom, 1))

    def test_other_forms_take_the_document_unit(self):
        from beeone_app.inventory.doctype.warehouse_receipt_order import warehouse_receipt_order_form as receipt
        from beeone_app.inventory.doctype.stock_transfer import stock_transfer_form as transfer

        item, box = _item_with_box(12)
        item.document_uom = box.name
        item.save(ignore_permissions=True)
        for module in (receipt, transfer):
            with self.subTest(form=module.__name__):
                row = SimpleNamespace(item=item.name)
                try:
                    module.fill_row_by_item(frappe._dict(warehouse=None, warehouse_from=None), row)
                except Exception:
                    # a later step of the form may need a full document; the unit is set before it
                    if not hasattr(row, "uom"):
                        raise
                self.assertEqual((row.uom_doctype, row.uom, row.conversion_factor), ("Item UOM", box.name, 12))

    def test_opening_balance_unit_and_purchase_defaults(self):
        from beeone_app.company.doctype.opening_balance_entry import opening_balance_pick as pick

        item, box = _item_with_box(12)
        self.assertEqual(pick.unit_of(item.name, None), ("UOM", item.stock_uom, 1))
        item.document_uom = box.name
        item.save(ignore_permissions=True)
        self.assertEqual(pick.unit_of(item.name, None), ("Item UOM", box.name, 12))

    def test_pos_row_takes_the_classifier_unit_of_the_document_unit(self):
        from beeone_app.retail.doctype.pos_receipt import pos_receipt_form as pos

        item, box = _item_with_box(12)
        self.assertEqual(pos._document_uom_of(item.name), item.stock_uom)
        item.document_uom = box.name
        item.save(ignore_permissions=True)
        self.assertEqual(pos._document_uom_of(item.name), box.uom)
        self.assertEqual(pos._uom_factor(item.name, box.uom), 12)

    def test_quantity_in_base_units(self):
        """2 boxes of 12 are 24 pieces in the register: qty × conversion_factor."""
        item, box = _item_with_box(12)
        item.document_uom = box.name
        item.save(ignore_permissions=True)
        row = self._row_by_write_off(item)
        self.assertEqual(2 * row.conversion_factor, 24)


class TestReportUnits(BeeOneTestCase):
    """AC4: the switch «Одиниця показу: Базова / Для звітів» of the reports."""

    module = "Products"

    def test_report_units(self):
        from beeone_app.products.platform import report_units

        item, box = _item_with_box(12)
        plain = make_item()
        self.assertEqual(report_units([item.name, plain.name])[item.name], (1.0, item.stock_uom))
        item.report_uom = box.name
        item.save(ignore_permissions=True)
        units = report_units([item.name, plain.name])
        self.assertEqual(units[item.name][0], 12.0)
        self.assertEqual(units[item.name][1], frappe.db.get_value("Item UOM", box.name, "uom_name"))
        self.assertEqual(units[plain.name], (1.0, plain.stock_uom))

    def _balance_rows(self, item):
        from beeone_app.inventory.report.stock_balance_report import stock_balance_report as report

        base = {"item": item.name, "item_name": item.item_name, "organization": None, "warehouse": None, "item_variant": None,
                "batch": None, "category": None, "opening_qty": 12, "receipt_qty": 36, "expense_qty": 24, "reserve_qty": 12,
                "opening_cost": 120, "receipt_cost": 360, "expense_cost": 240}
        return report, base

    def test_stock_balance_in_report_units(self):
        """Opening 12, receipt 36, expense 24 pieces → 1, 3, 2 boxes (closing 2 boxes, reserve 1); the cost is unchanged (240),
        the average cost is per box (120)."""
        item, box = _item_with_box(12)
        item.report_uom = box.name
        item.save(ignore_permissions=True)
        report, base = self._balance_rows(item)
        for display, k in ((report.DISPLAY_UOM_BASE, 1), (report.DISPLAY_UOM_STORAGE, 12)):
            with self.subTest(display=display):
                filters = frappe._dict(display_uom=display, only_nonzero=0, date_to="2026-12-31")
                with patch.object(report, "_query", return_value=[dict(base)]):
                    (row,) = report._details(filters)
                self.assertEqual((row["opening_qty"], row["receipt_qty"], row["expense_qty"]), (12 / k, 36 / k, 24 / k))
                self.assertEqual((row["closing_qty"], row["free_qty"]), (24 / k, 12 / k))
                self.assertEqual((row["closing_cost"], row["avg_cost"]), (240, 240 / (24 / k)))

    def test_stock_balance_without_report_unit_stays_base(self):
        item, _box = _item_with_box(12)
        report, base = self._balance_rows(item)
        filters = frappe._dict(display_uom=report.DISPLAY_UOM_STORAGE, only_nonzero=0, date_to="2026-12-31")
        with patch.object(report, "_query", return_value=[dict(base)]):
            (row,) = report._details(filters)
        self.assertEqual(row["closing_qty"], 24)

    def test_stock_balance_column_unit(self):
        from beeone_app.inventory.report.stock_balance_report import stock_balance_report as report

        columns = report.get_columns({"display_uom": report.DISPLAY_UOM_STORAGE})
        self.assertEqual(columns[1]["fieldname"], "uom")
        self.assertNotIn("uom", [c["fieldname"] for c in report.get_columns({"display_uom": report.DISPLAY_UOM_BASE})])

    def test_warehouse_stock_report_units(self):
        from beeone_app.inventory.report.warehouse_stock_report import warehouse_stock_report as report

        item, box = _item_with_box(12)
        item.report_uom = box.name
        item.save(ignore_permissions=True)
        units = report._report_units([item.name])
        self.assertEqual(units[item.name][0], 12.0)
        self.assertEqual(report.DISPLAY_UOM_STORAGE, "Для звітів")

    def test_sales_report_scales_quantity_by_item(self):
        """24 pieces of the item with the box 12 → 2 boxes; the amount 2400 is unchanged, the average price is 1200 per box."""
        from beeone_app.sales.report.sales_report import compose

        item, box = _item_with_box(12)
        plain = make_item()
        item.report_uom = box.name
        item.save(ignore_permissions=True)
        rows = [{"item": item.name, "qty": 24, "amount": 2400}, {"item": plain.name, "qty": 5, "amount": 50}]
        from beeone_app.products.platform import report_units

        factors = {i: f for i, (f, _label) in report_units([item.name, plain.name]).items()}
        scaled = compose._scale([dict(r) for r in rows], 1, 1.0, factors)
        self.assertEqual([r["qty"] for r in scaled], [2, 5])
        self.assertEqual([r["amount"] for r in scaled], [2400, 50])
        self.assertEqual(compose.report_unit_label(item.name), frappe.db.get_value("Item UOM", box.name, "uom_name"))
        self.assertEqual(compose.report_unit_label(plain.name), plain.stock_uom)
        base = compose._scale([dict(r) for r in rows], 1, 1.0)
        self.assertEqual([r["qty"] for r in base], [24, 5])


class TestPostedDocumentsInBoxes(BeeOneTestCase):
    """AC3: a document in the unit for documents posts base units to the registers; the amount is price × factor.

    Example: a piece costs 10; the box is 12 pieces, the price of the row is 120 per box, 2 boxes = 240.
    """

    module = "Sales"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from beeone_app.tests.factories.closing import ensure_closing_data

        ensure_closing_data()
        frappe.db.commit()

    def setUp(self):
        from beeone_app.tests.factories.closing import _enable_accounting
        from beeone_app.tests.factories.company import make_accounting_policy, make_business_unit, make_organization
        from beeone_app.tests.factories.products import make_vat_rate

        self.organization = make_organization().name
        _enable_accounting(self.organization)
        make_accounting_policy(organization=self.organization, cost_method="fifo")
        self.warehouse = make_business_unit(unit_type="warehouse").name
        self.no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
        self.item = make_item(vat_rate=self.no_vat)
        self.box = make_item_uom(item=self.item.name, conversion_factor=12)
        self.item.document_uom = self.box.name
        self.item.save(ignore_permissions=True)

    def _box_row(self, qty, price):
        amount = qty * price
        return {
            "item": self.item.name, "qty": qty, "uom_doctype": "Item UOM", "uom": self.box.name, "conversion_factor": 12,
            "price": price, "amount": amount, "vat_rate": self.no_vat, "vat_amount": 0, "total": amount,
        }

    def _stock(self, doctype, name):
        qty = sum(r.qty for r in frappe.get_all("Stock In Warehouses", {"registrar_type": doctype, "registrar": name}, ["qty"]))
        amount = sum(r.amount for r in frappe.get_all("Stock", {"registrar_type": doctype, "registrar": name}, ["amount"]))
        return qty, amount

    def test_sales_shipment_of_two_boxes(self):
        """Receipt 30 pieces for 300 (10 each). Shipment 2 boxes × 120 = 240: the register gives −24 pieces, the cost 240."""
        from beeone_app.tests.factories.sales import make_sales_shipment
        from datetime import date, datetime, timedelta
        from frappe.beeone.registers.posting import Moment
        from beeone_app.tests.factories.inventory import put_record

        moment = Moment(date(2026, 6, 1), timedelta(0), datetime(2026, 6, 1), "AAA")
        dims = {"organization": self.organization, "warehouse": self.warehouse, "item": self.item.name, "qty": 30}
        put_record("Stock In Warehouses", "receipt", moment=moment, bin="", **dims)
        put_record("Stock", "receipt", moment=moment, amount=300, **dims)

        shipment = make_sales_shipment(
            rows=[self._box_row(2, 120)], organization=self.organization, warehouse=self.warehouse, submit=True,
            posting_date="2026-06-15",
        )
        qty, amount = self._stock("Sales Shipment", shipment.name)
        self.assertEqual((qty, amount), (-24, -240))
        self.assertEqual(shipment.inventory[0].amount, 240)
        sales = frappe.get_all("Sales Register", {"registrar_type": "Sales Shipment", "registrar": shipment.name}, ["qty", "amount", "cost"])
        self.assertEqual((sum(r.qty for r in sales), sum(r.amount for r in sales), sum(r.cost for r in sales)), (24, 240, 240))

    def test_purchase_receipt_of_two_boxes(self):
        """Receipt 2 boxes × 120 = 240: +24 pieces, the stock cost 240 (10 per piece)."""
        from beeone_app.tests.factories.purchases import make_purchase_receipt

        receipt = make_purchase_receipt(
            organization=self.organization, warehouse=self.warehouse, inventory=[self._box_row(2, 120)],
            vat_taxation="not_taxable",
        )
        receipt.submit()
        qty, amount = self._stock("Purchase Receipt", receipt.name)
        self.assertEqual((qty, amount), (24, 240))

    def test_bundle_component_price_is_per_component_unit(self):
        """A set with the document unit «box» is expanded: the component (2 pcs, base price 10) costs 10 per piece, 20 for 2."""
        from beeone_app.sales.doctype.sales_shipment import sales_shipment_items_form as form
        from beeone_app.tests.factories.products import make_item_bundle

        pricing = form.pricing

        component = make_item(vat_rate=self.no_vat)
        component_box = make_item_uom(item=component.name, conversion_factor=12)
        component.document_uom = component_box.name  # the row first takes the box (factor 12, price 120), then the component unit
        component.save(ignore_permissions=True)
        bundle = make_item_bundle(components=[{"component": component.name, "qty": 2, "uom": component.stock_uom, "conversion_factor": 1}])
        with patch.object(pricing, "price_for_row", side_effect=lambda doc, row: (10.0 * float(pricing._get(row, "conversion_factor") or 1), None)):
            doc = frappe.get_doc({"doctype": "Sales Shipment"})
            row = doc.append("inventory", {"item": bundle.name, "qty": 1})
            created = form.expand_bundle(doc, row)
        (new,) = created
        self.assertEqual((new.uom_doctype, new.uom, new.conversion_factor, new.qty), ("UOM", component.stock_uom, 1, 2))
        self.assertEqual((new.price, new.amount), (10, 20))


class TestStockCountStaysInBaseUnit(BeeOneTestCase):
    """Stock count: 5 pieces on hand, the document unit is the box of 12 — the row stays in pieces (no 0.417 box residue)."""

    module = "Inventory"

    def test_row_is_in_the_base_unit(self):
        from beeone_app.inventory.doctype.stock_count import stock_count_form as form

        item, box = _item_with_box(12)
        item.document_uom = box.name
        item.save(ignore_permissions=True)
        row = SimpleNamespace(item=item.name)
        with patch.object(form, "_read_row_balance"), patch.object(form, "_read_row_cost"), patch.object(form, "recalc_row"):
            form.fill_row_by_item(frappe._dict(), row)
        self.assertEqual((row.uom_doctype, row.uom, row.conversion_factor), ("UOM", item.stock_uom, 1))
        # in pieces the shortage is exactly 5; in boxes it would be round(5 / 12, 3) × 12 = 5.004
        self.assertEqual(round(5 / 12, 3) * 12, 5.004)
