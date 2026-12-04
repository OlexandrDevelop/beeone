import datetime
from types import SimpleNamespace
from unittest.mock import patch

import frappe

from beeone_app.tax_reporting.forms.local_taxes import amount, months_in_year
from beeone_app.tax_reporting import xml_export
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.tax_reporting import make_reporting_setting
from beeone_app.tests.base import HiveFirmTestCase


class TestLocalTaxes(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization(legal_address="Україна, 03062, м. Київ, вул. Тестова, 1").name
        make_reporting_setting(organization=self.org, tax_office_code="2657", tax_office_name="ГУ ДПС у м. Києві")
        self._legal_head = patch("beeone_app.tax_reporting.xml_forms.local_taxes.common.legal_head", return_value={
            "HNAME": "Тестова організація", "HTIN": "12345678", "HLOC": "Україна, 03062, м. Київ",
            "HSTI": "ГУ ДПС у м. Києві", "HKVED": "01.10"})
        self._legal_head.start()
        self._signers = patch("beeone_app.tax_reporting.xml_forms.local_taxes.common.signers",
                              return_value={"HBOS": "Тестовий Керівник", "HKBOS": "1234567890"})
        self._signers.start()

    def tearDown(self):
        self._legal_head.stop()
        self._signers.stop()
        super().tearDown()

    def _report(self, kind):
        return frappe._dict(name=None, doctype="Regulated Report", organization=self.org, report_kind=kind,
                            periodicity="year", period_from="2026-01-01", period_to="2026-12-31", year=2026,
                            period_number=1, report_type="original", appendix_rows=[], rows=[], flags=frappe._dict())

    def _object(self, kind, katottg, **values):
        defaults = {"doctype": "Local Tax Object", "organization": self.org, "object_kind": kind,
                    "title": f"Об'єкт {katottg}", "katottg": katottg, "valid_from": "2026-01-01"}
        defaults.update(values)
        return frappe.get_doc(defaults).insert(ignore_permissions=True)

    def test_months_in_year(self):
        self.assertEqual(months_in_year(SimpleNamespace(valid_from="2026-03-15", valid_to=None), 2026), 10)
        self.assertEqual(months_in_year(SimpleNamespace(valid_from="2025-01-01", valid_to="2026-06-10"), 2026), 5)

    def test_land_and_vehicle(self):
        land = SimpleNamespace(object_kind="land", land_right="own", normative_value=1000000, rate_percent=1,
                               valid_from="2026-01-01", valid_to=None)
        rent = SimpleNamespace(object_kind="land", land_right="rent", rent_year=24000,
                               valid_from="2026-07-01", valid_to=None)
        vehicle = SimpleNamespace(object_kind="vehicle", made_year=2023, valid_from="2026-01-01", valid_to=None)
        self.assertEqual(amount(land, 2026), 10000)
        self.assertEqual(amount(rent, 2026), 12000)
        self.assertEqual(amount(vehicle, 2026), 25000)

    def test_real_estate_and_old_vehicle(self):
        estate = SimpleNamespace(object_kind="real_estate", organization="ORG", area_m2=100,
                                 rate_min_wage_percent=1, valid_from="2026-01-01", valid_to=None)
        old = SimpleNamespace(object_kind="vehicle", made_year=2019, valid_from="2026-01-01", valid_to=None)
        with patch("beeone_app.tax_reporting.forms.local_taxes.tax_parameter", return_value=8647):
            self.assertEqual(amount(estate, 2026), 8647)
        self.assertEqual(amount(old, 2026), 0)

    def test_land_xml_xsd_and_separate_katottg_declarations(self):
        self._object("land", "UA80000000000875983", land_right="own", area_ha=1, normative_value=1000000,
                     rate_percent=1, cadastral_number="8000000000:08:759:0001")
        self._object("land", "UA46000000000012345", land_right="own", area_ha=2, normative_value=2000000,
                     rate_percent=1, cadastral_number="4600000000:00:123:0001")
        files = xml_export.report_files(self._report("land_tax"), datetime.date(2026, 11, 20))
        self.assertEqual(len(files), 2)
        self.assertEqual([xml_export.parse(data)[0] for _name, data in files], ["J0602008.xsd", "J0602008.xsd"])
        self.assertEqual({xml_export.parse(data)[2]["HKATOTTG"] for _name, data in files},
                         {"UA80000000000875983", "UA46000000000012345"})

    def test_real_estate_xml_xsd_with_d2(self):
        self._object("real_estate", "UA80000000000875983", area_m2=100, rate_min_wage_percent=1)
        files = xml_export.report_files(self._report("real_estate_tax"), datetime.date(2026, 11, 20))
        self.assertEqual([xml_export.parse(data)[0] for _name, data in files], ["J0302108.xsd", "J0312208.xsd"])

    def test_transport_xml_xsd(self):
        self._object("vehicle", "UA80000000000875983", vehicle_model="Test", made_year=2023,
                     first_registration_year=2023)
        files = xml_export.report_files(self._report("transport_tax"), datetime.date(2026, 11, 20))
        self.assertEqual([xml_export.parse(data)[0] for _name, data in files], ["J0303604.xsd"])
