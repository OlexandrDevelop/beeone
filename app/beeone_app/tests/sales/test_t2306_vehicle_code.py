# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Tests for Vehicle code prefix and migration (T-2306)."""

import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.patches.t2306_vehicle_code_prefix import execute as run_patch


class TestVehicleCodePrefix(HiveFirmTestCase):
    def test_vehicle_autoname_prefix(self):
        doc = frappe.get_doc({
            "doctype": "Vehicle",
            "title": "Тестовий тягач MAN",
            "vehicle_number": "AA1234BB",
        })
        doc.insert(ignore_permissions=True)
        try:
            self.assertTrue(doc.code.startswith("АВ"), f"Code '{doc.code}' must start with 'АВ'")
            self.assertEqual(len(doc.code), 9, f"Code '{doc.code}' must be 9 characters long")
            self.assertEqual(doc.name, doc.code)
            self.assertTrue(doc.code[2:].isdigit(), f"Suffix '{doc.code[2:]}' must be digits")
        finally:
            doc.delete(ignore_permissions=True)

    def test_vehicle_patch_migrates_unprefixed_code(self):
        # Create a record directly with unprefixed code in DB
        unprefixed_code = "0009876"
        frappe.db.sql(
            """INSERT INTO `tabVehicle` (name, code, title, docstatus, creation, modified, modified_by, owner)
               VALUES (%s, %s, %s, 0, NOW(), NOW(), 'Administrator', 'Administrator')
               ON CONFLICT (name) DO NOTHING""",
            (unprefixed_code, unprefixed_code, "Unprefixed Truck"),
        )
        try:
            run_patch()
            expected_code = f"АВ{unprefixed_code}"
            self.assertTrue(frappe.db.exists("Vehicle", expected_code))
            val = frappe.db.get_value("Vehicle", expected_code, "code")
            self.assertEqual(val, expected_code)
        finally:
            frappe.db.sql("""DELETE FROM `tabVehicle` WHERE name IN (%s, %s)""", (unprefixed_code, f"АВ{unprefixed_code}"))
