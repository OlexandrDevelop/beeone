# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract and migration tests for VYR-003 Operation."""
import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.manufacturing import make_operation
from beeone_app.patches.t1012_operation_contract import execute


class TestOperationContract(HiveFirmTestCase):
    def test_non_negative_norm_and_rate(self):
        op = make_operation(title="Операція валідна", norm_hours=2.5, rate=180.0)
        self.assertEqual(float(op.norm_hours), 2.5)
        self.assertEqual(float(op.rate), 180.0)

        with self.assertRaises(Exception):
            make_operation(title="Операція з від'ємною нормою", norm_hours=-1.0, rate=100.0)

        with self.assertRaises(Exception):
            make_operation(title="Операція з від'ємною розцінкою", norm_hours=1.0, rate=-50.0)

    def test_migration_preserves_legacy_columns(self):
        op = make_operation(title="Міграційна операція", norm_hours=0, rate=0)
        # Ensure legacy columns exist
        frappe.db.sql('ALTER TABLE "tabOperation" ADD COLUMN IF NOT EXISTS "standard_time_minutes" float')
        frappe.db.sql('ALTER TABLE "tabOperation" ADD COLUMN IF NOT EXISTS "standard_rate" numeric(15,2)')
        frappe.db.sql('ALTER TABLE "tabOperation" ADD COLUMN IF NOT EXISTS "comment" text')
        frappe.db.set_value(
            "Operation",
            op.name,
            {"standard_time_minutes": 90.0, "standard_rate": 300.0, "comment": "Легасі коментар", "norm_hours": 0, "rate": 0, "description": None},
            update_modified=False,
        )
        frappe.client_cache.delete_value("table_columns::tabOperation")

        execute()

        doc = frappe.get_doc("Operation", op.name)
        self.assertEqual(float(doc.norm_hours), 1.5)
        self.assertEqual(float(doc.rate), 300.0)
        self.assertEqual(doc.description, "Легасі коментар")

    def test_permissions(self):
        op = make_operation(title="Операція прав", norm_hours=1.0, rate=100.0)
        for role in ["Адміністратор", "Керівник виробництва", "Технолог"]:
            with self.subTest(role=role):
                with self.as_user([role]):
                    doc = frappe.get_doc("Operation", op.name)
                    doc.check_permission("read")
                    doc.check_permission("write")
