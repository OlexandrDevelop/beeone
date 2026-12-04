# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ДИВ-1…3 (нарахування дивідендів) — posting → Дт / Кт, amounts, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («бухоблік»), docs/бухоблік/нарахування-дивідендів.md.
"""

import frappe

from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TestDividendAccrualPostings(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.counterparties import make_counterparty

        self.founder = make_counterparty().name
        self.other_founder = make_counterparty().name
        self.pit = frappe.db.get_value("Tax Kind", {"code": "pit"})
        self.levy = frappe.db.get_value("Tax Kind", {"code": "military_levy"})

    def _doc(self, founders=None):
        founders = founders or [{"founder": self.founder, "share": 100, "amount": 10000, "pit": 500, "military_levy": 500, "net": 9000}]
        return make_doc("Dividend Accrual", self.payer, founders=founders)

    def test_div_1_dividends_from_443_to_the_founder(self):
        entry = by_code(entries(self._doc()))["ДИВ-1"]
        self.assertEntry(entry, "443", "671", 10000, cr__counterparty=self.founder)

    def test_div_2_pit_withheld(self):
        entry = by_code(entries(self._doc()))["ДИВ-2"]
        self.assertEntry(entry, "671", "641", 500, dr__counterparty=self.founder, cr__tax_kind=self.pit)

    def test_div_3_military_levy_withheld(self):
        entry = by_code(entries(self._doc()))["ДИВ-3"]
        self.assertEntry(entry, "671", "642", 500, dr__counterparty=self.founder, cr__tax_kind=self.levy)

    def test_one_set_per_founder_and_no_withholding_of_zero(self):
        founders = [
            {"founder": self.founder, "share": 60, "amount": 6000, "pit": 300, "military_levy": 300},
            {"founder": self.other_founder, "share": 40, "amount": 4000, "pit": 0, "military_levy": 0},
        ]
        result = entries(self._doc(founders))
        self.assertEqual(codes(result), ["ДИВ-1", "ДИВ-1", "ДИВ-2", "ДИВ-3"])
        self.assertEntry(result[1], "443", "671", 4000, cr__counterparty=self.other_founder)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())
