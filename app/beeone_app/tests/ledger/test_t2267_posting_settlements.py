# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ІВ-1…2, АЗ-1…4, ВЗЛ-1…3, КБ-1…4 — posting → Дт / Кт, amounts, subconto; the check off → none.

Source of truth: docs/бухоблік/проводки-документів.md («фінанси», «гроші › авансовий звіт», «взаєморозрахунки»).
"""

import frappe

from beeone_app.ledger.postings import common as c
from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TestOtherExpensesPostings(PostingCase):
    def _doc(self, organization=None):
        from beeone_app.tests.factories.finance import make_income_expense_item

        self.item_expense = make_income_expense_item().name
        return make_doc(
            "Other Expenses",
            organization or self.payer,
            counterparty=self.supplier,
            contract=self.supplier_contract,
            currency=self.currency,
            department=self.department,
            expenses=[{"income_expense_item": self.item_expense, "amount": 1000, "vat_amount": 200, "total": 1200}],
        )

    def test_iv_1_expense_and_iv_2_vat(self):
        result = by_code(entries(self._doc()))
        iv1 = result["ІВ-1"]
        self.assertEqual((iv1["account_cr"], iv1["amount"]), ("631", 1000))
        self.assertEqual(iv1["subconto_dr"].get("income_expense_item"), self.item_expense)
        self.assertEqual(iv1["subconto_dr"].get("department"), self.department)
        self.assertEqual(iv1["subconto_cr"]["counterparty"], self.supplier)
        self.assertEqual(iv1["subconto_cr"]["settlement_document"], ("Other Expenses", "OTH-T2267-1"))
        self.assertEntry(result["ІВ-2"], "644", "631", 200, dr__counterparty=self.supplier)

    def test_iv_1_contract_settled_as_whole_has_no_settlement_document(self):
        # as in 1C: «Документ розрахунків» is filled only for a contract settled by documents
        self.supplier_contract = self.contract(self.payer, self.supplier, settlement_mode="by_contract")
        iv1 = by_code(entries(self._doc()))["ІВ-1"]
        self.assertEqual(iv1["subconto_cr"].get("contract"), self.supplier_contract)
        self.assertNotIn("settlement_document", iv1["subconto_cr"])

    def test_iv_1_with_vat_for_a_non_payer(self):
        doc = self._doc(self.non_payer)
        doc.contract = self.contract(self.non_payer, self.supplier)
        result = by_code(entries(doc))
        self.assertEqual(result["ІВ-1"]["amount"], 1200)
        self.assertNotIn("ІВ-2", result)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class TestExpenseReportPostings(PostingCase):
    def _doc(self, **values):
        from beeone_app.tests.factories.finance import make_income_expense_item

        self.item_expense = make_income_expense_item().name
        data = {
            "currency": self.currency,
            "advance_holder": "Пр-9",
            "warehouse": self.warehouse,
            "department": self.department,
            "inventory": [{"item": self.item, "qty": 2, "amount": 100, "vat_amount": 20, "total": 120, "supplier": self.supplier}],
            "expenses": [{"income_expense_item": self.item_expense, "amount": 50, "vat_amount": 10, "total": 60, "supplier": self.supplier}],
        }
        data.update(values)
        return make_doc("Expense Report", self.payer, **data)

    def test_az_1_stock_az_2_expense_az_4_vat(self):
        result = entries(self._doc())
        stock = next(e for e in result if e["rule_code"] == "АЗ-1")
        expense = next(e for e in result if e["rule_code"] == "АЗ-2")
        vat = [e for e in result if e["rule_code"] == "АЗ-4"]
        self.assertEntry(stock, "281", "372", 100, dr__item=self.item, dr__warehouse=self.warehouse, cr__employee="Пр-9")
        self.assertEqual(stock["qty_dr"], 2)
        self.assertEqual((expense["account_cr"], expense["amount"]), ("372", 50))
        self.assertEqual(expense["subconto_dr"].get("income_expense_item"), self.item_expense)
        self.assertEqual([(e["account_dr"], e["account_cr"], e["amount"]) for e in vat], [("644", "372", 20), ("644", "372", 10)])
        self.assertEqual(vat[0]["subconto_dr"]["counterparty"], self.supplier)

    def test_az_3_payment_to_a_supplier_by_the_accountable_person(self):
        movement = {"settlement_type": "debt", "amount": -70, "amount_currency": -70, "counterparty": self.supplier, "contract": self.supplier_contract}
        entry = by_code(entries(self._doc(inventory=[], expenses=[]), {"Supplier Settlements": [movement]}))["АЗ-3"]
        self.assertEntry(entry, "631", "372", 70, dr__counterparty=self.supplier, cr__employee="Пр-9")

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class DebtCase(PostingCase):
    def setUp(self):
        super().setUp()
        self.supplier_contract_2 = self.contract(self.payer, self.supplier)
        self.customer_contract_2 = self.contract(self.payer, self.customer, "with_customer")

    def row(self, side, amount, direction, kind="debt", contract=None):
        customers = side == "customer"
        return {
            "settlement_type": kind,
            "direction": direction,
            "amount": -amount if direction == "expense" else amount,
            "amount_currency": -amount if direction == "expense" else amount,
            "counterparty": self.customer if customers else self.supplier,
            "contract": contract or (self.customer_contract if customers else self.supplier_contract),
        }


class TestDebtOffsetPostings(DebtCase):
    def _doc(self, kind):
        return make_doc("Debt Offset", self.payer, operation_kind=kind, currency=self.currency)

    def _pair(self):
        return {"Customer Settlements": [self.row("customer", 400, "expense")], "Supplier Settlements": [self.row("supplier", 400, "expense")]}

    def test_vzl_1_counter_claims(self):
        entry = by_code(entries(self._doc("counter_claims"), self._pair()))["ВЗЛ-1"]
        self.assertEntry(entry, "631", "361", 400, dr__counterparty=self.supplier, cr__counterparty=self.customer)

    def test_vzl_1_advance_offset(self):
        rows = {
            "Customer Settlements": [self.row("customer", 250, "expense", "advance"), self.row("customer", 250, "expense", "debt", self.customer_contract_2)],
        }
        entry = by_code(entries(self._doc("advance_offset"), rows))["ВЗЛ-1"]
        self.assertEntry(entry, "361", "361", 250, dr__contract=self.customer_contract, cr__contract=self.customer_contract_2)  # T-2717: аванс на 361

    def test_vzl_2_debt_transfer_between_contracts(self):
        rows = {"Customer Settlements": [self.row("customer", 300, "expense"), self.row("customer", 300, "receipt", contract=self.customer_contract_2)]}
        entry = by_code(entries(self._doc("debt_transfer"), rows))["ВЗЛ-2"]
        self.assertEntry(entry, "361", "361", 300, dr__contract=self.customer_contract_2, cr__contract=self.customer_contract)

    def test_vzl_2_customer_advance_transfer_t3024(self):
        """T-3024: the advance 1200 moves from the contract 1 to the contract 2: Дт 361(дог.1) Кт 361(дог.2), not the other way round."""
        rows = {"Customer Settlements": [
            self.row("customer", 1200, "expense", "advance"),
            self.row("customer", 1200, "receipt", "advance", self.customer_contract_2),
        ]}
        result = entries(self._doc("debt_transfer"), rows)
        self.assertEqual(codes(result), ["ВЗЛ-2"])
        self.assertEntry(result[0], "361", "361", 1200, dr__contract=self.customer_contract, cr__contract=self.customer_contract_2)

    def test_vzl_2_supplier_advance_transfer_t3024(self):
        """The advance given 700 from the contract 1 to the contract 2: Дт 631(дог.2) Кт 631(дог.1) (the asset moves to 2)."""
        rows = {"Supplier Settlements": [
            self.row("supplier", 700, "expense", "advance"),
            self.row("supplier", 700, "receipt", "advance", self.supplier_contract_2),
        ]}
        result = entries(self._doc("debt_transfer"), rows)
        self.assertEqual(codes(result), ["ВЗЛ-2"])
        self.assertEntry(result[0], "631", "631", 700, dr__contract=self.supplier_contract_2, cr__contract=self.supplier_contract)

    def test_vzl_1_counter_claims_with_customer_advance_t3024(self):
        """The advance received 500 (a liability) is set off against the advance given 500 (an asset): Дт 361 (customer) Кт 631 (supplier)."""
        rows = {"Customer Settlements": [self.row("customer", 500, "expense", "advance")], "Supplier Settlements": [self.row("supplier", 500, "expense", "advance")]}
        entry = by_code(entries(self._doc("counter_claims"), rows))["ВЗЛ-1"]
        self.assertEntry(entry, "361", "631", 500, dr__counterparty=self.customer, cr__counterparty=self.supplier)

    def test_vzl_3_between_organizations(self):
        entry = by_code(entries(self._doc("inter_organization"), self._pair()))["ВЗЛ-3"]
        self.assertEntry(entry, "631", "361", 400, dr__counterparty=self.supplier)

    def test_kinds_do_not_cross(self):
        self.assertEqual(codes(entries(self._doc("counter_claims"), self._pair())), ["ВЗЛ-1"])
        self.assertEqual(codes(entries(self._doc("debt_transfer"), self._pair())), ["ВЗЛ-2"])

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("counter_claims"), self._pair())


class TestDebtAdjustmentPostings(DebtCase):
    def _doc(self, kind, **values):
        return make_doc("Debt Adjustment", self.payer, operation_kind=kind, currency=self.currency, department=self.department, **values)

    def _customer_row(self, direction="expense"):
        return {"Customer Settlements": [self.row("customer", 90, direction)]}

    def test_kb_1_write_off_receivable_to_bad_debt_and_071(self):
        result = entries(self._doc("write_off_receivable"), self._customer_row())
        self.assertEqual(codes(result), ["КБ-1", "КБ-1"])
        self.assertEntry(result[0], "944", "361", 90, dr__counterparty=self.customer, cr__counterparty=self.customer)
        self.assertEntry(result[1], "071", None, 90, dr__counterparty=self.customer)

    def test_kb_2_without_a_reserve_balance_all_to_944_and_071(self):  # the balance of 38 is checked in T-2825
        result = entries(self._doc("write_off_receivable", reserve_created=1), self._customer_row())
        self.assertEqual(codes(result), ["КБ-2", "КБ-2"])
        self.assertEntry(result[0], "944", "361", 90, dr__counterparty=self.customer)
        self.assertEntry(result[1], "071", None, 90, dr__counterparty=self.customer)

    def test_kb_3_write_off_payable(self):
        rows = {"Supplier Settlements": [self.row("supplier", 60, "expense")]}
        entry = by_code(entries(self._doc("write_off_payable"), rows))["КБ-3"]
        self.assertEntry(entry, "631", "717", 60, dr__counterparty=self.supplier)

    def test_kb_4_manual_by_the_sign(self):
        grows = by_code(entries(self._doc("manual"), self._customer_row("receipt")))["КБ-4"]
        self.assertEntry(grows, "361", "719", 90, dr__counterparty=self.customer)
        falls = by_code(entries(self._doc("manual"), self._customer_row("expense")))["КБ-4"]
        self.assertEntry(falls, "949", "361", 90, cr__counterparty=self.customer)
        payable = by_code(entries(self._doc("manual"), {"Supplier Settlements": [self.row("supplier", 40, "receipt")]}))["КБ-4"]
        self.assertEntry(payable, "949", "631", 40, cr__counterparty=self.supplier)

    def test_kb_4_manual_advance_t3024(self):
        """T-3024: a received advance grows by 300 — Дт 949 Кт 361; falls by 300 — Дт 361 Кт 719;
        an advance given grows by 200 — Дт 631 Кт 719; falls by 200 — Дт 949 Кт 631."""
        def one(side, amount, direction):
            return by_code(entries(self._doc("manual"), {f"{side.capitalize()} Settlements": [self.row(side, amount, direction, "advance")]}))["КБ-4"]

        self.assertEntry(one("customer", 300, "receipt"), "949", "361", 300, cr__counterparty=self.customer)
        self.assertEntry(one("customer", 300, "expense"), "361", "719", 300, dr__counterparty=self.customer)
        self.assertEntry(one("supplier", 200, "receipt"), "631", "719", 200, dr__counterparty=self.supplier)
        self.assertEntry(one("supplier", 200, "expense"), "949", "631", 200, cr__counterparty=self.supplier)

    def test_write_off_rows_reject_an_advance_t3024(self):
        from frappe.exceptions import ValidationError

        from beeone_app.settlements.doctype.debt_adjustment.debt_adjustment import DebtAdjustment

        for kind in ("write_off_receivable", "write_off_payable"):
            doc = frappe._dict(operation_kind=kind, debts=[frappe._dict(settlement_type="advance", idx=2)])
            with self.assertRaises(ValidationError):
                DebtAdjustment.check_write_off_rows(doc)
        DebtAdjustment.check_write_off_rows(frappe._dict(operation_kind="write_off_payable", debts=[frappe._dict(settlement_type="debt")]))
        DebtAdjustment.check_write_off_rows(frappe._dict(operation_kind="manual", debts=[frappe._dict(settlement_type="advance")]))

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc("write_off_receivable"), self._customer_row())
        self.assertSilent(self._doc("manual"), self._customer_row())
