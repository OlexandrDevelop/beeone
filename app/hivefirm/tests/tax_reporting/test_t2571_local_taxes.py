from types import SimpleNamespace
from unittest.mock import patch

from hivefirm.tax_reporting.forms.local_taxes import amount, months_in_year
from hivefirm.tests.base import HiveFirmTestCase


class TestLocalTaxes(HiveFirmTestCase):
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
        with patch("hivefirm.tax_reporting.forms.local_taxes.tax_parameter", return_value=8647):
            self.assertEqual(amount(estate, 2026), 8647)
        self.assertEqual(amount(old, 2026), 0)
