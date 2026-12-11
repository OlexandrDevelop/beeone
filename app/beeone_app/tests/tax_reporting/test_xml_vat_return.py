# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The XML of the VAT return (tax_reporting/xml_forms/vat_return.py): the declaration J0200126 from the lines of the
report, Д1 J0200526 (table 1.1 only the tax invoices not registered in ЄРПН, table 2.1 by supplier and period, 2.2 the
adjustments of the credit), Д2 J0215226 (line 21 by the suppliers, the largest credit first), the package linked by
LINKED_DOCS; every file is validated by the XSD of ДПС when it is built."""

import json
from unittest.mock import patch

import frappe

from beeone_app.tax_reporting import xml_export
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_accounting_policy, make_organization
from beeone_app.tests.factories.tax_reporting import make_reporting_setting
from beeone_app.tests.factories.vat import make_tax_invoice

HEAD = ("ВЛАДИСЛАВ ЧОРНОБАЙ", "3474613973")
# the credit of 20 % is line 10.1 of the form (F10.1A / F10.1B); without the sum of art. 200¹.3 the whole negative value
# is over it (19.1) and is carried forward (21)
LINES = {"1": 4254108.92, "6.1": 850821.79, "10.1": 850822, "F10.1A": 4469453.85, "F10.1B": 893890.77,
         "13": 893890.77, "16": 893890.77, "19": 79567, "16.1": 973458, "18": 122636, "F19.1": 122636, "22": 122636}


def _person(organization, kind):
    return HEAD if kind == "head" else ("", "")


class TestXmlVatReturn(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.vat_number = "1" + frappe.generate_hash(length=11).translate(str.maketrans("abcdef", "234567"))[:11]
        self.org = make_organization(vat_number=self.vat_number).name
        make_accounting_policy(organization=self.org, vat_payer=1, vat_return_periodicity="month")
        make_reporting_setting(organization=self.org, tax_office_code="2657",
                               tax_office_name="ГУ ДПС У М.КИЄВІ, ПРАВОБЕРЕЖНА ДПІ")

    def _report(self, appendix=(), report_type="original", lines=LINES):
        return frappe.get_doc({
            "doctype": "Regulated Report", "organization": self.org, "report_kind": "vat_return",
            "periodicity": "month", "year": 2026, "period_number": 8, "period_from": "2026-08-01",
            "period_to": "2026-08-31", "report_type": report_type,
            "rows": [{"row_code": code, "value": value} for code, value in lines.items()],
            "appendix_rows": [{"appendix_code": "D1", "line_no": n, "data": json.dumps(row)}
                              for n, row in enumerate(appendix, 1)],
        })

    def _files(self, doc):
        with patch("beeone_app.tax_reporting.blanks.values._person", _person):
            return [(name, *xml_export.parse(data)) for name, data in xml_export.report_files(doc)]

    def _rows(self):
        unregistered = make_tax_invoice(summary=True, organization=self.org)
        registered = make_tax_invoice(summary=True, organization=self.org)
        frappe.db.set_value("Tax Invoice", registered.name, {"erpn_status": "registered",
                                                              "erpn_reg_date": "2026-08-10"})
        supply = {"section": "supply", "adjustment": 0, "source_type": "Tax Invoice"}
        purchase = {"section": "purchase", "adjustment": 0, "source_type": "VAT Credit"}
        return [
            {**supply, "tin": "431019326554", "invoice_number": "29", "invoice_date": "2026-08-31", "base": 200533,
             "vat": 40106.6, "source": unregistered.name},
            {**supply, "tin": "385068226570", "invoice_number": "1", "invoice_date": "2026-08-04", "base": 193683.33,
             "vat": 38736.67, "source": registered.name},
            {**purchase, "tin": "436324109139", "invoice_number": "2848", "invoice_date": "2026-08-03",
             "base": 461136, "vat": 92227.2},
            {**purchase, "tin": "436324109139", "invoice_number": "2849", "invoice_date": "2026-08-06",
             "base": 461136, "vat": 92227.2},
            {**purchase, "tin": "254831908278", "invoice_number": "184", "invoice_date": "2026-07-15",
             "base": 668750, "vat": 133750},
            {**purchase, "tin": "314819226572", "invoice_number": "9", "invoice_date": "2026-06-13", "base": -1000,
             "vat": -200, "adjustment": 1},
        ]

    def test_the_declaration_with_d1_and_d2(self):
        files = self._files(self._report(self._rows()))
        self.assertEqual([f[1] for f in files], ["J0200126.xsd", "J0200526.xsd", "J0215226.xsd"])
        (main_name, _x, head, body), (d1_name, _y, d1_head, d1), (d2_name, _z, _h, d2) = files
        self.assertTrue(main_name.startswith("26570") and "J0200126" in main_name and main_name.endswith("2657.xml"))
        self.assertEqual([d["FILENAME"] for d in head["LINKED_DOCS"]["DOC"]], [d1_name, d2_name])
        self.assertEqual(d1_head["C_DOC_SUB"], "005")
        # the declaration: whole hryvnias, the lines of the report by the map of the blank
        self.assertEqual((body["HZ"], body["HZY"], body["HZM"]), ("1", "2026", "8"))
        self.assertEqual(body["HSTI"], "ГУ ДПС У М.КИЄВІ, ПРАВОБЕРЕЖНА ДПІ")
        self.assertEqual(body["HNPDV"], self.vat_number)
        expected = {"R11GA": "4254109", "R11GB": "850822", "R90GB": "850822", "R101GB": "893891", "R160GB": "79567",
                    "R161GB": "79567", "R170GB": "973458", "R190GB": "122636", "R191GB": "122636",
                    "R210GB": "122636", "HD1": "1", "HD2": "1", "HBOS": HEAD[0], "HKBOS": HEAD[1]}
        self.assertEqual({k: body.get(k) for k in expected}, expected)
        # the base of 10.1 is the base of the credit at 20 % of the report, not the base of all rates of table 2.1
        self.assertEqual(body["R101GA"], "4469454")
        self.assertNotIn("R200GB", body)
        self.assertNotIn("R180GB", body)
        # Д1 table 1.1: only the tax invoice not registered in ЄРПН
        self.assertEqual(d1["T111RXXXXG2"], {1: "431019326554"})
        self.assertEqual(d1["T111RXXXXG3D"], {1: "31082026"})
        self.assertEqual(d1["T111RXXXXG4S"], {1: "29"})
        self.assertEqual(d1["T111RXXXXG6"], {1: "200533.00"})
        self.assertEqual(d1["T111RXXXXG7"], {1: "40106.60"})
        self.assertEqual((d1["R0111G6"], d1["R0111G7"]), ("200533", "40107"))
        # table 2.1: one row per supplier and period of the tax invoice, by the TIN
        self.assertEqual(d1["T21RXXXXG2"], {1: "254831908278", 2: "436324109139"})
        self.assertEqual(d1["T21RXXXXG31"], {1: "7", 2: "8"})
        self.assertEqual(d1["T21RXXXXG10"], {1: "133750.00", 2: "184454.40"})
        self.assertEqual((d1["R021G6"], d1["R021G7"], d1["R021G10"]), ("1591022", "318204", "318204"))
        # table 2.2: the adjustment of the credit
        self.assertEqual((d1["T22RXXXXG2"], d1["T22RXXXXG311"], d1["T22RXXXXG312"]),
                         ({1: "314819226572"}, {1: "6"}, {1: "2026"}))
        self.assertEqual((d1["T22RXXXXG4"], d1["T22RXXXXG5"], d1["R022G8"]), ({1: "-1000.00"}, {1: "-200.00"}, "-200"))
        # Д2: line 21 on the largest credit
        self.assertEqual((d2["T1RXXXXG2"], d2["T1RXXXXG3"], d2["T1RXXXXG4"]), ({1: "8"}, {1: "2026"},
                                                                            {1: "436324109139"}))
        self.assertEqual((d2["T1RXXXXG51"], d2["T1RXXXXG6"], d2["T1RXXXXG10"]), ({1: "8"}, {1: "122636.00"},
                                                                              {1: "122636.00"}))
        self.assertEqual((d2["R01G6"], d2["R01G10"]), ("122636", "122636"))

    def test_the_negative_value_is_spread_over_several_suppliers(self):
        lines = {**LINES, "18": 200000, "22": 200000}
        _main, _d1, (_n, _x, _h, d2) = self._files(self._report(self._rows(), lines=lines))
        self.assertEqual(d2["T1RXXXXG4"], {1: "436324109139", 2: "254831908278"})
        self.assertEqual(d2["T1RXXXXG6"], {1: "184454.40", 2: "15545.60"})
        self.assertEqual(d2["R01G6"], "200000")

    def test_without_appendix_rows_only_the_declaration(self):
        files = self._files(self._report())
        self.assertEqual(len(files), 1)
        _name, _x, head, body = files[0]
        self.assertNotIn("LINKED_DOCS", head)
        self.assertNotIn("HD1", body)
        self.assertEqual(body["R101GA"], "4469454")
        self.assertEqual(body["R210GB"], "122636")

    def test_a_new_original_is_marked_hzn(self):
        _name, _x, head, body = self._files(self._report(report_type="new_original"))[0]
        self.assertEqual(head["C_DOC_TYPE"], "1")
        self.assertEqual(body["HZN"], "1")
        self.assertNotIn("HZ", body)

    def test_a_correcting_report_needs_the_filed_declaration(self):
        # the correction is the уточнюючий розрахунок J0217026 (test_vat_return_audit): it corrects a filed declaration
        with self.assertRaises(xml_export.XmlExportError) as caught:
            self._files(self._report(report_type="correcting"))
        self.assertIn("немає поданої декларації", str(caught.exception))

    def test_a_wrong_date_of_a_tax_invoice_names_it(self):
        rows = [{"section": "purchase", "tin": "436324109139", "invoice_number": "1452", "invoice_date": "0206-05-07",
                 "base": 158976, "vat": 31795.2, "source": "УО000000144-26", "source_type": "VAT Credit"}]
        with self.assertRaises(xml_export.XmlExportError) as caught:
            self._files(self._report(rows))
        self.assertIn("УО000000144-26", str(caught.exception))
