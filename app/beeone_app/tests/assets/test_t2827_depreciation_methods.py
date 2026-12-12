# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2827: depreciation methods checked against the manual calculation, the straight line after a change of the term,
the production method and the closing of the month, the reducing balance without a liquidation value, «50 % + 50 %» in
the month of the commissioning, the transfer of the cost to a new department, the suspension, the checks of the
acceptance.

Source of truth: docs/майно/нарахування-амортизації.md (А1, А2), параметри-амортизації.md, переміщення-майна.md,
прийняття-до-обліку.md; НП(С)БО 7 п. 23, 27, 31. The test asset costs 12 000 and is accepted on 15.01.2026, so the first
month of the depreciation is February (for «50 % + 50 %» — January).
"""

from decimal import Decimal

import frappe

from beeone_app.assets.doctype.depreciation.depreciation import calculate_amount
from beeone_app.tests.base import BeeOneTestCase

ACCEPTED = "2026-01-15"
D = Decimal


class TestManualCalculation(BeeOneTestCase):
    """A2 by every method, the arithmetic of the document checked by hand (no database records)."""

    def test_straight_line(self):
        # (12 000 − 0) / 12
        self.assertEqual(calculate_amount("straight_line", 12000, 0, 0, 12, 0), D("1000.00"))
        # with a liquidation value 2 400: (12 000 − 2 400) / 12
        self.assertEqual(calculate_amount("straight_line", 12000, 0, 2400, 12, 0), D("800.00"))
        # the last month of the term takes the rest
        self.assertEqual(calculate_amount("straight_line", 12000, 11000, 0, 12, 11), D("1000.00"))

    def test_straight_line_after_a_change_of_the_term(self):
        """6 months accrued (6 000 left) + modernization 3 000 and a new term of 6 months: 9 000 / 6 = 1 500 a month, the
        residual is spread over the new term, the last month of it takes the rest (the old term: all at once)."""
        self.assertEqual(calculate_amount("straight_line", 15000, 6000, 0, 6, 0, start_residual=9000), D("1500.00"))
        self.assertEqual(calculate_amount("straight_line", 15000, 12000, 0, 6, 4, start_residual=9000), D("1500.00"))
        self.assertEqual(calculate_amount("straight_line", 15000, 13500, 0, 6, 5, start_residual=9000), D("1500.00"))

    def test_reducing_balance(self):
        # q = 1 − (1 000 / 10 000)^(12 / 24) = 0.683772…; 10 000 × q / 12 = 569.81
        self.assertEqual(calculate_amount("reducing_balance", 10000, 0, 1000, 24, 0), D("569.81"))
        # the next month of the same year is by the residual of the beginning of the year
        self.assertEqual(calculate_amount("reducing_balance", 10000, 569.81, 1000, 24, 1, year_start_accumulated=0), D("569.81"))

    def test_reducing_balance_without_liquidation_value_is_not_all_in_a_year(self):
        # q = 1 − 0^… = 1 would take everything in 12 months: the method is refused for L = 0
        self.assertEqual(calculate_amount("reducing_balance", 10000, 0, 0, 24, 0), D("0.00"))

    def test_accelerated_reducing_and_cumulative(self):
        # q = 2 × 12 / 36 = 2/3 of the residual of the year: 12 000 × 2/3 / 12
        self.assertEqual(calculate_amount("accelerated_reducing", 12000, 0, 0, 36, 0), D("666.67"))
        # 3 years, the sum 1+2+3 = 6: the first year 12 000 × 3 / 6 / 12
        self.assertEqual(calculate_amount("cumulative", 12000, 0, 0, 36, 0), D("500.00"))
        self.assertEqual(calculate_amount("cumulative", 12000, 6000, 0, 36, 12), D("333.33"))

    def test_production_has_a_constant_rate_per_unit(self):
        # (10 000 − 1 000) / 9 000 units = 1 per unit; the total is the whole volume, not what is left of it
        self.assertEqual(calculate_amount("production", 10000, 0, 1000, 0, 0, None, 100, 9000), D("100.00"))
        self.assertEqual(calculate_amount("production", 10000, 3000, 1000, 0, 0, None, 300, 9000), D("300.00"))

    def test_once_100_and_once_50_50(self):
        self.assertEqual(calculate_amount("once_100", 10000, 0, 1000, 0, 0), D("9000.00"))
        # the first half in the first month, the second one is written by the disposal
        self.assertEqual(calculate_amount("once_50_50", 10000, 0, 1000, 0, 0), D("4500.00"))
        self.assertEqual(calculate_amount("once_50_50", 10000, 4500, 1000, 0, 1), D("0.00"))
        self.assertEqual(calculate_amount("none", 10000, 0, 0, 12, 0), D("0.00"))


class TestDepreciationScenarios(BeeOneTestCase):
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
        frappe.db.set_single_value("BeeOne Settings", "accounting_start_date", "2026-01-01")
        frappe.db.set_single_value("BeeOne Settings", "use_fixed_assets", 1)
        clear_settings_cache()
        self.org = make_organization().name
        make_accounting_policy(organization=self.org)
        make_ledger_policy(organization=self.org, period="2026-01-01")
        self.department = make_business_unit(unit_type="department").name
        self.other_department = make_business_unit(unit_type="department").name
        self.line = make_business_line().name
        self.item = make_income_expense_item().name

    # ------------------------------------------------------------ helpers

    def _invest(self, asset, amount):
        """The debit balance of 152 by the asset: what the acceptance «З капітальних інвестицій» must agree with."""
        from beeone_app.assets.doctype.asset_modernization.asset_modernization import investment_account
        from beeone_app.tests.factories.ledger import make_ledger_operation

        make_ledger_operation(
            organization=self.org, posting_date="2026-01-10",
            entries=[{"account_dr": investment_account(asset) + "1", "subconto_dr_kind_1": "fixed_asset", "subconto_dr_doctype_1": "Fixed Asset",
                "subconto_dr_1": asset, "account_cr": "401", "amount": amount}],
        ).submit()

    def _accept(self, method="straight_line", life=12, cost=12000, group="machinery", **values):
        from beeone_app.tests.factories.assets import make_fixed_asset

        asset = make_fixed_asset(asset_group=group, depreciation_method=method, useful_life_months=life,
            liquidation_value=values.get("liquidation_value", 0)).name
        self._invest(asset, cost)
        row = {"asset": asset, "cost": cost, "commissioning_date": ACCEPTED, "depreciation_method": method,
            "useful_life_months": life, "liquidation_value": 0, "income_expense_item": self.item,
            "business_line": self.line, **values}
        frappe.get_doc({"doctype": "Asset Acquisition", "organization": self.org, "operation_kind": "from_investments",
            "posting_date": ACCEPTED, "posting_time": "10:00:00", "department": self.department, "assets": [row]}
        ).insert(ignore_permissions=True).submit()
        return asset

    def _accrue(self, *months):
        from beeone_app.finance.month_closing import step_depreciation

        results = []
        for month in months:
            outcome = step_depreciation.run_depreciation(frappe._dict(organization=self.org, period_month=month))
            self.assertEqual(outcome.state, "done", (month, outcome.messages))
            results.append(outcome)
        return results

    def _amount(self, asset, month):
        name = frappe.db.get_value("Depreciation", {"organization": self.org, "period_month": month, "docstatus": 1})
        if not name:  # the closing creates no document for a month without an asset to depreciate (T-2847)
            return None
        rows = [r for r in frappe.get_doc("Depreciation", name).assets if r.asset == asset]
        return D(str(rows[0].amount)) if rows else None

    def _params(self, asset, valid_from, **values):
        base = {"doctype": "Asset Depreciation Params", "organization": self.org, "asset": asset, "valid_from": valid_from,
            "depreciation_method": "straight_line", "useful_life_months": 12, "liquidation_value": 0,
            "income_expense_item": self.item, "business_line": self.line, "department": self.department}
        return frappe.get_doc({**base, **values}).insert(ignore_permissions=True)

    # ------------------------------------------------------------ AC1: the straight line after a change of the term

    def test_straight_line_spreads_the_residual_over_the_new_term(self):
        asset = self._accept()
        self._accrue("2026-02-01", "2026-03-01", "2026-04-01", "2026-05-01", "2026-06-01", "2026-07-01")
        self.assertEqual(self._amount(asset, "2026-07-01"), D("1000.00"))
        # 6 000 left; a new term of 4 months from August (the old way: elapsed 6 ≥ 3 took all 6 000 in one month)
        self._params(asset, "2026-08-01", useful_life_months=4)
        self._accrue("2026-08-01", "2026-09-01", "2026-10-01", "2026-11-01")
        self.assertEqual([self._amount(asset, m) for m in ("2026-08-01", "2026-09-01", "2026-10-01", "2026-11-01")],
            [D("1500.00")] * 4)
        from beeone_app.assets.doctype.depreciation.depreciation import asset_balance

        self.assertEqual(asset_balance(self.org, asset, "2026-12-01"), (D(12000), D(12000)))

    def test_a_record_with_the_same_term_for_another_department_does_not_restart_the_term(self):
        asset = self._accept()
        self._accrue("2026-02-01", "2026-03-01")
        self._params(asset, "2026-04-01", department=self.other_department)
        self._accrue("2026-04-01")
        self.assertEqual(self._amount(asset, "2026-04-01"), D("1000.00"))

    # ------------------------------------------------------------ AC2: the production method and the closing

    def test_production_constant_rate_and_the_closing_does_not_fail(self):
        from beeone_app.assets.doctype.depreciation.depreciation import asset_row

        # the acceptance has no field for the total volume: the production parameters are a record of the register
        asset = self._accept()
        frappe.db.delete("Asset Depreciation Params", {"organization": self.org, "asset": asset})
        self._params(asset, "2026-01-01", depreciation_method="production", useful_life_months=None,
            production_volume_total=12000)
        # the closing has no volume of the month: the row is skipped with a message, the closing of the month passes
        outcome = self._accrue("2026-02-01")[0]
        self.assertTrue(any(asset in m for m in outcome.messages[1:]), outcome.messages)
        # 12 000 / 12 000 units = 1 per unit; 100 units, then 300 units (not 12 000 × 300 / 11 900)
        for month, volume in (("2026-03-01", 100), ("2026-04-01", 300)):
            values = asset_row(self.org, asset, month, volume)
            self.assertEqual(D(str(values["amount"])), D(volume))
            frappe.get_doc({"doctype": "Depreciation", "organization": self.org, "period_month": month,
                "posting_date": frappe.utils.get_last_day(month), "assets": [values]}).insert(ignore_permissions=True).submit()

    # ------------------------------------------------------------ AC3: the reducing balance, 50 % + 50 %

    def test_reducing_balance_needs_a_liquidation_value(self):
        from beeone_app.tests.factories.assets import make_fixed_asset

        with self.assertRaisesRegex(frappe.ValidationError, "ліквідаційна вартість має бути більшою за нуль"):
            make_fixed_asset(depreciation_method="reducing_balance", useful_life_months=24, liquidation_value=0)
        make_fixed_asset(depreciation_method="reducing_balance", useful_life_months=24, liquidation_value=500)
        asset = self._accept("straight_line")
        with self.assertRaisesRegex(frappe.ValidationError, "ліквідаційна вартість має бути більшою за нуль"):
            self._params(asset, "2026-05-01", depreciation_method="reducing_balance", useful_life_months=24)
        self._params(asset, "2026-05-01", depreciation_method="reducing_balance", useful_life_months=24, liquidation_value=1200)

    def test_once_50_50_takes_the_first_half_in_the_month_of_the_commissioning(self):
        asset = self._accept("once_50_50", life=None, cost=10000, group="low_value", liquidation_value=1000)
        self._accrue("2026-01-01", "2026-02-01")
        # (10 000 − 1 000) / 2 in January, nothing later: the second half is the disposal's
        self.assertEqual(self._amount(asset, "2026-01-01"), D("4500.00"))
        self.assertIn(self._amount(asset, "2026-02-01"), (None, D("0.00")))
        accrued = frappe.db.sql("""select coalesce(sum(depreciation), 0) from "tabAsset Balance"
            where organization = %s and asset = %s""", (self.org, asset))[0][0]
        self.assertEqual(D(str(accrued)), D("4500.00"))

    # ------------------------------------------------------------ AC4: the transfer and the suspension

    def test_the_transfer_moves_the_cost_of_depreciation_from_the_next_month(self):
        from beeone_app.assets.doctype.depreciation.depreciation import asset_row

        asset = self._accept()
        self._accrue("2026-02-01")
        transfer = frappe.get_doc({"doctype": "Asset Transfer", "organization": self.org, "department_to": self.other_department,
            "posting_date": "2026-02-20", "posting_time": "10:00:00",
            "assets": [{"asset": asset, "department_from": self.department, "department_to": self.other_department}]}
        ).insert(ignore_permissions=True)
        transfer.submit()
        self.assertEqual(asset_row(self.org, asset, "2026-02-01", check=False)["department"], self.department)
        self.assertEqual(asset_row(self.org, asset, "2026-03-01")["department"], self.other_department)
        self._accrue("2026-03-01")
        expense = frappe.db.sql("""select department from "tabIncome Expense" where organization = %s and expense > 0
            order by posting_date""", (self.org,))
        self.assertEqual([r[0] for r in expense][-1], self.other_department)
        self.assertEqual(self._amount(asset, "2026-03-01"), D("1000.00"))
        frappe.get_doc("Depreciation", {"organization": self.org, "period_month": "2026-03-01"}).cancel()
        transfer.cancel()
        self.assertEqual(asset_row(self.org, asset, "2026-03-01")["department"], self.department)

    def test_the_suspension_stops_the_accrual_and_the_resumed_term_is_the_residual_over_the_rest(self):
        from beeone_app.assets.doctype.depreciation.depreciation import asset_row

        asset = self._accept()
        self._accrue("2026-02-01", "2026-03-01")
        self._params(asset, "2026-04-01", suspended=1)
        self.assertIsNone(asset_row(self.org, asset, "2026-04-01"))
        self.assertEqual(D(str(asset_row(self.org, asset, "2026-04-01", check=False)["amount"])), 0)
        self._accrue("2026-04-01", "2026-05-01")
        self.assertIn(self._amount(asset, "2026-04-01"), (None, D("0.00")))
        # resumed in June, 10 000 − 2 000 = 8 000 left, 4 months: 2 000 a month
        self._params(asset, "2026-06-01", useful_life_months=4)
        self.assertEqual(D(str(asset_row(self.org, asset, "2026-06-01")["amount"])), D("2500.00"))

    def test_the_depreciation_of_the_closing_is_dated_by_the_end_of_the_month(self):
        from beeone_app.finance.month_closing import step_depreciation

        # before the commissioning there is nothing to depreciate: no empty document, the step is done (T-2847)
        asset = self._accept()
        outcome = step_depreciation.run_depreciation(frappe._dict(organization=self.org, period_month="2025-12-01"))
        self.assertEqual(outcome.state, "done", outcome.messages)
        self.assertIn("Немає майна для нарахування амортизації за 12.2025", outcome.messages)
        self.assertFalse(frappe.db.exists("Depreciation", {"organization": self.org, "period_month": "2025-12-01"}))
        outcome = step_depreciation.run_depreciation(frappe._dict(organization=self.org, period_month="2026-02-01"))
        self.assertEqual(outcome.state, "done", outcome.messages)
        values = frappe.db.get_value("Depreciation", {"organization": self.org, "period_month": "2026-02-01"},
            ["posting_date", "posting_time"], as_dict=True)
        self.assertEqual(str(values.posting_date), "2026-02-28")
        self.assertEqual(str(values.posting_time), "23:59:00")
        self.assertIsNotNone(self._amount(asset, "2026-02-01"))

    # ------------------------------------------------------------ AC5: the checks of the acceptance

    def test_the_cost_is_checked_against_the_capital_investments(self):
        from beeone_app.tests.factories.assets import make_fixed_asset

        asset = make_fixed_asset().name
        self._invest(asset, 11000)
        doc = frappe.get_doc({"doctype": "Asset Acquisition", "organization": self.org, "operation_kind": "from_investments",
            "posting_date": ACCEPTED, "posting_time": "10:00:00", "department": self.department,
            "assets": [{"asset": asset, "cost": 12000, "commissioning_date": ACCEPTED, "depreciation_method": "straight_line",
                "useful_life_months": 12, "income_expense_item": self.item, "business_line": self.line}]}).insert(ignore_permissions=True)
        with self.assertRaisesRegex(frappe.ValidationError, "залишком капітальних інвестицій"):
            doc.submit()
        doc.reload()
        doc.assets[0].cost = 11000
        doc.save()
        doc.submit()

    def test_the_method_of_the_row_is_checked_against_the_group(self):
        from beeone_app.tests.factories.assets import make_fixed_asset

        for group, method in (("land", "straight_line"), ("buildings", "once_100"), ("machinery", "once_50_50")):
            asset = make_fixed_asset(asset_group="land" if group == "land" else "low_value", depreciation_method="none"
                if group == "land" else "once_100", useful_life_months=None).name
            frappe.db.set_value("Fixed Asset", asset, "asset_group", group)
            doc = frappe.get_doc({"doctype": "Asset Acquisition", "organization": self.org, "operation_kind": "surplus",
                "posting_date": ACCEPTED, "posting_time": "10:00:00", "department": self.department,
                "assets": [{"asset": asset, "cost": 1000, "commissioning_date": ACCEPTED, "depreciation_method": method,
                    "useful_life_months": 12, "income_expense_item": self.item, "business_line": self.line}]})
            with self.assertRaisesRegex(frappe.ValidationError, "неприпустимий для групи"):
                doc.insert(ignore_permissions=True)
