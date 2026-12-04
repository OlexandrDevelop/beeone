"""Податковий розрахунок (4ДФ, Д1) on its blank (tax_reporting/blanks/forms/tax_calc_pit.py): the title page with the
lines of розділ I by month, Д1 by застрахована особа and month, 4ДФ by person; the paid income of 4ДФ from the net paid."""

import json

import frappe

from beeone_app.tax_reporting.blanks import values
from beeone_app.tax_reporting.blanks.forms import tax_calc_pit
from beeone_app.tax_reporting.report.unified_tax_calculation import unified_tax_calculation as utc
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization


def _row(code, data):
    return frappe._dict(appendix_code=code, data=json.dumps(data))


class TestTaxCalcBlank(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name
        rows = [
            {"tin": "1111111111", "full_name": "Перша Особа", "ssc_category": "1", "earning_type": "2025-10",
             "ssc_base": 10000, "ssc_accrued": 2200},
            {"tin": "1111111111", "full_name": "Перша Особа", "ssc_category": "1", "earning_type": "2025-11",
             "ssc_base": 12000, "ssc_accrued": 2640},
        ]
        self.doc = frappe._dict(
            name="RR-TEST", organization=self.org, report_kind="ssc_report", year=2025, period_number=4,
            period_from="2025-10-01", period_to="2025-12-31", report_type="original", posting_date="2026-01-20",
            appendix_rows=[_row("ЄСВ", r) for r in rows], rows=[],
        )

    def test_title_page_lines_by_month(self):
        v = tax_calc_pit.title_values(self.doc)
        self.assertEqual(v["2"], [10000, 12000, 0])
        self.assertEqual(v["3"], [2200, 2640, 0])
        self.assertEqual(v["8"], 4840)
        self.assertEqual(v["105"], [1, 1, 0])

    def test_pages_of_the_form(self):
        head = values.header(self.doc)
        pages = tax_calc_pit.pages(self.doc, head)
        self.assertEqual(len(pages), 2)  # the title page and Д1; no 4ДФ rows for a new organization
        title, d1 = pages
        self.assertIn("ПОДАТКОВИЙ РОЗРАХУНОК", title)
        self.assertIn("Розділ I. Нарахування доходу та єдиного внеску", title)
        self.assertIn("4 840,00", title)
        self.assertIn("Таблиця 1. Відомості про нарахування заробітної плати", d1)
        self.assertIn("Перша Особа", d1)
        self.assertIn("22 000,00", d1)  # Усього графа 16/17
        self.assertIn("10.2025", d1)

    def test_print_through_the_framework(self):
        html = values.printable(self.doc)
        self.assertIn("hf-blank-page", html)
        self.assertIn("Додаток 1", html)

    def test_paid_income_from_the_net(self):
        amounts = {"accrued": 10000.0, "pit": 1800.0, "military_levy": 500.0}
        self.assertEqual(utc._paid(amounts, 7700.0), (10000.0, 1800.0, 500.0))
        self.assertEqual(utc._paid(amounts, 0), (0.0, 0.0, 0.0))
        gross, pit, levy = utc._paid({"accrued": 0.0, "pit": 0.0, "military_levy": 0.0}, 7700.0)
        self.assertEqual((gross, pit, levy), (10000.0, 1800.0, 500.0))
