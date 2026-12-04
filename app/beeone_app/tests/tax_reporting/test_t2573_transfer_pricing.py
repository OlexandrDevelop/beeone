"""T-2573: transfer pricing, MГК and CFC report contracts."""

import json
from unittest.mock import patch

import frappe

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.data import report_kinds
from beeone_app.tax_reporting.forms import controlled_transactions
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization, make_responsible_person
from beeone_app.tests.factories.ledger import make_ledger_entry
from beeone_app.tests.factories.tax_reporting import make_reporting_setting


def _doc(org, kind, appendix_rows=None):
    return frappe._dict({"doctype": "Regulated Report", "organization": org, "report_kind": kind,
                         "periodicity": "year", "year": 2025, "period_number": 1,
                         "period_from": "2025-01-01", "period_to": "2025-12-31", "report_type": "original",
                         "rows": [], "appendix_rows": appendix_rows or [], "flags": frappe._dict()})


class TestT2573TransferPricing(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization(legal_address="01001 Kyiv, Khreshchatyk 1").name
        make_reporting_setting(organization=self.org, tax_office_code="2657",
                               tax_office_name="ГУ ДПС У М.КИЄВІ, ПРАВОБЕРЕЖНА ДПІ")
        make_responsible_person(organization=self.org)

    def _income(self, amount):
        make_ledger_entry("361", "702", amount, self.org, "2025-06-30")

    def test_income_100m_has_no_rows_and_warning(self):
        self._income(100_000_000)
        filters = {"organization": self.org, "date_from": "2025-01-01", "date_to": "2025-12-31"}
        self.assertEqual(controlled_transactions.execute(filters)[1], [])
        self.assertIn("не перевищує 150 млн", controlled_transactions.run_controls(filters)[0]["message"])

    def test_income_200m_selects_only_related_nonresident_over_10m(self):
        self._income(200_000_000)
        rows = [{"counterparty": "Foreign", "amount": 12_000_000}, {"counterparty": "Other", "amount": 5_000_000}]
        parties = [{"name": "Foreign", "country": "DE", "is_related_party": 1, "low_tax_jurisdiction": 0},
                   {"name": "Other", "country": "DE", "is_related_party": 1, "low_tax_jurisdiction": 0}]
        filters = {"organization": self.org, "date_from": "2025-01-01", "date_to": "2025-12-31"}
        with patch.object(controlled_transactions, "_income", return_value=200_000_000), patch.object(
                controlled_transactions, "_turnover", side_effect=[rows, []]), patch.object(
                controlled_transactions.frappe, "get_all", return_value=parties):
            result = controlled_transactions.execute(filters)[1]
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["value"], 12_000_000)

    def test_resident_related_party_is_excluded(self):
        self._income(200_000_000)
        filters = {"organization": self.org, "date_from": "2025-01-01", "date_to": "2025-12-31"}
        with patch.object(controlled_transactions, "_income", return_value=200_000_000), patch.object(
                controlled_transactions, "_turnover", side_effect=[[{"counterparty": "Resident", "amount": 12_000_001}], []]), \
                patch.object(controlled_transactions.frappe, "get_all", return_value=[]):
            self.assertEqual(controlled_transactions.execute(filters)[1], [])

    def test_controlled_transactions_xml_validates(self):
        rows = [{"appendix_code": "КО", "line_no": 1,
                 "data": json.dumps({"counterparty": "Foreign", "country": "DE", "kind": "sale", "amount": 12_000_000})}]
        with patch("beeone_app.tax_reporting.blanks.values._person", return_value=("HEAD", "1234567890")), \
                patch("beeone_app.tax_reporting.xml_forms.profit_return.kved", return_value=("46.90", "Services")):
            files = xml_export.report_files(_doc(self.org, "controlled_transactions", rows))
        self.assertEqual([xml_export.parse(data)[0] for _name, data in files], ["J0104707.xsd", "J0147107.xsd"])

    def test_mgk_notice_xml_validates(self):
        rows = [{"appendix_code": "МГК", "data": json.dumps({"group_name": "Group", "parent_company": "Parent",
                                                                  "country": "DE", "role": "participant"})}]
        with patch("beeone_app.tax_reporting.blanks.values._person", return_value=("HEAD", "1234567890")), \
                patch("beeone_app.tax_reporting.xml_forms.profit_return.kved", return_value=("46.90", "Services")):
            files = xml_export.report_files(_doc(self.org, "mgk_notice", rows))
        self.assertEqual(xml_export.parse(files[0][1])[0], "J1800103.xsd")

    def test_cfc_report_xml_validates(self):
        rows = [{"appendix_code": "КІК", "data": json.dumps({"cfc": "CFC", "country": "DE", "share": 50,
                                                                  "profit": 1000})}]
        with patch("beeone_app.tax_reporting.blanks.values._person", return_value=("HEAD", "1234567890")):
            files = xml_export.report_files(_doc(self.org, "cfc_report", rows))
        self.assertEqual(xml_export.parse(files[0][1])[0], "J0108701.xsd")

    def test_report_kind_contracts(self):
        self.assertEqual((report_kinds.BY_CODE["controlled_transactions"]["form_code"],
                          report_kinds.BY_CODE["mgk_notice"]["form_code"],
                          report_kinds.BY_CODE["cfc_report"]["form_code"]), ("J01", "J18", "J01"))
