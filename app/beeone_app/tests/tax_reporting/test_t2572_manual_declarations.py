import json
from unittest.mock import patch

import frappe

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.data import report_kinds
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization, make_responsible_person
from beeone_app.tests.factories.tax_reporting import make_reporting_setting


def _doc(org, kind, code, data):
    return frappe._dict({"doctype": "Regulated Report", "organization": org, "report_kind": kind,
                         "periodicity": "quarter", "year": 2026, "period_number": 3,
                         "period_from": "2026-07-01", "period_to": "2026-09-30", "report_type": "original",
                         "rows": [], "appendix_rows": [{"appendix_code": code, "line_no": 1,
                         "data": json.dumps(data)}], "flags": frappe._dict()})


class TestT2572ManualDeclarations(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization(legal_address="01001 Kyiv, Khreshchatyk 1").name
        make_reporting_setting(organization=self.org, tax_office_code="2657", tax_office_name="ГУ ДПС у м. Києві")
        make_responsible_person(organization=self.org)

    def test_report_kind_contracts(self):
        self.assertEqual((report_kinds.BY_CODE["eco_tax"]["form_code"], report_kinds.BY_CODE["rent_tax"]["form_code"],
                          report_kinds.BY_CODE["tourist_tax"]["form_code"]), ("J03", "J08", "J03"))
        self.assertEqual([a["appendix_code"] for a in report_kinds.APPENDICES["eco_tax"]], ["Д1", "Д2", "Д3"])

    def test_each_manual_declaration_exports_main_and_appendix(self):
        cases = [("eco_tax", "Д1", "J0302006.xsd", "J0320106.xsd"),
                 ("rent_tax", "Д1", "J0800108.xsd", "J0810108.xsd"),
                 ("tourist_tax", "Д", "J0303507.xsd", "J0313507.xsd")]
        for kind, code, main, appendix in cases:
            with patch("beeone_app.tax_reporting.xml_forms.profit_return.kved", return_value=("46.90", "Services")), \
                    patch("beeone_app.tax_reporting.xml_forms.profit_return.signers",
                          return_value={"HBOS": "HEAD", "HKBOS": "1234567890"}):
                files = xml_export.report_files(_doc(self.org, kind, code, {"pollution_code": "001.1.001", "tax_amount": 100,
                                                                             "nights": 2, "place": "Kyiv"}))
            self.assertEqual([xml_export.parse(data)[0] for _name, data in files], [main, appendix])

    def test_empty_manual_declaration_is_rejected(self):
        with self.assertRaises(xml_export.XmlExportError):
            xml_export.report_files(_doc(self.org, "tourist_tax", "Д", {}))
