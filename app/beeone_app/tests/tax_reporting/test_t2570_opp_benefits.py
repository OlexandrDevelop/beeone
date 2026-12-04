"""Contract tests for 20-ОПП and the quarterly tax-benefits report (T-2570)."""

import re

from beeone_app.tax_reporting.data.report_kinds import BY_CODE
from beeone_app.tax_reporting.forms.objects_20opp import object_types
from beeone_app.tests.base import HiveFirmTestCase


class TestT2570ReportContracts(HiveFirmTestCase):
    def test_object_types_come_from_current_dps_directory(self):
        rows = object_types(page_len=100000)
        self.assertTrue(rows)
        self.assertTrue(all(re.fullmatch(r"\d+", str(code)) for code, _name in rows))

    def test_report_kind_contracts(self):
        self.assertEqual((BY_CODE["objects_20opp"]["form_code"], BY_CODE["objects_20opp"]["form_sub"],
                          BY_CODE["objects_20opp"]["form_version"]), ("J13", "120", "06"))
        self.assertEqual((BY_CODE["tax_benefits"]["form_code"], BY_CODE["tax_benefits"]["form_sub"],
                          BY_CODE["tax_benefits"]["form_version"]), ("J02", "014", "06"))
