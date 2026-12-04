# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe

from beeone_app.patches import t1018_resource_kind_contract
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.services import make_resource_kind


class TestResourceKindContract(HiveFirmTestCase):
    def test_auto_code_generation(self):
        tag = frappe.generate_hash(length=6)
        k1 = make_resource_kind(title=f"RK Test Auto 1 {tag}")
        k2 = make_resource_kind(title=f"RK Test Auto 2 {tag}")

        self.assertTrue(k1.code)
        self.assertTrue(k2.code)
        self.assertEqual(len(k1.code), 9)
        self.assertEqual(len(k2.code), 9)
        self.assertTrue(k1.code.isdigit())
        self.assertTrue(k2.code.isdigit())
        self.assertNotEqual(k1.code, k2.code)
        self.assertGreater(int(k2.code), int(k1.code))

    def test_title_validation(self):
        tag = frappe.generate_hash(length=6)
        # Empty title throws
        doc = frappe.new_doc("Resource Kind")
        doc.resource_type = "equipment"
        with self.assertRaises((frappe.ValidationError, ValueError)):
            doc.insert(ignore_permissions=True)

        # Duplicate title throws
        title = f"Unique Kind Title {tag}"
        k1 = make_resource_kind(title=title)
        k2_doc = frappe.new_doc("Resource Kind")
        k2_doc.title = title
        k2_doc.resource_type = "equipment"
        with self.assertRaises(frappe.ValidationError):
            k2_doc.insert(ignore_permissions=True)

        # Duplicate title allowed if existing has deletion_mark=1
        frappe.db.set_value("Resource Kind", k1.name, "deletion_mark", 1)
        frappe.db.commit()

        k3 = frappe.new_doc("Resource Kind")
        k3.title = title
        k3.resource_type = "equipment"
        k3.insert(ignore_permissions=True)
        self.assertTrue(k3.name)
        self.assertEqual(k3.title, title)

    def test_color_validation(self):
        # Valid colors
        for valid_hex in ["#123456", "#ABCDEF", "#abcdef", "#000000", "#FFFFFF"]:
            k = make_resource_kind(color=valid_hex)
            self.assertEqual(k.color, valid_hex)

        # Invalid colors
        for invalid_color in ["red", "123456", "#GGG", "#12345", "#1234567"]:
            with self.assertRaises((frappe.ValidationError, ValueError)):
                make_resource_kind(color=invalid_color)

    def test_resource_type_validation(self):
        for valid_type in ["employee", "equipment", "workplace", "room"]:
            k = make_resource_kind(resource_type=valid_type)
            self.assertEqual(k.resource_type, valid_type)

        with self.assertRaises((frappe.ValidationError, ValueError)):
            make_resource_kind(resource_type="invalid_type")

    def test_migration_patch(self):
        tag = frappe.generate_hash(length=6)
        # Create a record and simulate legacy state without code
        k = make_resource_kind(title=f"Legacy RK {tag}")
        frappe.db.sql('UPDATE "tabResource Kind" SET "code" = NULL WHERE "name" = %s', (k.name,))
        frappe.db.commit()

        # Execute migration
        t1018_resource_kind_contract.execute()

        # Verify code was populated
        updated_code = frappe.db.get_value("Resource Kind", k.name, "code")
        self.assertTrue(updated_code)
        self.assertEqual(len(updated_code), 9)
        self.assertTrue(updated_code.isdigit())
