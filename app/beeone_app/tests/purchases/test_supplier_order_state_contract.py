# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe

from beeone_app.patches import t1017_supplier_order_state_contract
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.purchases import make_supplier_order_state


class TestSupplierOrderStateContract(HiveFirmTestCase):
    def test_auto_code_generation(self):
        tag = frappe.generate_hash(length=6)
        s1 = make_supplier_order_state(title=f"SOS Auto 1 {tag}")
        s2 = make_supplier_order_state(title=f"SOS Auto 2 {tag}")

        self.assertTrue(s1.code)
        self.assertTrue(s2.code)
        self.assertEqual(len(s1.code), 9)
        self.assertEqual(len(s2.code), 9)
        self.assertTrue(s1.code.isdigit())
        self.assertTrue(s2.code.isdigit())
        self.assertNotEqual(s1.code, s2.code)
        self.assertGreater(int(s2.code), int(s1.code))

    def test_title_validation(self):
        tag = frappe.generate_hash(length=6)

        # Empty title throws
        doc = frappe.new_doc("Supplier Order State")
        doc.state_group = "open"
        with self.assertRaises((frappe.ValidationError, ValueError)):
            doc.insert(ignore_permissions=True)

        # Duplicate title throws
        title = f"Unique SOS Title {tag}"
        s1 = make_supplier_order_state(title=title)
        s2_doc = frappe.new_doc("Supplier Order State")
        s2_doc.title = title
        s2_doc.state_group = "open"
        with self.assertRaises(frappe.ValidationError):
            s2_doc.insert(ignore_permissions=True)

        # Allowed if existing is marked for deletion
        frappe.db.set_value("Supplier Order State", s1.name, "deletion_mark", 1)
        frappe.db.commit()

        s3 = frappe.new_doc("Supplier Order State")
        s3.title = title
        s3.state_group = "open"
        s3.insert(ignore_permissions=True)
        self.assertTrue(s3.name)

    def test_state_group_validation(self):
        for group in ["open", "in_progress", "completed", "canceled"]:
            s = make_supplier_order_state(state_group=group)
            self.assertEqual(s.state_group, group)

        with self.assertRaises((frappe.ValidationError, ValueError)):
            make_supplier_order_state(state_group="invalid_group")

    def test_color_validation(self):
        for valid_hex in ["#123456", "#ABCDEF", "#abcdef", "#000000", "#FFFFFF"]:
            s = make_supplier_order_state(color=valid_hex)
            self.assertEqual(s.color, valid_hex)

        for invalid_color in ["red", "123456", "#GGG", "#12345", "#1234567"]:
            with self.assertRaises((frappe.ValidationError, ValueError)):
                make_supplier_order_state(color=invalid_color)

    def test_sort_order_validation(self):
        tag = frappe.generate_hash(length=6)
        s1 = make_supplier_order_state(title=f"SOS Sort 1 {tag}")
        self.assertIsNotNone(s1.sort_order)
        self.assertGreaterEqual(s1.sort_order, 0)

        # Negative sort order throws
        with self.assertRaises((frappe.ValidationError, ValueError)):
            make_supplier_order_state(sort_order=-5)

    def test_predefined_protection(self):
        tag = frappe.generate_hash(length=6)
        doc = frappe.new_doc("Supplier Order State")
        doc.title = f"Predefined State {tag}"
        doc.state_group = "open"
        doc.predefined_id = f"predefined_test_{tag}"
        doc.insert(ignore_permissions=True)

        # Cannot change group
        doc.state_group = "completed"
        with self.assertRaises(frappe.ValidationError):
            doc.save(ignore_permissions=True)

        doc.reload()

        # Cannot set deletion_mark
        doc.deletion_mark = 1
        with self.assertRaises(frappe.ValidationError):
            doc.save(ignore_permissions=True)

        doc.reload()

        # Cannot delete
        with self.assertRaises(frappe.ValidationError):
            doc.delete(ignore_permissions=True)

    def test_migration_patch(self):
        tag = frappe.generate_hash(length=6)
        s = make_supplier_order_state(title=f"Legacy SOS {tag}")
        frappe.db.sql('UPDATE "tabSupplier Order State" SET "code" = NULL WHERE "name" = %s', (s.name,))
        frappe.db.commit()

        # Run patch
        t1017_supplier_order_state_contract.execute()

        updated_code = frappe.db.get_value("Supplier Order State", s.name, "code")
        self.assertTrue(updated_code)
        self.assertEqual(len(updated_code), 9)
        self.assertTrue(updated_code.isdigit())

        # Predefined states must exist
        for predefined_id in ["state_open", "state_in_progress", "state_completed", "state_canceled"]:
            self.assertTrue(
                frappe.db.exists("Supplier Order State", {"predefined_id": predefined_id}),
                f"Predefined state {predefined_id} was not seeded by migration",
            )
