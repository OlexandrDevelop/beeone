# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2267 AC3: НР-9 (Надходження на рахунок / Відшкодування від ПФУ) — posting → Дт / Кт, amounts, subconto; the check off → none.

Source of truth: docs/бухоблік/проводки-документів.md («гроші», row НР-9): Дт 311 (БР; СРГК) Кт 377 (К = `counterparty`,
орган ПФУ), сума `document_amount`.
"""

from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TestBankReceiptPfuPostings(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_bank_account
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.money import make_cash_flow_item

        self.bank = make_bank_account(owner=self.payer).name
        self.flow = make_cash_flow_item(direction="receipt").name
        self.pfu = make_counterparty().name

    def _doc(self, **values):
        data = {
            "operation_kind": "pfu_reimbursement",
            "currency": self.currency,
            "bank_account": self.bank,
            "cash_flow_item": self.flow,
            "document_amount": 1250,
            "counterparty": self.pfu,
        }
        data.update(values)
        return make_doc("Bank Receipt", self.payer, **data)

    def test_nr_9_reimbursement_from_the_pfu(self):
        result = entries(self._doc())
        self.assertEqual(codes(result), ["НР-9"])
        self.assertEntry(
            by_code(result)["НР-9"], "311", "377", 1250,
            dr__bank_account=self.bank, dr__cash_flow_item=self.flow, cr__counterparty=self.pfu,
        )

    def test_nr_9_zero_amount_no_entries(self):
        self.assertEqual(entries(self._doc(document_amount=0)), [])

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())
