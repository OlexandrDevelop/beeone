# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Units of the rows of documents: the unit chosen in a row is the base one or a packing of the item.

Source of truth: docs/номенклатура/одиниці-виміру.md. Example: a plaster kept in kg, «Мішок» = 30 kg. 9.50 per kg is
285.00 per bag; 10 bags are 300 kg in the registers.
"""

import frappe

from beeone_app.core.api import field_changed
from beeone_app.core.forms import registry
from beeone_app.products import units
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.products import make_item, make_item_uom, make_uom

FACTOR = 30


class TestDocumentUnits(BeeOneTestCase):
    module = "Products"

    def setUp(self):
        super().setUp()
        self.item = make_item()
        self.bag = make_item_uom(item=self.item.name, conversion_factor=FACTOR)

    def change(self, doctype, table, uom, **values):
        row = {
            "doctype": frappe.get_meta(doctype).get_field(table).options, "name": "r1", "idx": 1, "item": self.item.name, "qty": 10,
            "uom_doctype": "UOM", "uom": self.item.stock_uom, "conversion_factor": 1, "price": 9.5, "amount": 95, **values, "uom": uom,
        }
        doc = {"doctype": doctype, "name": f"new-{doctype}", "__islocal": 1, "currency": "UAH", table: [row]}
        return field_changed(doc, f"{table}.uom", row_name="r1")["doc"][table][0]

    def test_the_unit_of_the_classifier_becomes_the_packing(self):
        """Every document with a factor in the row: «Мішок» is 30 kg and the price follows it."""
        for doctype, table in (
            ("Customer Order", "inventory"), ("Customer Order", "services"), ("Sales Shipment", "inventory"),
            ("Sales Invoice for Payment", "inventory"), ("Purchase Receipt", "inventory"), ("Supplier Order", "inventory"),
            ("Supplier Return", "inventory"), ("Supplier Invoice for Payment", "inventory"), ("Landed Cost", "costs"),
            ("Consignor Report", "inventory"), ("Commission Agent Report", "inventory"), ("Service Act", "services"),
        ):
            with self.subTest(doctype=doctype, table=table):
                row = self.change(doctype, table, self.bag.uom)
                self.assertEqual((row["uom_doctype"], row["uom"], row["conversion_factor"]), ("Item UOM", self.bag.name, FACTOR))
                self.assertEqual((row["qty"], row["price"]), (10, 285))

    def test_documents_without_a_price(self):
        for doctype, table in (
            ("Production", "products"), ("Production", "materials"), ("Production Order", "products"), ("Production Order", "materials"),
            ("Stock Transfer", "inventory"), ("Warehouse Issue Order", "inventory"), ("Warehouse Receipt Order", "inventory"),
            ("Stock Write-off", "inventory"), ("Stock Surplus", "inventory"), ("Stock Count", "inventory"),
        ):
            with self.subTest(doctype=doctype, table=table):
                row = self.change(doctype, table, self.bag.uom)
                self.assertEqual((row["uom_doctype"], row["uom"], row["conversion_factor"]), ("Item UOM", self.bag.name, FACTOR))

    def test_back_to_the_base_unit(self):
        row = self.change(
            "Customer Order", "inventory", self.item.stock_uom, uom_doctype="Item UOM", conversion_factor=FACTOR, price=285, amount=2850
        )
        self.assertEqual((row["uom_doctype"], row["uom"], row["conversion_factor"], row["price"]), ("UOM", self.item.stock_uom, 1, 9.5))

    def test_a_foreign_unit_is_put_back(self):
        row = self.change("Customer Order", "inventory", make_uom().name)
        self.assertEqual((row["uom_doctype"], row["uom"], row["conversion_factor"], row["price"]), ("UOM", self.item.stock_uom, 1, 9.5))

    def test_a_document_without_a_factor_takes_the_base_unit_only(self):
        self.assertEqual([u["uom"] for u in units.units_of(self.item.name, base_only=True)], [self.item.stock_uom])
        self.assertIsNone(units.resolve_unit(self.item.name, self.bag.uom, "Processor Report Product"))

    def test_the_list_of_the_column(self):
        found = units.search_units("UOM", "", "name", 0, 20, {"item": self.item.name})
        self.assertEqual([r[0] for r in found], [self.item.stock_uom, self.bag.uom])
        self.assertEqual(units.search_units("UOM", "", "name", 0, 20, {}), [])
        frappe.db.set_value("Item UOM", self.bag.name, "disabled", 1)
        self.assertEqual([r[0] for r in units.search_units("UOM", "", "name", 0, 20, {"item": self.item.name})], [self.item.stock_uom])

    def test_the_save_puts_the_pair_right(self):
        """A row filled past the form (API, a basis, the assistant): the packing and its factor, not «1 bag = 1 kg»."""
        doc = frappe.new_doc("Customer Order")
        doc.append("inventory", {"item": self.item.name, "qty": 10, "uom_doctype": "UOM", "uom": self.bag.uom, "conversion_factor": 1})
        units.validate_units(doc)
        row = doc.inventory[0]
        self.assertEqual((row.uom_doctype, row.uom, row.conversion_factor), ("Item UOM", self.bag.name, FACTOR))
        doc.inventory[0].update({"uom_doctype": "UOM", "uom": make_uom().name})
        with self.assertRaises(frappe.ValidationError):
            units.validate_units(doc)

    def test_every_table_with_a_factor_has_a_handler(self):
        """A new document with the pair `uom_doctype` + `uom` cannot be left without the recount of the factor."""
        missing = []
        for child in frappe.get_all("DocField", filters={"fieldname": "uom_doctype", "parenttype": "DocType"}, pluck="parent"):
            if not frappe.get_meta(child).has_field("conversion_factor"):
                continue
            for parent in frappe.get_all("DocField", filters={"fieldtype": "Table", "options": child, "parenttype": "DocType"}, fields=["parent", "fieldname"]):
                if not registry.get_on_change(parent.parent, f"{parent.fieldname}.uom"):
                    missing.append(f"{parent.parent}.{parent.fieldname}")
        self.assertEqual(missing, [])

    def test_a_typed_price_is_not_replaced_by_the_price_type(self):
        """The spec of `uom`: price × k_new / k_old, the register is read only for an empty price."""
        from unittest.mock import patch

        from beeone_app.sales.doctype.customer_order import pricing

        doc = frappe.new_doc("Customer Order")
        doc.price_type = "any"
        for price, expected in ((9.5, 285), (0, 270)):
            row = doc.append("inventory", {"item": self.item.name, "qty": 1, "price": price, "uom_doctype": "Item UOM", "uom": self.bag.name, "conversion_factor": 1})
            with patch.object(pricing, "price_for_row", return_value=(270.0, None)), patch(
                "beeone_app.pricing.discount_engine.apply_automatic_discounts"
            ):
                for handler in registry.get_on_change("Customer Order", "inventory.uom"):
                    handler(doc, row=row)
            self.assertEqual(row.price, expected)

    def test_the_picker_writes_the_packing(self):
        from beeone_app.inventory import picker

        doc = frappe.new_doc("Customer Order")
        meta = frappe.get_meta("Customer Order Inventory")
        selected = {"item": self.item.name, "uom": self.bag.uom, "qty": 2, "conversion_factor": FACTOR, "price": 285}
        line = doc.append("inventory", {"item": self.item.name})
        picker._fill_line(doc, line, selected, meta)
        self.assertEqual((line.uom_doctype, line.uom, line.conversion_factor, line.price), ("Item UOM", self.bag.name, FACTOR, 285))
        self.assertTrue(picker._same_row(meta, line, selected))  # the second choice adds to the same row

    def test_fill_places_uom_scales_the_price(self):
        from beeone_app.core import table_processing

        doc = frappe.new_doc("Supplier Order")
        row = doc.append("inventory", {"item": self.item.name, "qty": 1, "price": 9.5, "uom_doctype": "UOM", "uom": self.item.stock_uom, "conversion_factor": 1})
        table_processing._fill_places_uom(doc, "inventory", [row], {}, row.meta)
        self.assertEqual((row.uom, row.conversion_factor, row.price), (self.bag.name, FACTOR, 285))

    def test_a_derived_document_keeps_the_unit_of_a_packing(self):
        """The tax invoice and the documents on the basis hold a plain link to the classifier: «Мішок», not an empty unit."""
        from beeone_app.sales.doctype.sales_shipment.sales_shipment_basis_docs import tax_invoice_rows

        doc = frappe.new_doc("Sales Shipment")
        doc.append("inventory", {"item": self.item.name, "qty": 2, "uom_doctype": "Item UOM", "uom": self.bag.name, "conversion_factor": FACTOR})
        doc.append("inventory", {"item": self.item.name, "qty": 60, "uom_doctype": "UOM", "uom": self.item.stock_uom})
        self.assertEqual([r["uom"] for r in tax_invoice_rows(doc)], [self.bag.uom, self.item.stock_uom])

    def test_the_exchange_with_1c_is_written_as_it_came(self):
        doc = frappe.new_doc("Customer Order")
        doc.append("inventory", {"item": self.item.name, "qty": 1, "uom_doctype": "UOM", "uom": make_uom().name, "conversion_factor": 1})
        frappe.flags.in_migration_utp = True
        try:
            units.validate_units(doc)
        finally:
            frappe.flags.in_migration_utp = False
        self.assertEqual(doc.inventory[0].conversion_factor, 1)

    def test_plain_links_take_the_factor(self):
        doc = frappe.new_doc("Bill of Materials")
        doc.append("materials", {"item": self.item.name, "qty": 1, "uom": self.bag.uom, "conversion_factor": 1})
        units.validate_units(doc)
        self.assertEqual((doc.materials[0].uom, doc.materials[0].conversion_factor), (self.bag.uom, FACTOR))


class TestItemBaseUnit(BeeOneTestCase):
    module = "Products"

    def test_the_card_always_shows_the_base_unit_first(self):
        item = make_item()
        make_item_uom(item=item.name, conversion_factor=12)
        doc = frappe.get_doc("Item", item.name)
        doc.run_method("onload")
        self.assertEqual([(r.is_base, r.uom, r.conversion_factor) for r in doc.uom_rows][0], (1, item.stock_uom, 1))
        self.assertEqual(len(doc.uom_rows), 2)
        doc.save(ignore_permissions=True)  # the shown row is not written as a packing
        self.assertEqual(frappe.db.count("Item UOM", {"item": item.name}), 1)
        self.assertEqual(doc.uom_rows[0].is_base, 1)

    def test_a_new_card_has_a_unit(self):
        from beeone_app.core.api import new_doc_defaults

        doc = new_doc_defaults("Item")
        self.assertEqual(doc.stock_uom, "штука")
        self.assertEqual([(r.is_base, r.uom) for r in doc.uom_rows], [(1, "штука")])

    def test_the_base_unit_of_an_item_with_a_packing_of_that_unit(self):
        item = make_item()
        box = make_item_uom(item=item.name, conversion_factor=12)
        doc = frappe.get_doc("Item", item.name)
        doc.stock_uom = box.uom
        with self.assertRaises(frappe.ValidationError):
            doc.save(ignore_permissions=True)

    def test_the_usual_unit_follows_the_type_of_a_new_card(self):
        doc = {"doctype": "Item", "name": "new-item-1", "__islocal": 1, "item_type": "work", "stock_uom": "штука", "uom_rows": []}
        changed = field_changed(doc, "item_type")["doc"]
        self.assertEqual((changed["stock_uom"], changed["uom_rows"][0]["uom"]), ("година", "година"))
        doc["stock_uom"] = "кілограм"  # chosen by the user
        self.assertEqual(field_changed(doc, "item_type")["doc"]["stock_uom"], "кілограм")

    def test_the_base_unit_of_a_used_item_is_fixed(self):
        from unittest.mock import patch

        doc = frappe.get_doc("Item", make_item().name)
        doc.stock_uom = make_uom().name
        with patch("beeone_app.products.units.posted_document_of", return_value="Видаткова накладна 1"):
            with self.assertRaises(frappe.ValidationError):
                doc.save(ignore_permissions=True)
        doc.reload()
        doc.stock_uom = unit = make_uom().name
        doc.save(ignore_permissions=True)
        self.assertEqual(doc.uom_rows[0].uom, unit)
