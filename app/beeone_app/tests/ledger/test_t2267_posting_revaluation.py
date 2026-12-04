# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2267 AC3: МД-1 (модернізація), МП-1…4 (переоцінка), СМ-4 (дооцінка вибулого активу) — posting → Дт / Кт, amounts,
subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («майно»), docs/майно/модернізація-майна.md, docs/майно/переоцінка-майна.md
(А1, А2), docs/майно/списання-майна.md. The earlier entries of the asset (a write-down to 975, the surplus of 411) are written as
Ledger Entry rows of another registrar.
"""

import frappe

from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class, put_entry

PostingCase = posting_case_class()


class AssetCase(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.assets import make_fixed_asset

        self.machine = make_fixed_asset(asset_group="machinery").name
        self.licence = make_fixed_asset(asset_group="intangible").name
        self.tool = make_fixed_asset(asset_group="low_value").name


class TestAssetModernizationPostings(AssetCase):
    def _doc(self, asset, amount=3000):
        return make_doc("Asset Modernization", self.payer, asset=asset, amount=amount)

    def test_md_1_capital_investments_to_the_account_of_the_group(self):
        result = entries(self._doc(self.machine))
        self.assertEqual(codes(result), ["МД-1"])
        self.assertEntry(result[0], "104", "152", 3000, dr__fixed_asset=self.machine, cr__fixed_asset=self.machine)

    def test_md_1_by_the_group_of_the_asset(self):
        self.assertEntry(entries(self._doc(self.licence))[0], "127", "154", 3000, dr__fixed_asset=self.licence, cr__fixed_asset=self.licence)
        self.assertEntry(entries(self._doc(self.tool))[0], "112", "153", 3000, dr__fixed_asset=self.tool, cr__fixed_asset=self.tool)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc(self.machine))


class TestAssetRevaluationPostings(AssetCase):
    def _doc(self, asset, old_cost, old_depreciation, fair_value):
        from beeone_app.assets.revaluation import recalculate

        values = recalculate(old_cost, old_depreciation, fair_value)
        return make_doc(
            "Asset Revaluation", self.payer, asset=asset, old_cost=old_cost, old_depreciation=old_depreciation, fair_value=fair_value,
            index=values["index"], new_cost=values["new_cost"], new_depreciation=values["new_depreciation"],
        )

    def test_mp_1_cost_and_mp_2_wear_written_up_to_411(self):
        # residual 600 → fair value 1200: index 2, cost 1000 → 2000, wear 400 → 800
        result = by_code(entries(self._doc(self.machine, 1000, 400, 1200)))
        self.assertEqual(sorted(result), ["МП-1", "МП-2"])
        self.assertEntry(result["МП-1"], "104", "411", 1000, dr__fixed_asset=self.machine, cr__fixed_asset=self.machine)
        self.assertEntry(result["МП-2"], "411", "131", 400, dr__fixed_asset=self.machine, cr__fixed_asset=self.machine)

    def test_mp_1_intangible_asset_to_412(self):
        result = by_code(entries(self._doc(self.licence, 1000, 400, 1200)))
        self.assertEntry(result["МП-1"], "127", "412", 1000, dr__fixed_asset=self.licence)
        self.assertEntry(result["МП-2"], "412", "133", 400, cr__fixed_asset=self.licence)

    def test_mp_3_write_down_of_cost_and_wear_and_mp_4_loss_to_975(self):
        # residual 600 → fair value 300: cost 1000 → 500, wear 400 → 200; no surplus of 411 — the loss of 300 goes to 975
        result = entries(self._doc(self.machine, 1000, 400, 300))
        self.assertEqual(codes(result), ["МП-3", "МП-3", "МП-4"])
        self.assertEntry(result[0], "411", "104", 500, dr__fixed_asset=self.machine, cr__fixed_asset=self.machine)
        self.assertEntry(result[1], "131", "411", 200, dr__fixed_asset=self.machine, cr__fixed_asset=self.machine)
        self.assertEntry(result[2], "975", "411", 300, dr__fixed_asset=self.machine, cr__fixed_asset=self.machine)

    def test_mp_4_write_down_first_reduces_the_surplus(self):
        put_entry(self.payer, "2026-06-30", dr="104", cr="411", amount=100, dr_subconto=[("fixed_asset", self.machine)], cr_subconto=[("fixed_asset", self.machine)])
        result = by_code(entries(self._doc(self.machine, 1000, 400, 300)))
        self.assertEntry(result["МП-4"], "975", "411", 200, dr__fixed_asset=self.machine)

    def test_mp_4_write_up_restoring_an_earlier_write_down_to_746(self):
        put_entry(self.payer, "2026-06-30", dr="975", cr="411", amount=300, dr_subconto=[("fixed_asset", self.machine)], cr_subconto=[("fixed_asset", self.machine)])
        result = by_code(entries(self._doc(self.machine, 1000, 400, 1200)))
        item = frappe.db.get_value("Income Expense Item", {"predefined_id": "asset_revaluation_income"})
        self.assertIsNotNone(item, "the item «Дооцінка необоротних активів»")
        self.assertEntry(result["МП-4"], "411", "746", 300, dr__fixed_asset=self.machine, cr__income_expense_item=item)
        self.assertEntry(result["МП-1"], "104", "411", 1000)

    def test_no_entries_when_the_value_does_not_change(self):
        self.assertEqual(entries(self._doc(self.machine, 1000, 400, 600)), [])

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc(self.machine, 1000, 400, 1200))


class TestAssetDisposalSurplusPostings(AssetCase):
    def _doc(self, kind="write_off"):
        return make_doc(
            "Asset Disposal", self.payer, operation_kind=kind, currency=self.currency,
            assets=[{"asset": self.machine, "cost": 1000, "depreciation_before": 300, "final_depreciation": 100, "residual_value": 600}],
        )

    def test_sm_4_surplus_of_the_disposed_asset_to_441(self):
        put_entry(self.payer, "2026-06-30", dr="104", cr="411", amount=250, dr_subconto=[("fixed_asset", self.machine)], cr_subconto=[("fixed_asset", self.machine)])
        for kind in ("write_off", "sale"):
            entry = by_code(entries(self._doc(kind)))["СМ-4"]
            self.assertEntry(entry, "411", "441", 250, dr__fixed_asset=self.machine)

    def test_sm_4_none_without_a_surplus(self):
        self.assertNotIn("СМ-4", codes(entries(self._doc())))

    def test_reflect_off_no_entries(self):
        put_entry(self.payer, "2026-06-30", dr="104", cr="411", amount=250, dr_subconto=[("fixed_asset", self.machine)], cr_subconto=[("fixed_asset", self.machine)])
        self.assertSilent(self._doc())
