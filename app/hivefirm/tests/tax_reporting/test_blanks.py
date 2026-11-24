"""A regulated report prints on its approved blank (2026-11-24: «хіба податкова декларація так виглядає?»): the blanks of
the forms of 1С (tax_reporting/blanks) draw with the values of the report in their named cells."""

import os

from hivefirm.tax_reporting.blanks import render, values
from hivefirm.tax_reporting.data import report_kinds
from hivefirm.tests.base import HiveFirmTestCase
from hivefirm.tests.factories.company import make_organization


class TestBlanks(HiveFirmTestCase):
    def test_every_blank_loads(self):
        names = [f[:-5] for f in os.listdir(render.HERE) if f.endswith(".json")]
        self.assertGreaterEqual(len(names), 15)
        for name in names:
            data = render.load(name)
            self.assertTrue(data["sheets"], name)
            self.assertTrue(data["sheets"][0]["rows"], name)

    def test_vat_declaration_cells(self):
        sheet = render.load("vat_return")["sheets"][0]
        html = render.html(sheet, {"HNAME": "ТОВ «Тест»", "R11GA": "1 000,00", "R11GB": "200,00"})
        self.assertIn("ПОДАТКОВА  ДЕКЛАРАЦІЯ", html)
        self.assertIn("ТОВ «Тест»", html)
        self.assertIn("1 000,00", html)
        self.assertIn("200,00", html)
        # the placeholders of 1С («0», empty dates) are not printed
        self.assertNotIn("00010101000000", html)

    def test_report_on_its_blank(self):
        from hivefirm.tax_reporting.page.regulated_reporting import regulated_reporting as rr

        report_kinds.ensure_predefined()
        org = make_organization().name
        name = rr.create_report(org, "stat_disabled", "year", 2025, 1)
        result = rr.print_html(name)
        self.assertTrue(result["blank"])
        self.assertIn("10-ПОІ", result["html"])
        self.assertIn('class="hf-blank"', result["html"])

    def test_kind_without_blank_prints_the_screen_form(self):
        from hivefirm.tax_reporting.page.regulated_reporting import regulated_reporting as rr

        report_kinds.ensure_predefined()
        org = make_organization().name
        name = rr.create_report(org, "stat_vacancies", "custom", period_from="2026-03-01", period_to="2026-03-31")
        self.assertTrue(rr.print_html(name)["blank"])
        self.assertIsNone(values.BLANKS.get("tax_calc_pit"))
