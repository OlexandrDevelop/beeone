"""The XML of the regulated reports that had none: 1-підприємництво (S0400124 / S0400123), 1-ціни (пром) (S0401212),
1-послуги (S2601008) — built from a Regulated Report, validated by the XSD (xml_export.build), listed by M.E.Doc."""
import json

import frappe

from beeone_app.tax_reporting import medoc_export, xml_export
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization, make_responsible_person
from beeone_app.tests.factories.ledger import make_ledger_account, make_ledger_entry
from beeone_app.tests.factories.tax_reporting import make_reporting_setting

NEW_KINDS = ("stat_enterprise_short", "stat_prices_industry", "stat_services")
WITHOUT_XML = ("stat_disabled", "stat_vacancies", "military_headcount", "tck_hire_notice")


def report(kind, org, periodicity, start, end, rows=None, appendix_rows=None):
    return frappe._dict({"doctype": "Regulated Report", "report_kind": kind, "organization": org,
                         "periodicity": periodicity, "period_from": start, "period_to": end,
                         "report_type": "original", "rows": rows or [], "appendix_rows": appendix_rows or [],
                         "flags": frappe._dict()})


def row(code, value):
    return frappe._dict({"row_code": code, "value": value, "text_value": None})


class TestXmlMissingForms(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization(legal_address="01001 місто Київ, вул. Хрещатик 1").name
        # the code of the main activity as the organization keeps it (the classifier is not needed here)
        frappe.db.set_value("Organization", self.org, "main_kved", "62.01")
        make_reporting_setting(organization=self.org, tax_office_code="2657", tax_office_name="ГУ ДПС У М.КИЄВІ")
        make_responsible_person(organization=self.org, person_name="Керівник Тестовий")
        for code in ("361", "702", "703", "64", "631", "152", "281"):
            if not frappe.db.exists("Ledger Account", code):
                make_ledger_account(code=code)

    def xml(self, doc):
        files = xml_export.report_files(doc)
        self.assertEqual(len(files), 1)
        return xml_export.parse(files[0][1])

    def test_services_2026_row_100(self):
        doc = report("stat_services", self.org, "quarter", "2026-07-01", "2026-09-30",
                     rows=[row("01.1", 120.0), row("01.2", 100.0), row("02.1", 0), row("M7", 30.0), row("M8", 30.0),
                           row("M9", 40.0)])
        xsd, head, body = self.xml(doc)
        self.assertEqual(xsd, "S2601008.xsd")
        self.assertEqual((head["PERIOD_TYPE"], head["PERIOD_MONTH"]), ("2", "9"))
        self.assertEqual((body["A100_1"], body["A100_2"], body["A100_3"], body["A100_4"]), ("100.0", "30.0", "30.0", "40.0"))
        self.assertNotIn("ZERO_ZVIT", body)

    def test_services_empty_quarter_is_zero_and_2025_is_refused(self):
        _xsd, _head, body = self.xml(report("stat_services", self.org, "quarter", "2026-01-01", "2026-03-31"))
        self.assertEqual(body["ZERO_ZVIT"], "1")
        with self.assertRaises(xml_export.XmlExportError):
            xml_export.report_files(report("stat_services", self.org, "quarter", "2025-10-01", "2025-12-31"))

    def test_prices_industry_table(self):
        lines = [frappe._dict({"appendix_code": "ЦП", "line_no": n, "data": json.dumps(data, ensure_ascii=False)})
                 for n, data in enumerate(({"row_no": 1, "product": "Цегла М-100", "uom": "шт", "price": 12.345,
                                            "price_previous": 11.5, "index": 107.3},
                                           {"row_no": 2, "product": "Блок газобетонний", "uom": "м3", "price": 2500}), 1)]
        doc = report("stat_prices_industry", self.org, "month", "2026-10-01", "2026-10-31", appendix_rows=lines)
        xsd, head, body = self.xml(doc)
        self.assertEqual(xsd, "S0401212.xsd")
        self.assertEqual((head["PERIOD_TYPE"], head["PERIOD_MONTH"]), ("1", "10"))
        self.assertEqual(body["T1RXXXXG1S"], {1: "Цегла М-100", 2: "Блок газобетонний"})
        self.assertEqual(body["T1RXXXXG2S"], {1: "шт", 2: "м3"})
        self.assertEqual(body["T1RXXXXG4"], {1: "12.35", 2: "2500.00"})
        self.assertEqual(body["T1RXXXXG5"], {1: "11.50"})
        self.assertNotIn("ZERO_ZVIT", body)

    def test_prices_industry_without_sales_is_zero(self):
        _xsd, _head, body = self.xml(report("stat_prices_industry", self.org, "month", "2026-10-01", "2026-10-31"))
        self.assertEqual(body["ZERO_ZVIT"], "1")

    def test_enterprise_2025_from_the_ledger(self):
        make_ledger_entry("361", "702", 150000, self.org, "2025-06-30")
        make_ledger_entry("152", "631", 40000, self.org, "2025-07-31")
        make_ledger_entry("281", "631", 25000, self.org, "2025-08-31")
        doc = report("stat_enterprise_short", self.org, "year", "2025-01-01", "2025-12-31")
        xsd, head, body = self.xml(doc)
        self.assertEqual(xsd, "S0400124.xsd")
        self.assertEqual((head["PERIOD_TYPE"], head["PERIOD_YEAR"]), ("5", "2025"))
        self.assertEqual(body["A300_5"], "40.0")
        self.assertEqual(body["T1RXXXXG1S"], {1: "62.01"})
        self.assertEqual(body["T1RXXXXG7"], {1: "40.0"})
        self.assertEqual(body["A300_17"], "25.0")  # гр.16 the goods at the end of the year
        self.assertEqual(body["T2RXXXXG12"], {1: "25.0"})
        self.assertEqual(body["A2100_1"], "40")
        self.assertEqual(body["A1400_10"], "40")

    def test_enterprise_2024_uses_s0400123(self):
        xsd, _head, body = self.xml(report("stat_enterprise_short", self.org, "year", "2024-01-01", "2024-12-31"))
        self.assertEqual(xsd, "S0400123.xsd")
        self.assertIn("FIRM_EDRPOU", body)

    def test_medoc_lists_the_new_kinds_only(self):
        for kind in NEW_KINDS + WITHOUT_XML:
            if not frappe.db.exists("Report Kind", kind):
                frappe.get_doc({"doctype": "Report Kind", "code": kind, "title": kind}).insert(ignore_permissions=True)
        kinds = medoc_export.xml_kinds()
        for kind in NEW_KINDS:
            self.assertIn(kind, kinds)
        for kind in WITHOUT_XML:
            self.assertNotIn(kind, kinds)
