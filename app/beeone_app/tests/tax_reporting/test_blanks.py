"""A regulated report prints on its approved blank (2026-11-24: «хіба податкова декларація так виглядає?»): the blanks of
the forms of 1С (tax_reporting/blanks) draw with the values of the report in their named cells."""

import os

from beeone_app.tax_reporting.blanks import render, values
from beeone_app.tax_reporting.data import report_kinds
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization


class TestBlanks(BeeOneTestCase):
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

    def test_portrait_forms_print_portrait_and_wide_ones_landscape(self):
        page = '<div class="hf-blank-page"><table class="hf-blank" style="width:{}px"></table></div>'
        # the VAT declaration is 930 px wide: a portrait form, only scaled to the sheet
        self.assertNotIn("page:land;", values.fit_pages(page.format(930)))
        self.assertIn(".hf-fit-0{zoom:0.788}", values.fit_pages(page.format(930)))
        # the register of the annex 6 and the annexes of the notes are 1100 px and more
        both = values.fit_pages(page.format(930) + page.format(1347))
        self.assertNotIn(".hf-fit-0{page:land", both)
        self.assertIn(".hf-fit-1{page:land", both)
        for name, sheets in (("vat_return", (0, 1, 2, 3, 4, 5, 7)), ("fin_f1", (0,)), ("ep_fop", (0, 1)), ("ep_llc", (0,))):
            for n in sheets:
                html = render.html(render.fit(render.load(name)["sheets"][n]), {})
                self.assertLess(values.page_width(html), values.LANDSCAPE, f"{name} {n}")

    def test_report_on_its_blank(self):
        from beeone_app.tax_reporting.page.regulated_reporting import regulated_reporting as rr

        report_kinds.ensure_predefined()
        org = make_organization().name
        name = rr.create_report(org, "stat_disabled", "year", 2025, 1)
        result = rr.print_html(name)
        self.assertTrue(result["blank"])
        self.assertIn("10-ПОІ", result["html"])
        self.assertIn('class="hf-blank"', result["html"])

    def test_kind_without_blank_prints_the_screen_form(self):
        from beeone_app.tax_reporting.page.regulated_reporting import regulated_reporting as rr

        report_kinds.ensure_predefined()
        org = make_organization().name
        name = rr.create_report(org, "stat_vacancies", "custom", period_from="2026-03-01", period_to="2026-03-31")
        self.assertTrue(rr.print_html(name)["blank"])
        self.assertIsNone(values.BLANKS.get("tax_calc_pit"))


class TestVatBlank(BeeOneTestCase):
    def test_appendix_1_has_every_invoice_with_numbers_and_totals(self):
        import json

        import frappe

        from beeone_app.tax_reporting.blanks.forms import vat_return

        rows = [{"section": "supply", "tin": "123456789012", "invoice_date": "2026-10-0%d" % (n + 1),
                 "invoice_number": str(n + 1), "base": 1000, "vat": 200} for n in range(3)]
        rows.append({"section": "purchase", "tin": "210987654321", "invoice_date": "2026-09-30", "invoice_number": "7",
                     "base": 500, "vat": 100})
        doc = frappe._dict(report_kind="vat_return", rows=[], organization=None,
                           appendix_rows=[frappe._dict(appendix_code="D1", data=json.dumps(r)) for r in rows])
        pages = vat_return.pages(doc, {})
        self.assertEqual(len(pages), 2)
        sheet, values_, tables = pages[1]
        self.assertEqual(len(tables["T111"]), 3)
        self.assertEqual(values_["R0111G6"], "3 000,00")
        self.assertEqual(values_["R0111G7"], "600,00")
        self.assertEqual(values_["R021G10"], "100,00")
        self.assertEqual(tables["T21"][0]["G31"], "09")
        html = render.html(render.expand(sheet, tables), {**values_, **render.table_values(tables)})
        self.assertIn("03.10.2026", html)
        self.assertIn(">3<", html)  # the rows are numbered
