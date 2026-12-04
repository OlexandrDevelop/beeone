# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ПКО-1…6, ВКО-1…7, ПМК-1, НР-1…8, СР-1…8, ПК-1…2 — posting → Дт / Кт, amounts, subconto; the check off → none.

Source of truth: docs/бухоблік/проводки-документів.md («гроші»).
"""

# T-2717: як у 1С УТП аванси — на рахунках розрахунків 361 / 631 (без 681 / 371)
from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, make_real, posting_case_class

PostingCase = posting_case_class()


class MoneyCase(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_bank_account, make_cash_box
        from beeone_app.tests.factories.finance import make_income_expense_item
        from beeone_app.tests.factories.money import make_cash_flow_item

        self.box = make_cash_box(organization=self.payer).name
        self.bank = make_bank_account(owner=self.payer).name
        self.flow = make_cash_flow_item(direction="receipt").name
        self.expense_item = make_income_expense_item().name

    def movement(self, amount, settlement_type="debt", counterparty=None, contract=None, **extra):
        return {
            "settlement_type": settlement_type,
            "amount": -amount,
            "amount_currency": -amount,
            "counterparty": counterparty or self.customer,
            "contract": contract or self.customer_contract,
            "settlement_document_type": extra.pop("settlement_document_type", None),
            "settlement_document": extra.pop("settlement_document", None),
            **extra,
        }


class TestCashReceiptPostings(MoneyCase):
    def _doc(self, kind, **values):
        data = {
            "operation_kind": kind,
            "currency": self.currency,
            "cash_box": self.box,
            "cash_flow_item": self.flow,
            "document_amount": 300,
            "counterparty": self.customer,
        }
        data.update(values)
        return make_doc("Cash Receipt", self.payer, **data)

    def test_pko_1_debt_and_pko_2_advance_of_the_customer(self):
        movements = {"Customer Settlements": [self.movement(200, "debt", settlement_document_type="Sales Shipment", settlement_document="ВН-1"), self.movement(100, "advance")]}
        result = entries(self._doc("customer_payment"), movements)
        debt, advance = result
        self.assertEqual(debt["rule_code"], "ПКО-1")
        self.assertEntry(debt, "301", "361", 200, dr__cash_box=("Cash Box", self.box), dr__cash_flow_item=self.flow, cr__counterparty=self.customer, cr__contract=self.customer_contract)
        self.assertEqual(debt["subconto_cr"]["settlement_document"], ("Sales Shipment", "ВН-1"))
        self.assertEqual(advance["rule_code"], "ПКО-2")
        self.assertEntry(advance, "301", "361", 100, cr__counterparty=self.customer)

    def test_pko_3_refund_from_the_supplier(self):
        movements = {"Supplier Settlements": [self.movement(80, "advance", self.supplier, self.supplier_contract)]}
        entry = by_code(entries(self._doc("supplier_refund", counterparty=self.supplier), movements))["ПКО-3"]
        self.assertEntry(entry, "301", "631", 80, cr__counterparty=self.supplier)

    def test_pko_4_return_of_an_advance_holder(self):
        entry = by_code(entries(self._doc("advance_holder_return", advance_holder="Пр-1")))["ПКО-4"]
        self.assertEntry(entry, "301", "372", 300, dr__cash_box=("Cash Box", self.box))

    def test_pko_5_from_bank(self):
        entry = by_code(entries(self._doc("from_bank")))["ПКО-5"]
        self.assertEntry(entry, "301", "333", 300, cr__cash_flow_item=self.flow)

    def test_pko_6_other(self):
        entry = by_code(entries(self._doc("other", income_expense_item=self.expense_item)))["ПКО-6"]
        self.assertEqual((entry["account_dr"], entry["amount"]), ("301", 300))
        self.assertEqual(entry["subconto_cr"].get("income_expense_item"), self.expense_item)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("from_bank"))
        self.assertSilent(self._doc("customer_payment"), {"Customer Settlements": [self.movement(200)]})


class TestCashPaymentPostings(MoneyCase):
    def _doc(self, kind, **values):
        data = {
            "operation_kind": kind,
            "currency": self.currency,
            "cash_box": self.box,
            "cash_flow_item": self.flow,
            "document_amount": 300,
            "counterparty": self.supplier,
        }
        data.update(values)
        return make_doc("Cash Payment", self.payer, **data)

    def _supplier_movement(self, amount, kind):
        return self.movement(amount, kind, self.supplier, self.supplier_contract)

    def test_vko_1_debt_and_vko_2_advance_to_the_supplier(self):
        movements = {"Supplier Settlements": [self._supplier_movement(200, "debt"), self._supplier_movement(100, "advance")]}
        debt, advance = entries(self._doc("supplier_payment"), movements)
        self.assertEqual((debt["rule_code"], advance["rule_code"]), ("ВКО-1", "ВКО-2"))
        self.assertEntry(debt, "631", "301", 200, cr__cash_box=("Cash Box", self.box), dr__counterparty=self.supplier)
        self.assertEntry(advance, "631", "301", 100, dr__counterparty=self.supplier)

    def test_vko_3_refund_to_the_customer(self):
        movements = {"Customer Settlements": [self.movement(50, "debt")]}
        entry = by_code(entries(self._doc("customer_refund", counterparty=self.customer), movements))["ВКО-3"]
        self.assertEntry(entry, "361", "301", 50, dr__counterparty=self.customer)

    def test_vko_4_advance_issue(self):
        entry = by_code(entries(self._doc("advance_issue", advance_holder="Пр-1")))["ВКО-4"]
        self.assertEntry(entry, "372", "301", 300, cr__cash_box=("Cash Box", self.box))

    def test_vko_5_payroll(self):
        movements = {"Payroll Settlements": [{"employee": "Пр-2", "amount": -120}]}
        entry = by_code(entries(self._doc("payroll"), movements))["ВКО-5"]
        self.assertEntry(entry, "661", "301", 120, dr__employee="Пр-2", cr__cash_box=("Cash Box", self.box))

    def test_vko_6_to_bank(self):
        entry = by_code(entries(self._doc("to_bank")))["ВКО-6"]
        self.assertEntry(entry, "333", "301", 300, dr__cash_flow_item=self.flow)

    def test_vko_7_other(self):
        entry = by_code(entries(self._doc("other", income_expense_item=self.expense_item, department=self.department)))["ВКО-7"]
        self.assertEqual((entry["account_cr"], entry["amount"]), ("301", 300))
        self.assertEqual(entry["subconto_dr"].get("income_expense_item"), self.expense_item)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("to_bank"))
        self.assertSilent(self._doc("payroll"), {"Payroll Settlements": [{"employee": "Пр-2", "amount": -120}]})


class TestCashTransferPostings(MoneyCase):
    def _rows(self):
        return {
            "Cash Balance": [
                {"direction": "expense", "cash_kind": "cash", "cash_account": self.box, "currency": self.currency, "amount": -400},
                {"direction": "receipt", "cash_kind": "bank", "cash_account": self.bank, "currency": self.currency, "amount": 400},
            ]
        }

    def _doc(self):
        return make_doc("Cash Transfer", self.payer, currency=self.currency)

    def test_pmk_1_receiver_debit_sender_credit(self):
        entry = by_code(entries(self._doc(), self._rows()))["ПМК-1"]
        self.assertEntry(entry, "311", "301", 400, dr__bank_account=self.bank, cr__cash_box=("Cash Box", self.box))

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc(), self._rows())


class TestBankReceiptPostings(MoneyCase):
    def _doc(self, kind, **values):
        data = {
            "operation_kind": kind,
            "currency": self.currency,
            "bank_account": self.bank,
            "cash_flow_item": self.flow,
            "document_amount": 500,
            "counterparty": self.customer,
        }
        data.update(values)
        return make_doc("Bank Receipt", self.payer, **data)

    def test_nr_1_customer_debt_and_advance(self):
        movements = {"Customer Settlements": [self.movement(300, "debt"), self.movement(200, "advance")]}
        debt, advance = entries(self._doc("customer_payment"), movements)
        self.assertEntry(debt, "311", "361", 300, dr__bank_account=self.bank, dr__cash_flow_item=self.flow, cr__counterparty=self.customer)
        self.assertEntry(advance, "311", "361", 200, cr__counterparty=self.customer)
        self.assertEqual((debt["rule_code"], advance["rule_code"]), ("НР-1", "НР-1"))

    def test_nr_2_refund_from_the_supplier(self):
        movements = {"Supplier Settlements": [self.movement(500, "debt", self.supplier, self.supplier_contract)]}
        entry = by_code(entries(self._doc("supplier_refund", counterparty=self.supplier), movements))["НР-2"]
        self.assertEntry(entry, "311", "631", 500, cr__counterparty=self.supplier)

    def test_nr_3_nr_4_acquirer_credit_and_commission(self):
        from beeone_app.tests.factories.money import make_acquiring_terminal

        terminal = make_acquiring_terminal(organization=self.payer)
        doc = self._doc("from_acquirer", acquiring_terminal=terminal.name, acquiring_details=[{"credited_amount": 480, "commission_amount": 20}])
        result = by_code(entries(doc))
        self.assertEntry(result["НР-3"], "311", "333", 480, dr__bank_account=self.bank, cr__counterparty=terminal.acquirer)
        self.assertEntry(result["НР-4"], "92", "333", 20, cr__counterparty=terminal.acquirer)

    def test_nr_5_collection(self):
        entry = by_code(entries(self._doc("collection")))["НР-5"]
        self.assertEntry(entry, "311", "333", 500, cr__cash_flow_item=self.flow)

    def test_nr_6_loan_received(self):
        entry = by_code(entries(self._doc("loan_received", loan_contract=self.supplier_contract, counterparty=self.supplier)))["НР-6"]
        self.assertEntry(entry, "311", "601", 500, cr__counterparty=self.supplier, cr__contract=self.supplier_contract)

    def test_nr_7_currency_sale(self):
        entry = by_code(entries(self._doc("currency_sale")))["НР-7"]
        self.assertEntry(entry, "311", "334", 500)

    def test_nr_8_other(self):
        entry = by_code(entries(self._doc("other", income_expense_item=self.expense_item)))["НР-8"]
        self.assertEqual((entry["account_dr"], entry["amount"]), ("311", 500))
        self.assertEqual(entry["subconto_cr"].get("income_expense_item"), self.expense_item)

    def test_reflect_off_no_entries(self):
        for kind in ("collection", "currency_sale", "loan_received"):
            self.assertSilent(self._doc(kind))


class TestCardPaymentPostings(MoneyCase):
    def _doc(self, kind):
        from beeone_app.tests.factories.money import make_acquiring_terminal

        self.terminal = make_acquiring_terminal(organization=self.payer)
        return make_doc(
            "Card Payment",
            self.payer,
            operation_kind=kind,
            currency=self.currency,
            acquiring_terminal=self.terminal.name,
            cash_flow_item=self.flow,
            document_amount=90,
            counterparty=self.customer,
        )

    def test_pk_1_customer_pays_by_card(self):
        entry = by_code(entries(self._doc("customer_payment"), {"Customer Settlements": [self.movement(90)]}))["ПК-1"]
        self.assertEntry(entry, "333", "361", 90, dr__counterparty=self.terminal.acquirer, dr__cash_flow_item=self.flow, cr__counterparty=self.customer)

    def test_pk_2_refund_to_the_card(self):
        entry = by_code(entries(self._doc("customer_refund"), {"Customer Settlements": [self.movement(90)]}))["ПК-2"]
        self.assertEntry(entry, "361", "333", 90, cr__counterparty=self.terminal.acquirer, dr__counterparty=self.customer)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("customer_payment"), {"Customer Settlements": [self.movement(90)]})


class TestBankPaymentPostings(MoneyCase):
    """Bank Payment calls the methods of its controller, so the documents are real (unsaved) ones."""

    def _doc(self, kind, **values):
        data = {
            "operation_kind": kind,
            "currency": self.currency,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
            "bank_account": self.bank,
            "cash_flow_item": self.flow,
            "document_amount": 700,
            "counterparty": self.supplier,
        }
        data.update(values)
        return make_real("Bank Payment", self.payer, **data)

    def test_sr_1_supplier_debt_and_advance(self):
        movements = {"Supplier Settlements": [self.movement(500, "debt", self.supplier, self.supplier_contract), self.movement(200, "advance", self.supplier, self.supplier_contract)]}
        debt, advance = entries(self._doc("supplier_payment"), movements)
        self.assertEqual((debt["rule_code"], advance["rule_code"]), ("СР-1", "СР-1"))
        self.assertEntry(debt, "631", "311", 500, dr__counterparty=self.supplier, cr__bank_account=self.bank, cr__cash_flow_item=self.flow)
        self.assertEntry(advance, "631", "311", 200)

    def test_sr_2_refund_to_the_customer(self):
        movements = {"Customer Settlements": [self.movement(700, "debt")]}
        entry = by_code(entries(self._doc("customer_refund", counterparty=self.customer), movements))["СР-2"]
        self.assertEntry(entry, "361", "311", 700, dr__counterparty=self.customer)

    def test_sr_3_tax_payment(self):
        from beeone_app.tests.factories.ledger import make_tax_kind

        tax = make_tax_kind()
        doc = self._doc("tax_payment", taxes=[{"tax": tax.name, "amount": 150}])
        entry = by_code(entries(doc))["СР-3"]
        self.assertEqual((entry["account_cr"], entry["amount"]), ("311", 150))
        self.assertEqual(entry["subconto_dr"].get("tax_kind"), tax.name)

    def test_sr_4_payroll(self):
        movements = {"Payroll Settlements": [{"employee": "Пр-3", "amount": -300}]}
        entry = by_code(entries(self._doc("payroll"), movements))["СР-4"]
        self.assertEntry(entry, "661", "311", 300, dr__employee="Пр-3")

    def test_sr_5_cash_withdrawal(self):
        entry = by_code(entries(self._doc("cash_withdrawal")))["СР-5"]
        self.assertEntry(entry, "333", "311", 700, dr__cash_flow_item=self.flow)

    def test_sr_6_currency_exchange(self):
        movements = {"Cash Balance": [{"direction": "receipt", "currency": self.currency, "amount": 700, "amount_currency": 700}]}
        entry = by_code(entries(self._doc("currency_exchange"), movements))["СР-6"]
        self.assertEqual((entry["account_dr"], entry["account_cr"], entry["amount"]), ("334", "311", 700))

    def test_sr_7_loan_repayment_body_and_sr_8_interest(self):
        doc = self._doc("loan_repayment", loan_contract=self.supplier_contract, interest_amount=100, income_expense_item=self.expense_item)
        result = by_code(entries(doc))
        self.assertEntry(result["СР-7"], "601", "311", 600, dr__counterparty=self.supplier, dr__contract=self.supplier_contract)
        self.assertEqual((result["СР-8"]["account_cr"], result["СР-8"]["amount"]), ("311", 100))

    def test_sr_8_other(self):
        entry = by_code(entries(self._doc("other", income_expense_item=self.expense_item)))["СР-8"]
        self.assertEqual((entry["account_cr"], entry["amount"]), ("311", 700))
        self.assertEqual(entry["subconto_dr"].get("income_expense_item"), self.expense_item)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("cash_withdrawal"))
        self.assertSilent(self._doc("other", income_expense_item=self.expense_item))
