# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2267 AC3: КР-1, КР-2, КР-2б, КР-3 (кредити і позики), ІР-1, ІР-2 (інші розрахунки з контрагентами) — posting → Дт / Кт,
amounts, subconto; «Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («гроші»), docs/гроші/кредити-і-позики.md,
docs/гроші/нарахування-відсотків-за-кредитами.md.
"""

from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, make_real, posting_case_class

PostingCase = posting_case_class()


class MoneyCase(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_bank_account, make_cash_box
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.money import make_cash_flow_item, make_loan

        self.box = make_cash_box(organization=self.payer).name
        self.bank = make_bank_account(owner=self.payer).name
        self.flow = make_cash_flow_item(direction="receipt").name
        self.lender = make_counterparty(counterparty_kind="legal_entity").name
        self.loan_contract = self.contract(self.payer, self.lender, "other")
        self.loan = make_loan(lender=self.lender, contract=self.loan_contract, ledger_account="601", principal=50000).name

    def bank_receipt(self, kind, **values):
        data = {"operation_kind": kind, "currency": self.currency, "bank_account": self.bank, "cash_flow_item": self.flow, "document_amount": 50000}
        data.update(values)
        return make_doc("Bank Receipt", self.payer, **data)

    def bank_payment(self, kind, **values):
        """Bank Payment calls the methods of its controller, so the document is a real (unsaved) one."""
        data = {
            "operation_kind": kind,
            "currency": self.currency,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
            "bank_account": self.bank,
            "cash_flow_item": self.flow,
            "document_amount": 700,
        }
        data.update(values)
        return make_real("Bank Payment", self.payer, **data)


class TestLoanPostings(MoneyCase):
    def test_kr_1_loan_received_on_the_account_of_the_loan(self):
        result = entries(self.bank_receipt("loan_received", loan=self.loan, counterparty=self.lender))
        self.assertEqual(codes(result), ["КР-1"], "КР-1 instead of НР-6")
        self.assertEntry(
            result[0], "311", "601", 50000,
            dr__bank_account=self.bank, dr__cash_flow_item=self.flow, cr__counterparty=self.lender, cr__contract=self.loan_contract,
        )

    def test_kr_2_body_and_kr_2b_interest_of_a_repayment(self):
        doc = self.bank_payment("loan_repayment", loan=self.loan, counterparty=self.lender, interest_amount=100)
        result = by_code(entries(doc))
        self.assertEqual(sorted(result), ["КР-2", "КР-2б"], "КР-2 / КР-2б instead of СР-7 / СР-8")
        self.assertEntry(
            result["КР-2"], "601", "311", 600,
            dr__counterparty=self.lender, dr__contract=self.loan_contract, cr__bank_account=self.bank, cr__cash_flow_item=self.flow,
        )
        self.assertEntry(result["КР-2б"], "684", "311", 100, dr__counterparty=self.lender, dr__contract=self.loan_contract, cr__bank_account=self.bank)

    def test_kr_2_without_interest_has_no_kr_2b(self):
        doc = self.bank_payment("loan_repayment", loan=self.loan, counterparty=self.lender, interest_amount=0)
        result = entries(doc)
        self.assertEqual(codes(result), ["КР-2"])
        self.assertEntry(result[0], "601", "311", 700)

    def test_kr_3_interest_accrued_951_to_684(self):
        doc = make_doc("Loan Interest Accrual", self.payer, loans=[{"loan": self.loan, "amount_currency": 250, "amount": 250}])
        result = entries(doc)
        self.assertEqual(codes(result), ["КР-3"])
        self.assertEntry(result[0], "951", "684", 250, dr__counterparty=self.lender, cr__counterparty=self.lender, cr__contract=self.loan_contract)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self.bank_receipt("loan_received", loan=self.loan, counterparty=self.lender))
        self.assertSilent(self.bank_payment("loan_repayment", loan=self.loan, counterparty=self.lender, interest_amount=100))
        self.assertSilent(make_doc("Loan Interest Accrual", self.payer, loans=[{"loan": self.loan, "amount": 250}]))


class TestOtherSettlementsPostings(MoneyCase):
    """«Інші розрахунки з контрагентами»: the account of the document (`ledger_account`), here 685 of a creditor."""

    def setUp(self):
        super().setUp()
        self.other_contract = self.contract(self.payer, self.supplier, "other")

    def values(self, **extra):
        data = {"counterparty": self.supplier, "ledger_account": "685", "other_contract": self.other_contract, "document_amount": 900}
        data.update(extra)
        return data

    def cash(self, doctype):
        return make_doc(doctype, self.payer, operation_kind="other_settlements", currency=self.currency, cash_box=self.box, cash_flow_item=self.flow, **self.values())

    def test_ir_1_cash_receipt(self):
        result = entries(self.cash("Cash Receipt"))
        self.assertEqual(codes(result), ["ІР-1"])
        self.assertEntry(
            result[0], "301", "685", 900,
            dr__cash_box=("Cash Box", self.box), dr__cash_flow_item=self.flow, cr__counterparty=self.supplier, cr__contract=self.other_contract,
        )

    def test_ir_1_bank_receipt(self):
        result = entries(self.bank_receipt("other_settlements", **self.values()))
        self.assertEqual(codes(result), ["ІР-1"])
        self.assertEntry(result[0], "311", "685", 900, dr__bank_account=self.bank, cr__counterparty=self.supplier, cr__contract=self.other_contract)

    def test_ir_2_cash_payment(self):
        result = entries(self.cash("Cash Payment"))
        self.assertEqual(codes(result), ["ІР-2"])
        self.assertEntry(
            result[0], "685", "301", 900,
            dr__counterparty=self.supplier, dr__contract=self.other_contract, cr__cash_box=("Cash Box", self.box), cr__cash_flow_item=self.flow,
        )

    def test_ir_2_bank_payment(self):
        result = entries(self.bank_payment("other_settlements", **self.values()))
        self.assertEqual(codes(result), ["ІР-2"])
        self.assertEntry(result[0], "685", "311", 900, dr__counterparty=self.supplier, dr__contract=self.other_contract, cr__bank_account=self.bank)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self.cash("Cash Receipt"))
        self.assertSilent(self.bank_payment("other_settlements", **self.values()))
