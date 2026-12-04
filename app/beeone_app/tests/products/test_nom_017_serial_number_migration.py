"""PostgreSQL populated migration evidence: preservation, reruns and conflicts."""

import frappe

from beeone_app.products.doctype.serial_number.serial_number import on_doctype_update
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.products import (
    make_item,
    make_item_batch,
    make_item_variant,
    make_serial_number,
)


class TestSerialNumberMigration(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache

        frappe.db.set_single_value("BeeOne Settings", "use_serial_numbers", 1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)

    def test_owner_deletion_with_variant_and_batch_references(self):
        item = make_item(use_serial_numbers=1, use_variants=1, use_batches=1)
        variant = make_item_variant(item=item.name)
        batch = make_item_batch(item=item.name)
        serial = make_serial_number(item=item.name, item_variant=variant.name, batch=batch.name)
        frappe.delete_doc("Item", item.name, ignore_permissions=True)
        for doc in (item, variant, batch, serial):
            self.assertFalse(frappe.db.exists(doc.doctype, doc.name))

    def test_populated_idempotence_and_conflict_preservation(self):
        first = make_serial_number()
        second = make_serial_number(item=first.item)
        before = frappe.db.sql('SELECT name, item, serial_number, code FROM "tabSerial Number" ORDER BY name')
        on_doctype_update()
        on_doctype_update()
        self.assertEqual(before, frappe.db.sql('SELECT name, item, serial_number, code FROM "tabSerial Number" ORDER BY name'))
        self.assertTrue(frappe.db.exists("Item", first.item))
        frappe.db.sql('DROP INDEX hf_serial_identity_unique')
        frappe.db.set_value("Serial Number", second.name, "serial_number", first.serial_number)
        with self.assertRaisesRegex(frappe.ValidationError, "uniqueness conflicts"):
            on_doctype_update()
        for name in (first.name, second.name):
            self.assertEqual(frappe.db.get_value("Serial Number", name, "item"), first.item)
            self.assertEqual(frappe.db.get_value("Serial Number", name, "serial_number"), first.serial_number)
        frappe.db.set_value("Serial Number", second.name, "serial_number", second.serial_number)
        on_doctype_update()
