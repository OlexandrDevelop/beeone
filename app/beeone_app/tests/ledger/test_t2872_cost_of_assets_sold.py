# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2872 (audit T-2858, 2.13): «Собівартість реалізованих необоротних активів» leads to 943 (Ф2 2180), not to 972 (2270).

Source of truth: docs/бухоблік/рахунки-обліку.md, docs/бухоблік/звіт-ф2-фінансові-результати.md.
"""

from decimal import Decimal

import frappe

from beeone_app.ledger.data.default_accounts import DEFAULT_EXPENSE_MAPPINGS
from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
from beeone_app.tests.ledger.t2267_harness import entries, make_doc, posting_case_class, put_entry

PostingCase = posting_case_class()
DAY = "2026-03-15"


def d(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


class TestCostOfAssetsSold(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.assets import make_fixed_asset

        self.machine = make_fixed_asset(asset_group="machinery").name

    def mapping_filters(self, item):
        return {"account_purpose": "income_expense", "organization": ["is", "not set"], "warehouse": ["is", "not set"],
            "object_type": "Income Expense Item", "object": item}

    def sold_item(self):
        item = frappe.db.get_value("Income Expense Item", {"predefined_id": "cost_of_assets_sold"}, "name")
        self.assertTrue(item)
        return item

    def test_default_is_943(self):
        self.assertEqual(DEFAULT_EXPENSE_MAPPINGS["cost_of_assets_sold"], ("943", "other"))

    def test_patch_replaces_only_the_default_972(self):
        from beeone_app.patches import t2872_cost_of_assets_sold_943 as patch

        item = self.sold_item()
        frappe.db.delete("Ledger Account Mapping", self.mapping_filters(item))
        row = frappe.get_doc({"doctype": "Ledger Account Mapping", "account_purpose": "income_expense",
            "object_type": "Income Expense Item", "object": item, "account": "972", "expense_element": "other"})
        row.flags.ignore_links = True
        row.insert(ignore_permissions=True)
        patch.execute()
        self.assertEqual(frappe.db.get_value("Ledger Account Mapping", row.name, "account"), "943")
        # a repeated run and a user's own account stay as they are
        frappe.db.set_value("Ledger Account Mapping", row.name, "account", "949")
        patch.execute()
        self.assertEqual(frappe.db.get_value("Ledger Account Mapping", row.name, "account"), "949")

    def test_sale_of_an_asset_goes_to_f2_2180_not_2270(self):
        from beeone_app.ledger.report.income_statement_f2.formulas import evaluate as evaluate_f2

        doc = make_doc("Asset Disposal", self.payer, operation_kind="sale", currency=self.currency,
            assets=[{"asset": self.machine, "cost": 1000, "depreciation_before": 300, "final_depreciation": 100, "residual_value": 600}])
        rows = [e for e in entries(doc) if e["rule_code"] == "СМ-3"]
        self.assertEqual([(e["account_dr"], e["account_cr"]) for e in rows], [("286", "104"), ("943", "286")])
        for e in rows:
            put_entry(self.payer, DAY, dr=e["account_dr"], cr=e["account_cr"], amount=e["amount"])
        f2 = evaluate_f2(F2_SECTION1_LINES, self.payer, "2026-01-01", "2026-03-31")
        self.assertEqual(d(f2["2180"]), d(600))
        self.assertEqual(d(f2["2270"]), d(0))
