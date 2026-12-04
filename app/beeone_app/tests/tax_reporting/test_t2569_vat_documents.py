"""Tests for T-2569: VAT Payer Table, VAT Stop Explanation, and D3 Appendix."""

import json
from unittest.mock import patch

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.data.report_kinds import BY_CODE
from beeone_app.tax_reporting.forms import vat_payer_table, vat_stop_explanation
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization


class TestVATDocuments(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization(vat_number="123456789012").name

    def test_vat_payer_table_kind(self):
        """Check vat_payer_table kind form codes."""
        kind = BY_CODE.get("vat_payer_table")
        self.assertIsNotNone(kind, "vat_payer_table kind not found")
        self.assertEqual(kind["form_code"], "J13")
        self.assertEqual(kind["form_sub"], "123")
        self.assertEqual(kind["form_version"], "04")
        self.assertEqual(kind["xsd_name"], "J1312304.xsd")

    def test_vat_stop_explanation_kind(self):
        """Check vat_stop_explanation kind form codes."""
        kind = BY_CODE.get("vat_stop_explanation")
        self.assertIsNotNone(kind, "vat_stop_explanation kind not found")
        self.assertEqual(kind["form_code"], "J13")
        self.assertEqual(kind["form_sub"], "126")
        self.assertEqual(kind["form_version"], "03")
        self.assertEqual(kind["xsd_name"], "J1312603.xsd")

    def test_vat_payer_table_generator(self):
        """Test vat_payer_table form generator with sales data."""
        filters = {
            "organization": self.org,
            "date_to": getdate(),
        }

        columns, rows = vat_payer_table.execute(filters)
        self.assertIsNotNone(columns)
        self.assertIsInstance(rows, list)

    def test_vat_payer_table_controls(self):
        """Test vat_payer_table controls."""
        filters = {
            "organization": self.org,
            "date_to": getdate(),
        }

        checks = vat_payer_table.run_controls(filters)
        self.assertIsInstance(checks, list)
        self.assertGreater(len(checks), 0)

    def test_vat_stop_explanation_function_exists(self):
        """Test that vat_stop_explanation has make_stop_explanation function."""
        self.assertTrue(hasattr(vat_stop_explanation, "make_stop_explanation"))
