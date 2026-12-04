# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE
"""NOM-018 contract: docs/номенклатура/штрихкоди.md (#249158), not task fields.

Docs-vs-task conflicts (task not edited): barcode is Data(200) in docs, 50 in
the task; the docs name the variant field `item_variant` (task: `variant`),
make `uom` required, and have no `deletion_mark` field. Docs win.
Deferred without mocks: composite uom (classifier | Item UOM), barcode_type
auto-detection, GS1 check digit, weighed/internal codes, right "Зміна штрихкодів"
(no role is mapped in docs), scanner, cascade delete.
"""

from pathlib import Path
import csv

import frappe

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.products import make_item, make_item_variant


class TestNom018ItemBarcodeStructure(HiveFirmTestCase):
    module = "Products"

    def setUp(self):
        super().setUp()
        self.assertTrue(
            frappe.db.exists("DocType", "Item Barcode"),
            "DocType 'Item Barcode' is not installed in the database",
        )

    def values(self, **values):
        if "item" not in values:
            item = make_item(item_type="stock")
            values["item"] = item.name
            values.setdefault("uom", item.stock_uom)
        return {"doctype": "Item Barcode", "barcode": "T" + make_tag(), **values}

    def insert(self, **values):
        return frappe.get_doc(self.values(**values)).insert(ignore_permissions=True)

    def test_barcode_fields(self):
        meta = frappe.get_meta("Item Barcode")
        self.assertFalse(meta.is_tree)
        self.assertFalse(meta.is_submittable)
        for name, kind, options in (
            ("barcode", "Data", None), ("item", "Link", "Item"),
            ("item_variant", "Link", "Item Variant"), ("batch", "Link", "Item Batch"),
            ("uom", "Link", "UOM"), ("created_on", "Datetime", None),
        ):
            field = meta.get_field(name)
            self.assertIsNotNone(field, name)
            self.assertEqual(field.fieldtype, kind, name)
            if options:
                self.assertEqual(field.options, options, name)
        self.assertEqual(meta.get_field("barcode_type").fieldtype, "Select")
        options = (meta.get_field("barcode_type").options or "").split("\n")
        for value in ("ean13", "ean8", "upca", "itf14", "internal", "weighed", "other"):
            self.assertIn(value, options)
        barcode = meta.get_field("barcode")
        self.assertEqual(int(barcode.length), 200)
        self.assertTrue(barcode.unique)
        for name in ("barcode", "item", "uom"):
            self.assertTrue(meta.get_field(name).reqd, name)
        for name in ("item_variant", "batch"):
            self.assertFalse(meta.get_field(name).reqd, name)
        self.assertTrue(meta.get_field("created_on").read_only)

    def test_create_and_read_back(self):
        doc = self.insert()
        saved = frappe.get_doc("Item Barcode", doc.name)
        self.assertEqual(saved.barcode, doc.barcode)
        self.assertEqual(saved.item, doc.item)
        self.assertTrue(saved.created_on)

    def test_required_barcode(self):
        for barcode in (None, ""):
            with self.subTest(barcode=barcode):
                with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)):
                    self.insert(barcode=barcode)

    def test_required_item(self):
        with self.assertRaises((frappe.ValidationError, frappe.MandatoryError)):
            self.insert(item=None, uom=make_item().stock_uom)

    def test_barcode_unique_in_register(self):
        first = self.insert()
        with self.assertRaises(frappe.ValidationError):
            self.insert(barcode=first.barcode)

    def test_barcode_length_200(self):
        code = "Z" + make_tag()
        code = (code + "9" * 200)[:200]
        doc = self.insert(barcode=code)
        self.assertEqual(frappe.db.get_value("Item Barcode", doc.name, "barcode"), code)
        with self.assertRaises((frappe.ValidationError, frappe.CharacterLengthExceededError)):
            self.insert(barcode=code + "9")

    def test_missing_links_rejected(self):
        for field in ("item", "item_variant", "batch"):
            with self.subTest(field=field):
                with self.assertRaises(frappe.ValidationError):
                    self.insert(**{field: "NO-SUCH-" + make_tag()})

    def test_variant_link_stored(self):
        item = make_item(item_type="stock", use_variants=1)
        variant = make_item_variant(item=item.name)
        doc = self.insert(item=item.name, uom=item.stock_uom, item_variant=variant.name)
        self.assertEqual(frappe.db.get_value("Item Barcode", doc.name, "item_variant"), variant.name)

    def test_factory_make_barcode(self):
        from beeone_app.tests.factories import products

        self.assertTrue(callable(getattr(products, "make_item_barcode", None)), "make_item_barcode missing")
        doc = products.make_item_barcode()
        self.assertTrue(frappe.db.exists("Item Barcode", doc.name))
        self.assertTrue(frappe.db.exists("Item", doc.item))
        other = products.make_item_barcode()
        self.assertNotEqual(doc.barcode, other.barcode)
        item = make_item(item_type="stock")
        custom = products.make_item_barcode(item=item.name, uom=item.stock_uom)
        self.assertEqual(custom.item, item.name)

    def test_administrator_actions(self):
        existing = self.insert()
        values = self.values()
        with self.as_user(["Адміністратор"]):
            frappe.get_doc("Item Barcode", existing.name).check_permission("read")
            created = frappe.get_doc(values).insert()
            self.assertTrue(frappe.db.exists("Item Barcode", created.name))
            self.assertTrue(frappe.get_list("Item Barcode", filters={"name": existing.name}))

    def test_unrelated_role_denied(self):
        existing = self.insert()
        values = self.values()
        with self.as_user(["Менеджер сервісу"]):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc("Item Barcode", existing.name).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(values).insert()

    def test_translations(self):
        root = Path(__file__).resolve().parents[2]
        translations = {}
        for folder in ("core", "products"):
            with (root / folder / "translations" / "uk.csv").open(encoding="utf-8") as stream:
                translations.update({row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2})
        for source in ("Item Barcode", "Barcode"):
            self.assertTrue(translations.get(source), source)
