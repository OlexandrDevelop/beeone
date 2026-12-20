# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3023: Debt Offset and Debt Adjustment of foreign-currency contracts post the debt at its book value.

Source of truth: docs/взаєморозрахунки/взаємозалік.md (А1), docs/взаєморозрахунки/коригування-боргу.md (А2),
docs/бухоблік/проводки-документів.md (ВЗЛ-1/2, КБ-1); НП(С)БО 21 п. 8, Інструкція № 291 (рахунки 714, 945).

Example: an advance of 1000 USD (681, book value 41 000 UAH) offset against a debt of 1000 USD (361, 42 000 UAH):
Дт 681 Кт 361 41 000 (1000 USD) and Дт 945 Кт 361 1 000 (0 USD) — not 1000 hryvnias.
"""

from decimal import Decimal

import frappe
from frappe.utils import flt

from beeone_app.settlements.doctype.debt_adjustment import debt_adjustment_movements as adj
from beeone_app.settlements.doctype.debt_offset import debt_offset_settlement_movements as off
from beeone_app.tests.factories.settlements import make_customer_settlements_row, make_supplier_settlements_row
from beeone_app.tests.ledger.t2267_harness import entries, make_doc, posting_case_class

PostingCase = posting_case_class()
D = frappe._dict
ADVANCE = ("Cash Receipt", "ADV-T3023")
INVOICE = ("Sales Shipment", "INV-T3023")


class ForeignDebtCase(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_currency
        from beeone_app.tests.factories.counterparties import make_counterparty_contract

        from beeone_app.company.settings import clear_settings_cache

        frappe.db.set_single_value("BeeOne Settings", "use_multi_currency", 1)
        clear_settings_cache()
        self.usd = make_currency("USD").name
        self.usd_customer = make_counterparty_contract(counterparty=self.customer, organization=self.payer,
            contract_kind="with_customer", settlement_currency=self.usd, settlement_mode="by_documents").name
        self.usd_customer_2 = make_counterparty_contract(counterparty=self.customer, organization=self.payer,
            contract_kind="with_customer", settlement_currency=self.usd, settlement_mode="by_documents").name
        self.usd_supplier = make_counterparty_contract(counterparty=self.supplier, organization=self.payer,
            contract_kind="with_supplier", settlement_currency=self.usd, settlement_mode="by_documents").name

    def post_customer(self, contract, amount, currency, settlement_type="debt", document=None):
        make_customer_settlements_row(self.customer, contract, amount, currency, settlement_type, "receipt",
            settlement_document=document, posting_date="2026-01-05")

    def movements(self, doc):
        return {"Customer Settlements": off.customer_settlement_movements(doc), "Supplier Settlements": off.supplier_settlement_movements(doc)}


class TestAdvanceOffset(ForeignDebtCase):
    def _offset(self, amount=1000):
        self.post_customer(self.usd_customer, 41000, 1000, "advance", ADVANCE)
        self.post_customer(self.usd_customer, 42000, 1000, "debt", INVOICE)
        return make_doc("Debt Offset", self.payer, operation_kind="advance_offset", currency=self.currency,
            counterparty=self.customer, customer_debts=[], supplier_debts=[], debt_transfers=[],
            advance_rows=[D(ledger_kind="customer", contract=self.usd_customer, settlement_amount=amount,
                advance_document_type=ADVANCE[0], advance_document=ADVANCE[1],
                debt_document_type=INVOICE[0], debt_document=INVOICE[1])])

    def test_movements_are_at_book_value(self):
        rows = off.customer_settlement_movements(self._offset())
        by_type = {r["settlement_type"]: r for r in rows}
        self.assertEqual((by_type["advance"]["amount"], by_type["advance"]["amount_currency"]), (-41000.0, -1000.0))
        self.assertEqual((by_type["debt"]["amount"], by_type["debt"]["amount_currency"]), (-42000.0, -1000.0))

    def test_partial_offset_takes_the_share_of_the_book_value(self):
        by_type = {r["settlement_type"]: r for r in off.customer_settlement_movements(self._offset(400))}
        self.assertEqual((by_type["advance"]["amount"], by_type["advance"]["amount_currency"]), (-16400.0, -400.0))
        self.assertEqual((by_type["debt"]["amount"], by_type["debt"]["amount_currency"]), (-16800.0, -400.0))

    def test_entries_differ_by_exchange_loss_945(self):
        doc = self._offset()
        result = [e for e in entries(doc, self.movements(doc)) if e["rule_code"] == "ВЗЛ-1"]
        self.assertEqual(len(result), 2)
        main, loss = result
        self.assertEqual((Decimal(str(main["amount"])), main["currency_amount_dr"], main["currency_amount_cr"]),
            (Decimal(41000), Decimal(1000), Decimal(1000)))
        self.assertEqual((loss["account_dr"], loss["account_cr"], Decimal(str(loss["amount"]))), ("945", main["account_cr"], Decimal(1000)))
        self.assertEqual(loss["currency_amount_cr"], 0)
        # the credit side of the entries = the book value of the debt in hryvnias and in currency (= the register)
        self.assertEqual(sum(Decimal(str(e["amount"])) for e in result), Decimal(42000))
        self.assertEqual(sum(Decimal(str(e["currency_amount_cr"])) for e in result), Decimal(1000))
        self.assertEqual(sum(Decimal(str(e["amount"])) for e in result if e["account_dr"] != "945"), Decimal(41000))

    def test_advance_dearer_than_debt_is_exchange_gain_714(self):
        doc = self._offset()
        rows = self.movements(doc)
        for row in rows["Customer Settlements"]:
            row["amount"] = -(42000.0 if row["settlement_type"] == "advance" else 41000.0)
        result = [e for e in entries(doc, rows) if e["rule_code"] == "ВЗЛ-1"]
        gain = [e for e in result if e["account_cr"] == "714"]
        self.assertEqual([(e["account_dr"], Decimal(str(e["amount"]))) for e in gain], [(result[0]["account_dr"], Decimal(1000))])

    def test_accounting_currency_contract_is_unchanged(self):
        doc = make_doc("Debt Offset", self.payer, operation_kind="advance_offset", currency=self.currency,
            counterparty=self.customer, customer_debts=[], supplier_debts=[], debt_transfers=[],
            advance_rows=[D(ledger_kind="customer", contract=self.customer_contract, settlement_amount=250)])
        rows = off.customer_settlement_movements(doc)
        self.assertEqual([(r["amount"], r["amount_currency"]) for r in rows], [(-250.0, -250.0)] * 2)
        result = [e for e in entries(doc, self.movements(doc)) if e["rule_code"] == "ВЗЛ-1"]
        self.assertEqual([(e["account_dr"], e["account_cr"], Decimal(str(e["amount"]))) for e in result],
            [(result[0]["account_dr"], result[0]["account_cr"], Decimal(250))])


class TestDebtTransfer(ForeignDebtCase):
    def _transfer(self, to_contract):
        self.post_customer(self.usd_customer, 42000, 1000, "debt", INVOICE)
        return make_doc("Debt Offset", self.payer, operation_kind="debt_transfer", currency=self.currency,
            customer_debts=[], supplier_debts=[], advance_rows=[],
            debt_transfers=[D(ledger_kind="customer", from_counterparty=self.customer, from_contract=self.usd_customer,
                from_document_type=INVOICE[0], from_document=INVOICE[1], settlement_type="debt",
                to_counterparty=self.customer, to_contract=to_contract, settlement_amount=1000)])

    def test_between_foreign_contracts_moves_the_book_value(self):
        doc = self._transfer(self.usd_customer_2)
        rows = off.customer_settlement_movements(doc)
        self.assertEqual([(r["direction"], r["amount"], r["amount_currency"]) for r in rows],
            [("expense", -42000.0, -1000.0), ("receipt", 42000.0, 1000.0)])
        result = [e for e in entries(doc, self.movements(doc)) if e["rule_code"] == "ВЗЛ-2"]
        self.assertEqual([(Decimal(str(e["amount"])), e["currency_amount_dr"], e["currency_amount_cr"]) for e in result],
            [(Decimal(42000), Decimal(1000), Decimal(1000))])  # no difference: the same book value on both sides

    def test_to_the_accounting_currency_contract_keeps_hryvnias(self):
        rows = off.customer_settlement_movements(self._transfer(self.customer_contract))
        self.assertEqual([(r["direction"], r["amount"], r["amount_currency"]) for r in rows],
            [("expense", -42000.0, -1000.0), ("receipt", 42000.0, 42000.0)])


class TestDebtAdjustment(ForeignDebtCase):
    def _doc(self, kind, amount=1000, **values):
        self.post_customer(self.usd_customer, 42000, 1000, "debt", INVOICE)
        doc = make_doc("Debt Adjustment", self.payer, operation_kind=kind, currency=self.currency, department=self.department,
            counterparty=self.customer, income_expense_item=None,
            debts=[D(ledger_kind="customer", contract=self.usd_customer, settlement_type="debt", settlement_amount=amount,
                settlement_document_type=INVOICE[0], settlement_document=INVOICE[1], amount=amount)], **values)
        return doc

    def test_write_off_of_a_foreign_debt_is_at_book_value(self):
        doc = self._doc("write_off_receivable")
        adj.apply_book_values(doc)
        self.assertEqual(doc.debts[0].amount, 42000.0)
        self.assertEqual(doc.document_amount, 42000.0)
        rows = adj.make_movements(doc)["Customer Settlements"]
        self.assertEqual([(r["amount"], r["amount_currency"]) for r in rows], [(-42000.0, -1000.0)])
        result = [e for e in entries(doc, {"Customer Settlements": rows}) if e["rule_code"] == "КБ-1"]
        self.assertEqual([(e["account_dr"], e.get("account_cr"), Decimal(str(e["amount"]))) for e in result],
            [("944", result[0]["account_cr"], Decimal(42000)), ("071", None, Decimal(42000))])
        self.assertEqual(result[0]["currency_amount_cr"], Decimal(1000))

    def test_partial_write_off(self):
        doc = self._doc("write_off_receivable", 250)
        rows = adj.make_movements(doc)["Customer Settlements"]
        self.assertEqual([(r["amount"], r["amount_currency"]) for r in rows], [(-10500.0, -250.0)])

    def test_accounting_currency_contract_is_unchanged(self):
        doc = make_doc("Debt Adjustment", self.payer, operation_kind="write_off_receivable", currency=self.currency,
            counterparty=self.customer, income_expense_item=None,
            debts=[D(ledger_kind="customer", contract=self.customer_contract, settlement_type="debt", settlement_amount=90, amount=90)])
        adj.recalculate(doc)
        adj.apply_book_values(doc)
        rows = adj.make_movements(doc)["Customer Settlements"]
        self.assertEqual([(r["amount"], r["amount_currency"]) for r in rows], [(-90.0, -90.0)])
        self.assertEqual(flt(doc.document_amount), 90.0)
