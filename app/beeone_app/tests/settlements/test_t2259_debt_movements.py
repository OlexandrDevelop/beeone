# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2259: movements of Debt Offset and Debt Adjustment (docs/взаєморозрахунки/взаємозалік.md, коригування-боргу.md).

Pure builder tests: the documents are frappe._dict objects, the contract → counterparty lookup is stubbed.
"""

import unittest
from unittest import mock

import frappe

from beeone_app.settlements.doctype.debt_adjustment import debt_adjustment_movements as adj
from beeone_app.settlements.doctype.debt_offset import debt_offset_settlement_movements as off

D = frappe._dict


def _contract_counterparty(doctype, name, field):
    if field != "counterparty":  # T-3023: the contracts of these tests are in the accounting currency
        return None
    return {"C-CUST": "CP1", "C-SUP": "CP1", "C-OTHER": "CP2"}.get(name)


class TestDebtOffsetMovements(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(off.frappe.db, "get_value", side_effect=_contract_counterparty)
        patcher.start()
        self.addCleanup(patcher.stop)

    def doc(self, **kw):
        base = D(organization="ORG", counterparty="CP1", customer_debts=[], supplier_debts=[], debt_transfers=[],
            advance_rows=[])
        base.update(kw)
        return base

    def test_counter_claims_expense_both_ledgers(self):
        doc = self.doc(operation_kind="counter_claims",
            customer_debts=[D(contract="C-CUST", settlement_type="debt", settlement_amount=100, amount=100)],
            supplier_debts=[D(contract="C-SUP", settlement_type="debt", settlement_amount=100, amount=100)])
        cust = off.customer_settlement_movements(doc)
        sup = off.supplier_settlement_movements(doc)
        self.assertEqual([(r["direction"], r["amount"], r["settlement_type"]) for r in cust], [("expense", -100.0, "debt")])
        self.assertEqual([(r["direction"], r["amount"]) for r in sup], [("expense", -100.0)])

    def test_row_counterparty_is_the_contract_owner(self):
        doc = self.doc(operation_kind="counter_claims",
            customer_debts=[D(contract="C-OTHER", settlement_type="advance", settlement_amount=50)])
        self.assertEqual(off.customer_settlement_movements(doc)[0]["counterparty"], "CP2")

    def test_debt_transfer_expense_from_receipt_to(self):
        doc = self.doc(operation_kind="debt_transfer", debt_transfers=[D(ledger_kind="supplier", from_counterparty="CP1",
            from_contract="C-SUP", settlement_type="debt", to_counterparty="CP2", to_contract="C-OTHER", settlement_amount=70)])
        rows = off.supplier_settlement_movements(doc)
        self.assertEqual([(r["counterparty"], r["direction"], r["amount"]) for r in rows],
            [("CP1", "expense", -70.0), ("CP2", "receipt", 70.0)])
        self.assertEqual(off.customer_settlement_movements(doc), [])

    def test_advance_offset_two_expenses(self):
        doc = self.doc(operation_kind="advance_offset",
            advance_rows=[D(ledger_kind="customer", contract="C-CUST", settlement_amount=30)])
        rows = off.customer_settlement_movements(doc)
        self.assertEqual(sorted(r["settlement_type"] for r in rows), ["advance", "debt"])
        self.assertTrue(all(r["amount"] == -30.0 for r in rows))


class TestDebtAdjustmentMovements(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(adj.frappe.db, "get_value", side_effect=_contract_counterparty)
        patcher.start()
        self.addCleanup(patcher.stop)

    def doc(self, kind, rows, **kw):
        doc = D(operation_kind=kind, organization="ORG", counterparty="CP1", income_expense_item="IEI",
            business_line="BL", debts=[D(r) for r in rows])
        doc.update(kw)
        adj.recalculate(doc)
        return doc

    def test_write_off_receivable_expense_and_settlement_decrease(self):
        doc = self.doc("write_off_receivable", [dict(ledger_kind="customer", contract="C-CUST", settlement_type="debt",
            settlement_amount=200, amount=200)])
        mv = adj.make_movements(doc)
        self.assertEqual(mv[adj.CUSTOMER][0]["amount"], -200.0)
        self.assertEqual(mv[adj.INCOME], [dict(organization="ORG", department=None, business_line="BL",
            income_expense_item="IEI", expense=200.0, direction="expense")])

    def test_write_off_receivable_from_reserve_writes_the_expense(self):
        # T-2842: the management plan has no reserve, the loss is an expense of the month of the write-off (as УП-КБ-1)
        doc = self.doc("write_off_receivable", [dict(ledger_kind="customer", contract="C-CUST", settlement_type="debt",
            settlement_amount=200, amount=200)], reserve_created=1)
        self.assertEqual(adj.make_movements(doc)[adj.INCOME][0]["expense"], 200.0)

    def test_write_off_payable_income(self):
        doc = self.doc("write_off_payable", [dict(ledger_kind="supplier", contract="C-SUP", settlement_type="debt",
            settlement_amount=80, amount=80)])
        mv = adj.make_movements(doc)
        self.assertEqual(mv[adj.SUPPLIER][0]["direction"], "expense")
        self.assertEqual(mv[adj.INCOME][0]["income"], 80.0)

    def test_manual_net_by_sign(self):
        # receivable +100 (income) and payable +60 (expense) → net income 40; document amount = +160
        doc = self.doc("manual", [
            dict(ledger_kind="customer", contract="C-CUST", settlement_type="debt", adjustment_direction="increase",
                settlement_amount=100, amount=100),
            dict(ledger_kind="supplier", contract="C-SUP", settlement_type="debt", adjustment_direction="increase",
                settlement_amount=60, amount=60)])
        mv = adj.make_movements(doc)
        self.assertEqual(doc.document_amount, 160.0)
        self.assertEqual([r["direction"] for r in mv[adj.CUSTOMER] + mv[adj.SUPPLIER]], ["receipt", "receipt"])
        self.assertEqual(mv[adj.INCOME][0]["income"], 40.0)
