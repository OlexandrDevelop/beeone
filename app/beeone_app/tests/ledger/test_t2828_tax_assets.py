# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2828: the tax accounting of the property — the groups and the minimum terms of ПКУ ст. 138.3.3, 138.3.4, the register
«Asset Group Norm» with the threshold of 20 000 грн (ст. 14.1.138) and the warnings, the tax residual value of a disposed
asset (ст. 138.2), the revaluation / write-down outside the tax cost (ст. 138.1), the accounts 102, 107, 108, 111, 113–117.

Source of truth: docs/майно/необоротні-активи.md (А1, А4), docs/бухоблік/звіт-податкові-різниці.md (Види різниць).
The asset of the scenario: cost 120 000, straight line over 12 months (book 10 000 a month), the tax term is not below 60
months (2 000 a month), accepted on 15.01.2026, accrued in February, March and April, disposed on 20.05.2026.
"""

from decimal import Decimal

import frappe

from beeone_app.assets import enums, norms
from beeone_app.tests.base import BeeOneTestCase

ACCEPTED = "2026-01-15"
DISPOSED = "2026-05-20"
YEAR = ("2026-01-01", "2026-12-31")

# the minimum terms of ПКУ ст. 138.3.3 by the group, months (None — not set)
MIN_TERMS = {
    "pku_1": None, "pku_2": 180, "pku_3_buildings": 240, "pku_3_structures": 180, "pku_3_transmission": 120,
    "pku_4_machinery": 60, "pku_4_computers": 24, "pku_5": 60, "pku_6": 48, "pku_7": 72, "pku_8": 120, "pku_9": 144,
    "pku_10": None, "pku_11": None, "pku_12": 60, "pku_13": None, "pku_14": 72, "pku_15": 60, "pku_16": 84,
}


class TestGroupsAndNorms(BeeOneTestCase):
    def test_all_16_groups_of_the_pku_with_the_minimum_terms(self):
        self.assertEqual(dict(enums.TAX_FIXED_GROUP_MIN_MONTHS), MIN_TERMS)
        numbers = {ident.split("_")[1] for ident in MIN_TERMS}
        self.assertEqual(numbers, {str(n) for n in range(1, 17)})
        for group, months in MIN_TERMS.items():
            self.assertEqual(norms.initial_norm(group)["min_life_months"], months or 0, group)

    def test_industrial_property_is_five_years_and_the_other_intangible_groups(self):
        from beeone_app.ledger import tax_differences as td

        self.assertEqual(enums.INTANGIBLE_TAX_GROUP_MIN_MONTHS["industrial_property"], 60)
        self.assertEqual(td.INTANGIBLE_MIN_LIFE["industrial_property"], 60)
        self.assertEqual(
            td.INTANGIBLE_MIN_LIFE,
            {"natural_resources": 0, "property_use": 0, "trademarks": 0, "industrial_property": 60, "copyright": 24, "other_intangible": 24},
        )

    def test_every_accounting_group_has_accounts_and_a_tax_group(self):
        from beeone_app.ledger.postings.opening_balances import ASSET_ACCOUNTS
        from beeone_app.ledger.postings.purchases import INVESTMENT_ACCOUNTS

        for group in enums.ids("asset_group"):
            self.assertIn(group, ASSET_ACCOUNTS, group)
            self.assertIn(group, INVESTMENT_ACCOUNTS, group)
            if group != "intangible":
                self.assertTrue(enums.ASSET_GROUP_TAX_GROUPS[group], group)
        for code in ("107", "108", "111", "113", "114", "115", "116", "117"):
            self.assertIn(code, {v[0] for v in ASSET_ACCOUNTS.values()})
            self.assertTrue(frappe.db.exists("Ledger Account", code), code)
        self.assertEqual(frappe.db.get_value("Ledger Account", "113", "account_name"), "Тимчасові (нетитульні) споруди")
        self.assertEqual(frappe.db.get_value("Ledger Account", "117", "account_name"), "Інші необоротні матеріальні активи")

    def test_the_tax_group_is_on_the_card_and_follows_the_accounting_group(self):
        from beeone_app.tests.factories.assets import make_fixed_asset

        asset = make_fixed_asset(asset_group="buildings")
        self.assertEqual(asset.tax_group, "pku_3_buildings")
        asset.tax_group = "pku_3_structures"
        asset.save()
        self.assertEqual(frappe.db.get_value("Fixed Asset", asset.name, "tax_group"), "pku_3_structures")
        asset.tax_group = "pku_5"
        with self.assertRaisesRegex(frappe.ValidationError, "не відповідає групі"):
            asset.save()
        self.assertEqual(make_fixed_asset(asset_group="library", depreciation_method="once_100").tax_group, "pku_10")
        self.assertIsNone(make_fixed_asset(asset_group="intangible").tax_group)

    def test_the_register_wins_over_the_initial_values_and_a_date_is_unique(self):
        group = "pku_6"
        self.assertEqual(norms.min_life(group, "2026-06-01"), 48)
        frappe.db.delete("Asset Group Norm", {"tax_group": group})
        record = frappe.get_doc({"doctype": "Asset Group Norm", "tax_group": group, "valid_from": "2026-01-01",
            "min_life_months": 36, "cost_threshold": 25000}).insert()
        self.assertEqual(norms.min_life(group, "2026-06-01"), 36)
        self.assertEqual(norms.min_life(group, "2025-12-31"), 48, "before the record the initial values apply")
        self.assertEqual(norms.cost_threshold("2026-06-01", group), 25000)
        with self.assertRaisesRegex(frappe.ValidationError, "вже є"):
            frappe.get_doc({"doctype": "Asset Group Norm", "tax_group": group, "valid_from": "2026-01-01"}).insert()
        record.delete()

    def test_computers_have_two_years_only_above_the_threshold(self):
        self.assertEqual(norms.min_life("pku_4_computers", "2026-06-01", 25000), 24)
        self.assertEqual(norms.min_life("pku_4_computers", "2026-06-01", 20000), 60)

    def test_the_seeded_register_has_a_record_per_group_and_is_idempotent(self):
        before = frappe.db.count("Asset Group Norm")
        norms.ensure_defaults()
        self.assertEqual(frappe.db.count("Asset Group Norm"), before)
        self.assertEqual(
            {r.tax_group for r in frappe.get_all("Asset Group Norm", fields=["tax_group"])} >= set(MIN_TERMS), True
        )
        self.assertEqual(frappe.db.get_value("Asset Group Norm", {"tax_group": "pku_4_machinery"}, "cost_threshold"), 20000)

    def test_warnings_on_a_cost_that_does_not_fit_the_group(self):
        from beeone_app.tests.factories.assets import make_fixed_asset

        machine = make_fixed_asset(asset_group="machinery").name
        tool = make_fixed_asset(asset_group="low_value", depreciation_method="once_100").name
        self.assertEqual(len(norms.cost_warnings(machine, 15000, "2026-06-01")), 1)
        self.assertEqual(norms.cost_warnings(machine, 20000, "2026-06-01")[0][:12], "Основний зас")
        self.assertEqual(norms.cost_warnings(machine, 20000.01, "2026-06-01"), [])
        self.assertEqual(norms.cost_warnings(tool, 20000, "2026-06-01"), [])
        self.assertIn("перевищує поріг", norms.cost_warnings(tool, 25000, "2026-06-01")[0])


class TestTaxAmortizationScenario(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.ledger import tax_differences as td
        from beeone_app.ledger.resolver import clear_account_cache
        from beeone_app.tests.factories.closing import ensure_closing_data
        from beeone_app.tests.factories.company import make_accounting_policy, make_business_unit, make_currency, make_organization
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
        from beeone_app.tests.factories.ledger import make_ledger_policy

        td._CACHE.clear()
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
        self.line = make_business_line().name
        self.depreciation_item = make_income_expense_item().name
        self.expense = make_income_expense_item().name

    def _accept(self, cost=120000, **values):
        from beeone_app.assets.doctype.asset_modernization.asset_modernization import investment_account
        from beeone_app.tests.factories.assets import make_fixed_asset
        from beeone_app.tests.factories.ledger import make_ledger_operation

        asset = make_fixed_asset(asset_group="machinery", depreciation_method="straight_line", useful_life_months=12).name
        make_ledger_operation(
            organization=self.org, posting_date="2026-01-10",
            entries=[{"account_dr": investment_account(asset) + "1", "subconto_dr_kind_1": "fixed_asset",
                "subconto_dr_doctype_1": "Fixed Asset", "subconto_dr_1": asset, "account_cr": "401", "amount": cost}],
        ).submit()
        row = {"asset": asset, "cost": cost, "commissioning_date": ACCEPTED, "depreciation_method": "straight_line",
            "useful_life_months": 12, "liquidation_value": 0, "income_expense_item": self.depreciation_item,
            "business_line": self.line, **values}
        frappe.get_doc({"doctype": "Asset Acquisition", "organization": self.org, "operation_kind": "from_investments",
            "posting_date": ACCEPTED, "posting_time": "10:00:00", "department": self.department, "assets": [row]}
        ).insert(ignore_permissions=True).submit()
        return asset

    def _accrue(self, *months):
        from beeone_app.finance.month_closing import step_depreciation

        for month in months:
            outcome = step_depreciation.run_depreciation(frappe._dict(organization=self.org, period_month=month))
            self.assertEqual(outcome.state, "done", (month, outcome.messages))

    def _amounts(self, asset, date_from=YEAR[0], date_to=YEAR[1]):
        from beeone_app.ledger import tax_differences as td

        td._CACHE.clear()
        values = td._amortization_by_asset(self.org, date_from, date_to).get(asset, {})
        return Decimal(str(values.get("book_amount", 0))), Decimal(str(values.get("tax_amount", 0)))

    def test_the_tax_term_is_not_below_the_minimum_of_the_group(self):
        asset = self._accept()
        self._accrue("2026-02-01", "2026-03-01", "2026-04-01")
        # book 3 × 10 000, tax 3 × 120 000 / 60
        self.assertEqual(self._amounts(asset), (30000, 6000))

    def test_the_group_of_the_card_sets_the_minimum_term(self):
        asset = self._accept()
        frappe.db.set_value("Fixed Asset", asset, "tax_group", "pku_4_computers")
        self._accrue("2026-02-01", "2026-03-01")
        # the computers above the threshold: 24 months → 120 000 / 24
        self.assertEqual(self._amounts(asset), (20000, 10000))

    def test_the_tax_residual_value_of_a_disposed_asset_is_the_tax_deduction(self):
        asset = self._accept()
        self._accrue("2026-02-01", "2026-03-01", "2026-04-01")
        before = self._amounts(asset, "2026-01-01", "2026-04-30")
        self.assertEqual(before, (30000, 6000))
        doc = frappe.get_doc({"doctype": "Asset Disposal", "organization": self.org, "operation_kind": "write_off",
            "posting_date": DISPOSED, "posting_time": "12:00:00", "reason": "Вибуття", "income_expense_item": self.expense,
            "business_line": self.line, "assets": [{"asset": asset}]}).insert(ignore_permissions=True)
        doc.submit()
        row = doc.assets[0]
        self.assertEqual([Decimal(str(row.get(f))) for f in ("depreciation_before", "final_depreciation", "residual_value")], [30000, 10000, 80000])
        # book: 30 000 accrued + the final depreciation 10 000 + the residual 80 000; tax: 6 000 accrued + the final
        # 10 000 × (2 000 / 10 000) + the tax residual 120 000 − 6 000 − 2 000 — the whole cost is deducted either way
        self.assertEqual(self._amounts(asset), (120000, 120000))
        # the period before the disposal is not touched
        self.assertEqual(self._amounts(asset, "2026-01-01", "2026-04-30"), (30000, 6000))

    def test_the_revaluation_stays_out_of_the_tax_cost(self):
        asset = self._accept()
        self._accrue("2026-02-01")
        frappe.get_doc({"doctype": "Asset Revaluation", "organization": self.org, "asset": asset,
            "posting_date": "2026-02-28", "posting_time": "23:00:00", "reflect_in_ledger": 1,
            "old_cost": 120000, "old_depreciation": 10000, "fair_value": 220000, "index": 2,
            "new_cost": 240000, "new_depreciation": 20000}).insert(ignore_permissions=True).submit()
        self._accrue("2026-03-01")
        book, tax = self._amounts(asset)
        # March is accrued on the revalued cost (the tax cost is 120 000: 2 000 a month, as before the revaluation)
        self.assertGreater(book, 20000)
        self.assertEqual(tax, 4000)

    def test_the_result_of_a_revaluation_is_a_difference(self):
        from beeone_app.ledger import tax_differences as td

        asset = self._accept()
        self._accrue("2026-02-01")
        frappe.get_doc({"doctype": "Asset Revaluation", "organization": self.org, "asset": asset,
            "posting_date": "2026-02-28", "posting_time": "23:00:00", "reflect_in_ledger": 1,
            "old_cost": 120000, "old_depreciation": 10000, "fair_value": 55000, "index": 0.5,
            "new_cost": 60000, "new_depreciation": 5000}).insert(ignore_permissions=True).submit()
        td._CACHE.clear()
        expense, income = td._revaluation_results(self.org, *YEAR).get(asset, (0, 0))
        self.assertEqual((expense, income), (55000, 0))
        book, tax = self._amounts(asset)
        self.assertEqual(book, 10000 + 55000)
        self.assertEqual(tax, 2000)


class TestPatch(BeeOneTestCase):
    def test_the_patch_is_idempotent_and_keeps_the_values(self):
        from beeone_app.patches import t2828_tax_assets
        from beeone_app.tests.factories.assets import make_fixed_asset

        keep = make_fixed_asset(asset_group="buildings")
        frappe.db.set_value("Fixed Asset", keep.name, "tax_group", "pku_3_transmission")
        empty = make_fixed_asset(asset_group="vehicles")
        frappe.db.set_value("Fixed Asset", empty.name, "tax_group", None)
        norms_before = frappe.db.count("Asset Group Norm")
        accounts_before = frappe.db.count("Ledger Account")
        t2828_tax_assets.execute()
        t2828_tax_assets.execute()
        self.assertEqual(frappe.db.get_value("Fixed Asset", keep.name, "tax_group"), "pku_3_transmission")
        self.assertEqual(frappe.db.get_value("Fixed Asset", empty.name, "tax_group"), "pku_5")
        self.assertEqual(frappe.db.count("Asset Group Norm"), norms_before)
        self.assertEqual(frappe.db.count("Ledger Account"), accounts_before)
