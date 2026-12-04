"""T-2566: «one under another» in the accounting reports puts only the measures (amount, quantity, currency) one under
another; Dr and Cr are always separate columns."""

from beeone_app.ledger.report import structure
from beeone_app.tests.base import HiveFirmTestCase


class TestSideLayout(HiveFirmTestCase):
    def test_dr_and_cr_are_separate_columns_with_the_measures_under_each_other(self):
        declared = structure.declare(
            [("account", "Account")],
            resources=[
                *structure.side_resources((("opening", "Opening Balance"), ("turnover", "Turnover"))),
                *structure.side_resources((("opening_qty", "Quantity Opening"), ("turnover_qty", "Quantity Turnover"))),
                ("cost", "Cost", (("cost_in", "In"), ("cost_out", "Out"))),
            ],
        )
        layout = structure.side_layout(declared)["resources"]
        self.assertEqual([r["key"] for r in layout], ["opening__dr", "opening__cr", "turnover__dr", "turnover__cr", "cost"])
        self.assertEqual([p["key"] for p in layout[0]["parts"]], ["opening_dr", "opening_qty_dr"])
        self.assertEqual([p["key"] for p in layout[1]["parts"]], ["opening_cr", "opening_qty_cr"])

    def test_stacked_columns_never_join_dr_and_cr(self):
        declared = structure.declare([("account", "Account")], resources=structure.side_resources((("closing", "Closing"),)))
        columns = [{"fieldname": "account"}, {"fieldname": "closing_dr", "label": "Dr"}, {"fieldname": "closing_cr", "label": "Cr"}]
        out, _data = structure.apply_layout(columns, [], declared, {"resource_layout": "stacked", "groupings": [], "hidden_resources": []})
        self.assertEqual([c["fieldname"] for c in out], ["account", "closing_dr", "closing_cr"])

    def test_the_finance_trial_balance_names(self):
        declared = structure.declare([("account", "Account")], resources=[
            ("opening", "Opening", (("opening_debit", "Dr"), ("opening_credit", "Cr"))),
            ("quantity_opening", "Q", (("quantity_opening_debit", "Dr"), ("quantity_opening_credit", "Cr"))),
            ("currency_amount_opening", "C", (("currency_amount_opening_debit", "Dr"), ("currency_amount_opening_credit", "Cr"))),
        ])
        layout = structure.side_layout(declared)["resources"]
        self.assertEqual([p["key"] for p in layout[0]["parts"]], ["opening_debit", "quantity_opening_debit", "currency_amount_opening_debit"])
