"""Індексація зарплати (T-2547): the percent by the CPI from the base month, the amount up to the living wage."""

from decimal import Decimal
from unittest.mock import patch

import frappe

from beeone_app.payroll.calc import indexation as ix
from beeone_app.tests.base import HiveFirmTestCase

# the CPI of 1С (ИндексИнфляции) of 2026
CPI_2026 = {1: "1.007", 2: "1.01", 3: "1.017", 4: "1.014", 5: "1.009", 6: "0.999", 7: "1.003", 8: "1.001", 9: "1.021"}


def _cpi():
    return {frappe.utils.getdate(f"2026-{m:02d}-01"): Decimal(v) for m, v in CPI_2026.items()}


class TestIndexation(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        patcher = patch.object(ix, "_cpi", _cpi)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_percent_applies_two_months_after_the_threshold(self):
        base = frappe.utils.getdate("2026-01-01")
        # February–April: 104.2 % > 103 % in April → 4.2 % from June, not in May
        self.assertEqual(ix.indexation_percent(base, "2026-05-01"), 0)
        self.assertEqual(ix.indexation_percent(base, "2026-06-01"), Decimal("4.2"))
        # May–September: over 103 % again in September → the index since the base month, 107.6 %, from November
        self.assertEqual(ix.indexation_percent(base, "2026-10-01"), Decimal("4.2"))
        self.assertEqual(ix.indexation_percent(base, "2026-11-01"), Decimal("7.6"))

    def test_the_amount_is_indexed_up_to_the_living_wage(self):
        with patch.object(ix, "base_month", lambda employee, period: frappe.utils.getdate("2026-01-01")), \
                patch("beeone_app.company.tax_parameters.tax_parameter", lambda *a, **k: 3328):
            # as 1С: June 2026 139.78, November 2026 252.93
            self.assertEqual(ix.calc_indexation("E", "2026-06-01", "ORG", 15000)["amount"], 139.78)
            self.assertEqual(ix.calc_indexation("E", "2026-11-01", "ORG", 4166.67)["amount"], 252.93)
            # an income below the living wage is indexed in full
            self.assertEqual(ix.calc_indexation("E", "2026-06-01", "ORG", 2000)["amount"], 84.0)

    def test_no_base_month_no_indexation(self):
        self.assertEqual(ix.indexation_percent(None, "2026-06-01"), 0)

    def test_the_cpi_is_a_ratio(self):
        doc = frappe.get_doc({"doctype": "Consumer Price Index", "month": "2030-01-15", "index_value": 101.2})
        with self.assertRaises(frappe.ValidationError):
            doc.validate()
        doc.index_value = 1.012
        doc.validate()
        self.assertEqual((str(doc.month), doc.month_key), ("2030-01-01", "2030-01"))
