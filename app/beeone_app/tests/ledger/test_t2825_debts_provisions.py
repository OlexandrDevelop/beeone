# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2825: write-off of debts — 071 for every bad debt, the reserve 38 not over its balance, the payable on 717.

Source of truth: docs/бухоблік/проводки-документів.md (КБ-1…КБ-3), docs/бухоблік/нарахування-резервів.md.
"""

from beeone_app.tests.ledger.t2267_harness import codes, entries, make_doc, posting_case_class, put_entry

PostingCase = posting_case_class()


class TestWriteOffPostings(PostingCase):
    def _doc(self, kind="write_off_receivable", **values):
        return make_doc("Debt Adjustment", self.payer, operation_kind=kind, currency=self.currency, department=self.department, **values)

    def _row(self, amount, side="customer"):
        customers = side == "customer"
        return {
            "settlement_type": "debt",
            "direction": "expense",
            "amount": -amount,
            "amount_currency": -amount,
            "counterparty": self.customer if customers else self.supplier,
            "contract": self.customer_contract if customers else self.supplier_contract,
        }

    def _reserve(self, amount):
        sub = [("counterparty", self.customer)]
        put_entry(self.payer, "2026-10-31", dr="944", cr="38", amount=amount, dr_subconto=sub, cr_subconto=sub)

    def _plain(self, result):
        return [(e["account_dr"], e.get("account_cr"), e["amount"]) for e in result]

    def test_without_the_reserve_071_is_posted(self):
        result = entries(self._doc(), {"Customer Settlements": [self._row(100)]})
        self.assertEqual(self._plain(result), [("944", "361", 100), ("071", None, 100)])

    def test_reserve_covers_the_whole_debt(self):
        self._reserve(150)
        result = entries(self._doc(reserve_created=1), {"Customer Settlements": [self._row(100)]})
        self.assertEqual(self._plain(result), [("38", "361", 100), ("071", None, 100)])

    def test_reserve_less_than_the_debt_the_rest_to_944(self):
        self._reserve(40)
        result = entries(self._doc(reserve_created=1), {"Customer Settlements": [self._row(100)]})
        self.assertEqual(codes(result), ["КБ-2"] * 3)
        self.assertEqual(self._plain(result), [("38", "361", 40), ("944", "361", 60), ("071", None, 100)])

    def test_reserve_of_another_counterparty_is_not_used(self):
        put_entry(self.payer, "2026-10-31", dr="944", cr="38", amount=500, dr_subconto=[("counterparty", self.supplier)], cr_subconto=[("counterparty", self.supplier)])
        result = entries(self._doc(reserve_created=1), {"Customer Settlements": [self._row(100)]})
        self.assertEqual(self._plain(result), [("944", "361", 100), ("071", None, 100)])

    def test_rows_of_one_document_share_the_balance(self):
        self._reserve(130)
        rows = {"Customer Settlements": [self._row(100), self._row(60)]}
        result = entries(self._doc(reserve_created=1), rows)
        self.assertEqual(
            self._plain(result),
            [("38", "361", 100), ("071", None, 100), ("38", "361", 30), ("944", "361", 30), ("071", None, 60)],
        )

    def test_payable_write_off_to_717(self):
        result = entries(self._doc("write_off_payable"), {"Supplier Settlements": [self._row(60, "supplier")]})
        self.assertEqual(self._plain(result), [("631", "717", 60)])
