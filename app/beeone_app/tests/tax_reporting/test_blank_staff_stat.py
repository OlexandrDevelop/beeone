"""The staff and statistical regulated reports print on their approved blanks (tax_reporting/blanks/forms): the hire
notice, 1-ПВ, 3-ПН, 10-ПОІ, 1-послуги on the blanks of 1С; 1-підприємництво, 1-ціни (пром), the declaration of the
property and income, the books of income (and expenses) and the RRO report on the forms HiveFirm draws itself."""

import json

import frappe

from beeone_app.tax_reporting.blanks import render, values
from beeone_app.tax_reporting.blanks.forms import _html_forms, _staff_common, stat_labour
from beeone_app.tax_reporting.data import report_kinds
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization

KINDS = ("hire_notice", "stat_labour", "stat_vacancies", "stat_disabled", "stat_services", "stat_enterprise_short",
         "stat_prices_industry", "property_income_return", "book_income", "book_income_expense", "retail_report")


def _doc(org, kind, periodicity="year", rows=(), appendix=(), **values_):
    doc = frappe.get_doc({"doctype": "Regulated Report", "organization": org, "report_kind": kind,
                          "periodicity": periodicity, "year": 2025, "period_number": 1, "period_from": "2025-01-01",
                          "period_to": "2025-12-31", "report_type": "original", "posting_date": "2026-01-20", **values_})
    for code, title, value in rows:
        doc.append("rows", {"section": "declaration", "row_code": code, "row_title": title, "value": value})
    for code, number, data in appendix:
        doc.append("appendix_rows", {"appendix_code": code, "line_no": number, "data": json.dumps(data)})
    return doc


class TestStaffStatBlanks(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        report_kinds.ensure_predefined()
        self.org = make_organization().name
        self.name = frappe.db.get_value("Organization", self.org, "full_name") or frappe.db.get_value("Organization", self.org, "title")

    def test_every_kind_has_a_form_module(self):
        for kind in KINDS:
            self.assertTrue(hasattr(values.form_module(kind), "pages"), kind)

    def test_hire_notice_table_grows_with_the_hires(self):
        sheet = _staff_common.sheet("hire_notice")
        rows = [{"G4": "1", "G6S": "1111111111", "G81S": "Іваненко"}, {"G4": "2", "G6S": "2222222222", "G81S": "Петренко"}]
        expanded = render.expand(sheet, {"T1": rows})
        html = render.html(expanded, {**render.table_values({"T1": rows}), "HNAME": "ТОВ «Тест»"})
        self.assertIn("Петренко", html)
        self.assertIn("2222222222", html)
        self.assertGreater(expanded["names"]["HFILL"][1], sheet["names"]["HFILL"][1])

    def test_10poi_lines_in_their_cells(self):
        from beeone_app.tax_reporting.blanks.forms import stat_disabled

        doc = _doc(self.org, "stat_disabled", rows=[("01", "", 30), ("02", "", 1), ("03", "", 1), ("04", "", 1234.5),
                                                     ("05", "", 41150), ("06", "", 0)])
        sheet, v, _tables = stat_disabled.pages(doc, {})[0]
        self.assertEqual((v["R_01"], v["R_02"], v["R_03"], v["R_04"]), ("30", "1", "1", "1 234,5"))
        html = render.html(sheet, v)
        self.assertIn("10-ПОІ", html)
        self.assertIn("41 150,00", html)

    def test_1pv_fund_split(self):
        v = stat_labour.values(_doc(self.org, "stat_labour", "quarter", period_from="2026-01-01", period_to="2026-03-31"))
        self.assertIn("П5010_1", v)
        self.assertEqual(v["П3020_1"], "")  # no hires — an empty cell, not «0»

    def test_services_months(self):
        from beeone_app.tax_reporting.blanks.forms import stat_services

        doc = _doc(self.org, "stat_services", "quarter", rows=[("01.1", "", 120), ("01.2", "", 100), ("02.1", "", 12),
                                                                ("M7", "", 30), ("M8", "", 30), ("M9", "", 40)],
                   period_from="2026-07-01", period_to="2026-09-30")
        html = stat_services.pages(doc, {})[0]
        self.assertIn("ОБСЯГ РЕАЛІЗОВАНИХ ПОСЛУГ", html)
        self.assertIn("120,0", html)
        self.assertIn("40,0", html)

    def test_forms_without_a_1c_blank(self):
        """The forms drawn after the verified approved texts (_official_forms, 2026-11-24)."""
        doc = _doc(self.org, "property_income_return", rows=[("1", "Дохід від підприємницької діяльності", 850000),
                                                              ("4", "Чистий оподатковуваний дохід", 600000),
                                                              ("6", "Сума ПДФО", 108000), ("8", "Сума ВЗ", 30000),
                                                              ("9", "Сплачено", 8000), ("11", "ВЗ до доплати", 30000)])
        html = _html_forms.property_income(doc)
        self.assertIn("ПОДАТКОВА ДЕКЛАРАЦІЯ", html)
        self.assertIn("№ 119", html)
        self.assertIn("850 000,00", html)  # Ф2 graph 4
        self.assertIn("100 000,00", html)  # 1.4 = 108 000 − 8 000 → line 10.11 graph 6 and line 20.1
        self.assertIn("10.15", html)
        doc = _doc(self.org, "book_income", "custom", appendix=[("КД", 1, {"line_no": 1, "entry_date": "2025-03-05",
                                                                         "amount": 1500, "description": "Оплата"})])
        html = _html_forms.income_book(doc)
        self.assertIn("довільній формі", html)
        self.assertIn("05.03.2025", html)
        doc = _doc(self.org, "book_income_expense", appendix=[
            ("КДВ", 1, {"section": "Доходи", "line_no": 1, "entry_date": "2025-03-05", "amount": 1500}),
            ("КДВ", 2, {"section": "Витрати", "line_no": 1, "entry_date": "2025-03-05", "amount": 500, "proof_document": "ПН 7"})])
        html = _html_forms.income_expense_book(doc)
        self.assertIn("№ 261", html)
        self.assertIn("1 000,00", html)  # graph 11 = 1 500 − 500
        doc = _doc(self.org, "stat_enterprise_short", rows=[("revenue", "Чистий дохід", 28119)])
        html = _html_forms.enterprise_short(doc)
        self.assertIn("№ 1-підприємництво", html)
        self.assertIn("№ 96", html)
        self.assertIn("Розділ 8", html)
        doc = _doc(self.org, "stat_prices_industry", "month", appendix=[("ЦП", 1, {"row_no": 1, "product": "Цегла",
                                                                                 "uom": "шт", "price": 12.5})])
        html = _html_forms.prices_industry(doc)
        self.assertIn("Цегла", html)
        self.assertIn("№ 66", html)
        self.assertIn("ЗВІТ ПРО ОПЕРАЦІЇ", _html_forms.retail_report(_doc(self.org, "retail_report", "custom")))

    def test_report_prints_on_its_form(self):
        from beeone_app.tax_reporting.page.regulated_reporting import regulated_reporting as rr

        name = rr.create_report(self.org, "hire_notice", "custom", period_from="2026-01-01", period_to="2026-03-31")
        result = rr.print_html(name)
        self.assertTrue(result["blank"])
        self.assertIn("ПОВІДОМЛЕННЯ", result["html"])
