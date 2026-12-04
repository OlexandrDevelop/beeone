# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe

from beeone_app.patches import t1015_lead_source_contract
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.crm import make_lead_source


class TestLeadSourceContract(HiveFirmTestCase):
    def test_auto_code_generation(self):
        tag = frappe.generate_hash(length=6)
        s1 = make_lead_source(title=f"LS Auto 1 {tag}")
        s2 = make_lead_source(title=f"LS Auto 2 {tag}")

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
        doc = frappe.new_doc("Lead Source")
        with self.assertRaises((frappe.ValidationError, ValueError)):
            doc.insert(ignore_permissions=True)

        # Duplicate title throws
        title = f"Unique LS Title {tag}"
        s1 = make_lead_source(title=title)
        s2_doc = frappe.new_doc("Lead Source")
        s2_doc.title = title
        with self.assertRaises(frappe.ValidationError):
            s2_doc.insert(ignore_permissions=True)

        # Allowed if existing has deletion_mark=1
        frappe.db.set_value("Lead Source", s1.name, "deletion_mark", 1)
        frappe.db.commit()

        s3 = frappe.new_doc("Lead Source")
        s3.title = title
        s3.insert(ignore_permissions=True)
        self.assertTrue(s3.name)

    def test_monthly_cost_validation(self):
        s = make_lead_source(monthly_cost=1500.50)
        self.assertEqual(float(s.monthly_cost), 1500.50)

        # Negative cost throws
        with self.assertRaises((frappe.ValidationError, ValueError)):
            make_lead_source(monthly_cost=-100)

    def test_is_inactive(self):
        s = make_lead_source(is_inactive=1)
        self.assertEqual(s.is_inactive, 1)

    def test_migration_patch(self):
        tag = frappe.generate_hash(length=6)
        s = make_lead_source(title=f"Legacy LS {tag}")
        frappe.db.sql('UPDATE "tabLead Source" SET "code" = NULL WHERE "name" = %s', (s.name,))
        frappe.db.commit()

        t1015_lead_source_contract.execute()

        updated_code = frappe.db.get_value("Lead Source", s.name, "code")
        self.assertTrue(updated_code)
        self.assertEqual(len(updated_code), 9)
        self.assertTrue(updated_code.isdigit())
