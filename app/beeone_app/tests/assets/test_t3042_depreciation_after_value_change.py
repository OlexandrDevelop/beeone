# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3042 AC1-AC2: depreciation after a change of the value (modernization, impairment) without a new term.

Source of truth: docs/майно/нарахування-амортизації.md (А2), модернізація-майна.md; НП(С)БО 7 п. 27 (a change of the value —
a new calculation over the rest of the term / of the volume), П(С)БО 28 п. 15, 18. The asset is accepted on 15.01.2020, so
the first month of the depreciation is February 2020.
"""

from decimal import Decimal

import frappe
from frappe.utils import add_months, get_last_day

from beeone_app.assets.doctype.depreciation.depreciation import asset_balance, asset_row, calculate_amount
from beeone_app.tests.base import BeeOneTestCase

D = Decimal


class TestProductionManual(BeeOneTestCase):
    """The production method by hand (no database records)."""

    def test_rate_over_the_rest_of_the_volume_after_a_change_of_the_value(self):
        # 12 000 / 12 000 units, 3 000 units taken (3 000), modernization +6 000: 15 000 over the 9 000 units left
        self.assertEqual(
            calculate_amount("production", 18000, 3000, 0, 0, 0, None, 3000, 12000, production_before=3000, rebased=True),
            D("5000.00"),
        )
        # the last 3 000 units take the whole rest
        self.assertEqual(
            calculate_amount("production", 18000, 13000, 0, 0, 0, None, 3000, 12000, production_before=9000, rebased=True),
            D("5000.00"),
        )

    def test_impairment_ends_the_depreciation_with_the_planned_volume(self):
        # 3 000 taken, impairment 2 000 (accumulated 5 000): 7 000 over 9 000 units; the old rate 1 per unit stops early
        self.assertEqual(
            calculate_amount("production", 12000, 5000, 0, 0, 0, None, 3000, 12000, production_before=3000, rebased=True),
            D("2333.33"),
        )
        self.assertEqual(
            calculate_amount("production", 12000, 9666.67, 0, 0, 0, None, 3000, 12000, production_before=9000, rebased=True),
            D("2333.33"),
        )

    def test_the_last_period_takes_the_rest_without_a_change_of_the_value(self):
        # a cent left by the rounding of the earlier periods goes to the period that takes the last of the volume
        self.assertEqual(
            calculate_amount("production", 10000, 6999.99, 0, 0, 0, None, 3000, 10000, production_before=7000), D("3000.01")
        )
        self.assertEqual(
            calculate_amount("production", 10000, 6999.99, 0, 0, 0, None, 2000, 10000, production_before=5000), D("2000.00")
        )


ACCEPTED = "2020-01-15"  # the months of the scenario must not be later than the current one


class TestAfterModernization(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.ledger.resolver import clear_account_cache
        from beeone_app.tests.factories.closing import ensure_closing_data
        from beeone_app.tests.factories.company import make_accounting_policy, make_business_unit, make_currency, make_organization
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
        from beeone_app.tests.factories.ledger import make_ledger_policy

        clear_account_cache()
        ensure_closing_data()
        if not frappe.db.get_single_value("BeeOne Settings", "accounting_currency"):
            frappe.db.set_single_value("BeeOne Settings", "accounting_currency", make_currency("UAH").name)
        frappe.db.set_single_value("BeeOne Settings", "accounting_start_date", "2020-01-01")
        frappe.db.set_single_value("BeeOne Settings", "use_fixed_assets", 1)
        clear_settings_cache()
        self.org = make_organization().name
        make_accounting_policy(organization=self.org)
        make_ledger_policy(organization=self.org, period="2020-01-01")
        self.department = make_business_unit(unit_type="department").name
        self.line = make_business_line().name
        self.item = make_income_expense_item().name

    def _accept(self, cost, life=60, method="straight_line", extra=0):
        from beeone_app.tests.factories.assets import make_fixed_asset

        asset = make_fixed_asset(asset_group="machinery", depreciation_method=method, useful_life_months=life,
            liquidation_value=0).name
        self._invest(asset, cost)
        row = {"asset": asset, "cost": cost, "commissioning_date": ACCEPTED, "depreciation_method": method,
            "useful_life_months": life, "liquidation_value": 0, "income_expense_item": self.item,
            "business_line": self.line}
        frappe.get_doc({"doctype": "Asset Acquisition", "organization": self.org, "operation_kind": "from_investments",
            "posting_date": ACCEPTED, "posting_time": "10:00:00", "department": self.department, "assets": [row]}
        ).insert(ignore_permissions=True).submit()
        if extra:  # the capital investments of the modernization come after the acceptance
            self._invest(asset, extra, "2020-01-20")
        return asset

    def _invest(self, asset, amount, day="2020-01-10"):
        from beeone_app.assets.doctype.asset_modernization.asset_modernization import investment_account
        from beeone_app.tests.factories.ledger import make_ledger_operation

        make_ledger_operation(
            organization=self.org, posting_date=day,
            entries=[{"account_dr": investment_account(asset) + "1", "subconto_dr_kind_1": "fixed_asset", "subconto_dr_doctype_1": "Fixed Asset",
                "subconto_dr_1": asset, "account_cr": "401", "amount": amount}],
        ).submit()

    def _params(self, asset, valid_from, **values):
        base = {"doctype": "Asset Depreciation Params", "organization": self.org, "asset": asset, "valid_from": valid_from,
            "depreciation_method": "straight_line", "useful_life_months": 12, "liquidation_value": 0,
            "income_expense_item": self.item, "business_line": self.line, "department": self.department}
        return frappe.get_doc({**base, **values}).insert(ignore_permissions=True)

    def _post_month(self, asset, month, volume=0):
        values = asset_row(self.org, asset, month, volume)
        self.assertIsNotNone(values, month)
        frappe.get_doc({"doctype": "Depreciation", "organization": self.org, "period_month": month,
            "posting_date": get_last_day(month), "assets": [values]}).insert(ignore_permissions=True).submit()
        return D(str(values["amount"]))

    def _modernize(self, asset, amount, day, **values):
        doc = frappe.get_doc({"doctype": "Asset Modernization", "organization": self.org, "asset": asset, "amount": amount,
            "posting_date": day, "posting_time": "12:00:00", **values}).insert(ignore_permissions=True)
        doc.submit()
        return doc

    def test_straight_line_spreads_the_new_base_over_the_rest_of_the_term(self):
        """60 000 / 60 months = 1 000; after 30 months (30 000) +12 000: (72 000 − 30 000) / 30 = 1 400 (not 1 200 with
        7 200 in the last month)."""
        asset = self._accept(60000, extra=12000)
        month = "2020-02-01"
        for _n in range(30):
            self.assertEqual(self._post_month(asset, month), D("1000.00"), month)
            month = str(add_months(month, 1))
        self.assertEqual(month, "2022-08-01")
        modernization = self._modernize(asset, 12000, "2022-07-31")
        self.assertEqual(asset_balance(self.org, asset, "2022-08-01"), (D(72000), D(30000)))
        amounts = []
        for _n in range(30):
            amounts.append(self._post_month(asset, month))
            month = str(add_months(month, 1))
        self.assertEqual(amounts, [D("1400.00")] * 30)
        self.assertEqual(asset_balance(self.org, asset, month), (D(72000), D(72000)))
        self.assertIsNone(asset_row(self.org, asset, month))
        self.assertTrue(modernization.name)

    def test_the_cancelled_modernization_leaves_the_old_calculation(self):
        asset = self._accept(60000, extra=12000)
        self._post_month(asset, "2020-02-01")
        modernization = self._modernize(asset, 12000, "2020-02-28")
        # 71 000 over the 59 months left: 1 203.39… (the new calculation of the rest, НП(С)БО 7 п. 27)
        self.assertEqual(D(str(asset_row(self.org, asset, "2020-03-01")["amount"])), D("1203.39"))
        modernization.cancel()
        self.assertEqual(D(str(asset_row(self.org, asset, "2020-03-01")["amount"])), D("1000.00"))

    def test_a_new_term_of_the_modernization_still_restarts_the_term(self):
        asset = self._accept(60000, extra=12000)
        self._post_month(asset, "2020-02-01")
        self._modernize(asset, 12000, "2020-02-28", new_useful_life_months=12)
        # 71 000 over the new 12 months
        self.assertEqual(D(str(asset_row(self.org, asset, "2020-03-01")["amount"])), D("5916.67"))

    def test_production_depreciates_the_whole_base_after_a_modernization(self):
        """12 000 / 12 000 units; 3 000 units in February (3 000), +6 000 on 28.02: 15 000 over 9 000 units — 5 000 per
        3 000 units, the last period takes the rest; the accumulated depreciation reaches 18 000 (the old rate 1.5 per
        unit stopped at 16 500 of the volume)."""
        asset = self._accept(12000, extra=6000)
        frappe.db.delete("Asset Depreciation Params", {"organization": self.org, "asset": asset})
        self._params(asset, "2020-01-01", depreciation_method="production", useful_life_months=None, production_volume_total=12000)
        self.assertEqual(self._post_month(asset, "2020-02-01", 3000), D("3000.00"))
        self._modernize(asset, 6000, "2020-02-28")
        amounts = [self._post_month(asset, month, 3000) for month in ("2020-03-01", "2020-04-01", "2020-05-01")]
        self.assertEqual(amounts, [D("5000.00")] * 3)
        self.assertEqual(asset_balance(self.org, asset, "2020-06-01"), (D(18000), D(18000)))
