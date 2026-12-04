"""The financial statements on their blanks (tax_reporting/blanks/forms/fin_*.py): the visible cell of a line, the
amounts in the unit of the form, the fixes of the sheets of 1С, the lines of Ф1/Ф2 (small form), Ф3, Ф4, Ф5."""

import json

import frappe

from beeone_app.tax_reporting.blanks import render
from beeone_app.tax_reporting.blanks.forms import fin_cash_flow, fin_common, fin_equity, fin_notes, fin_statement
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.ledger import make_ledger_entry, make_ledger_policy


def _doc(org, kind, **values):
    base = dict(doctype="Regulated Report", organization=org, report_kind=kind, periodicity="year", year=2026,
                period_number=1, period_from="2026-01-01", period_to="2026-12-31", rows=[], appendix_rows=[])
    return frappe._dict({**base, **values})


class TestFinSheets(HiveFirmTestCase):
    def test_amounts_of_the_form(self):
        self.assertEqual(fin_common.amount(1234.5, 1), "1 234,5")
        self.assertEqual(fin_common.amount(47, 0, brackets=True), "(47)")
        self.assertEqual(fin_common.amount(-10, 1), "(10,0)")
        self.assertEqual(fin_common.amount(0, 0), "")
        self.assertEqual(fin_common.thousands(1250, 0), 1)
        self.assertEqual(str(fin_common.thousands(1250, 1)), "1.3")

    def test_visible_cell_of_a_bracketed_line(self):
        sheet = render.load("fin_f1")["sheets"][0]
        # «знос» 1012: the cell of the form is «_П10124», «П10124» is a service column of 1С out of the print area
        self.assertEqual(fin_common.line_cell(sheet, "П", "1012", 4), "_П10124")
        self.assertEqual(fin_common.line_cell(sheet, "П", "1010", 4), "П10104")

    def test_units_of_the_forms(self):
        self.assertEqual(fin_common.decimals_of(render.load("fin_small")["sheets"][0]), 1)
        self.assertEqual(fin_common.decimals_of(render.load("fin_f1")["sheets"][0]), 0)

    def test_date_boxes_are_not_merged_away(self):
        sheet = fin_common.prepare(render.load("fin_cash_flow")["sheets"][0])
        day = sheet["names"]["ДатаКонцаПериодаОтчетаЧисло"]
        for c1, r1, c2, r2 in sheet["merges"]:
            if c1 < 0 or r1 < 0:
                continue
            inside = c1 <= day[0] <= c2 and r1 <= day[1] <= r2
            self.assertFalse(inside and (r1, c1) != (day[1], day[0]), "the day box is a cell of its own")

    def test_print_area_of_the_notes(self):
        raw = render.load("fin_notes")["sheets"][0]
        sheet = fin_common.prepare(raw)
        self.assertIn("ОбластьПечатиПоВысоте", sheet["names"])
        self.assertLessEqual(max(sheet["rows"]), sheet["names"]["ОбластьПечатиПоВысоте"][3])


class TestFinValues(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name
        make_ledger_policy(organization=self.org, period="2026-01-01", statement_form="small")
        entry = lambda dr, cr, amount, day="2026-03-10": make_ledger_entry(dr, cr, amount, self.org, day)  # noqa: E731
        entry("281", "631", 5000)      # goods bought
        entry("361", "702", 12000)     # sold
        entry("902", "281", 4000)      # their cost
        entry("311", "361", 12000)     # paid by the customer
        entry("631", "311", 3000)      # paid to the supplier

    def _values(self, pages):
        sheet, values, _tables = pages[0]
        return sheet, values

    def test_small_form_balance_and_results(self):
        doc = _doc(self.org, "fin_statement")
        sheet, values = self._values(fin_statement.pages(doc, {"HBOS": "Керівник", "HBUH": "Бухгалтер"}))
        self.assertEqual(values[fin_common.line_cell(sheet, "П", "1100", 4)], "1,0")
        self.assertEqual(values[fin_common.line_cell(sheet, "ПП", "2000", 3)], "12,0")
        self.assertEqual(values[fin_common.line_cell(sheet, "ПП", "2050", 3)], "(4,0)")
        self.assertEqual(values["ДатаКонцаПериодаОтчетаГод"], "2027")
        self.assertEqual(values["ДатаКонцаПериодаОтчетаМесяц"], "01")

    def test_cash_flow_receipts_and_payments(self):
        doc = _doc(self.org, "fin_cash_flow")
        sheet, values = self._values(fin_cash_flow.pages(doc, {}))
        self.assertEqual(values[fin_common.line_cell(sheet, "П", "3000", 3)], "12")
        self.assertEqual(values[fin_common.line_cell(sheet, "П", "3100", 3)], "(3)")

    def test_equity_matrix_from_the_table_of_the_report(self):
        row = {"row": "4100", "title": "Чистий прибуток", "retained": 8, "total": 8}
        doc = _doc(self.org, "fin_equity", appendix_rows=[frappe._dict(data=json.dumps(row))])
        sheet, values = self._values(fin_equity.pages(doc, {}))
        self.assertEqual(values[fin_common.visible(sheet, "П41007")], "8")
        self.assertEqual(values[fin_common.visible(sheet, "П410010")], "8")

    def test_notes_stock_and_receivables(self):
        cells = fin_notes.cells(_doc(self.org, "fin_notes"))
        self.assertEqual(cells["П910_3"], 1000)
        self.assertEqual(cells["П920_3"], 1000)
        self.assertEqual(cells["П650_3"], 9000)
