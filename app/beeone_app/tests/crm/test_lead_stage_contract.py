# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract and migration tests for CRM-002 Lead Stage."""
import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.crm import make_lead_stage
from beeone_app.patches.t1010_lead_stage_contract import execute


class TestLeadStageContract(HiveFirmTestCase):
    def test_won_lost_probability_rules(self):
        won = make_lead_stage(title="Виграно тест", stage_kind="won")
        self.assertEqual(float(won.probability), 100.0)

        lost = make_lead_stage(title="Втрачено тест", stage_kind="lost")
        self.assertEqual(float(lost.probability), 0.0)

        open_stage = make_lead_stage(title="Переговори тест", stage_kind="open", probability=60.0)
        self.assertEqual(float(open_stage.probability), 60.0)

    def test_probability_range_validation(self):
        with self.assertRaises(Exception):
            make_lead_stage(title="Невалідна ймовірність", stage_kind="open", probability=150.0)

    def test_migration_preserves_legacy_columns(self):
        stage = make_lead_stage(title="Міграційний етап", stage_kind="open", sort_order=1)
        # Ensure legacy columns exist
        frappe.db.sql('ALTER TABLE "tabLead Stage" ADD COLUMN IF NOT EXISTS "stage_order" int')
        frappe.db.sql('ALTER TABLE "tabLead Stage" ADD COLUMN IF NOT EXISTS "stage_type" varchar(140)')
        frappe.db.set_value("Lead Stage", stage.name, {"stage_order": 5, "stage_type": "in_progress", "sort_order": 0, "stage_kind": None}, update_modified=False)
        frappe.client_cache.delete_value("table_columns::tabLead Stage")

        execute()

        doc = frappe.get_doc("Lead Stage", stage.name)
        self.assertEqual(int(doc.sort_order), 5)
        self.assertEqual(doc.stage_kind, "open")

    def test_permissions(self):
        stage = make_lead_stage(title="Етап прав", stage_kind="open", sort_order=10)
        for role in ["Адміністратор", "Керівник"]:
            with self.subTest(role=role):
                with self.as_user([role]):
                    doc = frappe.get_doc("Lead Stage", stage.name)
                    doc.check_permission("read")
                    doc.check_permission("write")

        for role in ["Менеджер з продажу"]:
            with self.subTest(role=role):
                with self.as_user([role]):
                    doc = frappe.get_doc("Lead Stage", stage.name)
                    doc.check_permission("read")
                    with self.assertRaises(frappe.PermissionError):
                        doc.check_permission("write")
