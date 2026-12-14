# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2857: a Debt Offset whose sides differ (documents moved from 1С) gets its management entries: the difference is the
exchange difference (docs/взаєморозрахунки/взаємозалік.md А1, docs/фінанси/регістр-управлінський.md УП-ВЗЛ-1)."""

import importlib
from collections import defaultdict
from pathlib import Path

import frappe
from frappe.utils import flt

from beeone_app.tests.base import BeeOneTestCase

APP = Path(__file__).resolve().parents[2]
PATCH = "t2857_debt_offset_exchange_difference"


def _balances(organization):
    entries, totals = defaultdict(float), defaultdict(float)
    for row in frappe.get_all("Management Entry", filters={"organization": organization},
            fields=["debit_account", "credit_account", "amount"]):
        entries[row.debit_account] += flt(row.amount)
        entries[row.credit_account] -= flt(row.amount)
    for row in frappe.get_all("Management Totals", filters={"organization": organization},
            fields=["account", "debit", "credit"]):
        totals[row.account] += flt(row.debit) - flt(row.credit)
    return ({k: round(v, 2) for k, v in entries.items() if round(v, 2)},
        {k: round(v, 2) for k, v in totals.items() if round(v, 2)})


def _entries(name):
    return frappe.get_all("Management Entry", filters={"registrar_type": "Debt Offset", "registrar": name},
        fields=["debit_account", "credit_account", "amount", "content"], order_by="creation asc")


class TestT2857DebtOffsetExchangeDifference(BeeOneTestCase):
    def _posted_with_diff(self, supplier_amount, customer_amount):
        """A posted offset whose settlement movements are changed to the amounts of the two sides (as in the 1С documents)."""
        from frappe.beeone.registers.record_set import RecordSet, register_write

        from beeone_app.tests.factories.settlements import make_debt_offset

        from beeone_app.tests.factories.settlements import make_customer_settlements_row, make_supplier_settlements_row

        doc = make_debt_offset()
        for make_row, table in ((make_customer_settlements_row, "customer_debts"), (make_supplier_settlements_row, "supplier_debts")):
            make_row(doc.counterparty, doc.get(table)[0].contract, 500, posting_date="2026-01-10")
        doc.submit()
        for register, amount in (("Customer Settlements", customer_amount), ("Supplier Settlements", supplier_amount)):
            table = f"tab{register}"
            frappe.db.sql(f'update "{table}" set amount = %s where registrar_type = %s and registrar = %s',
                (-amount, "Debt Offset", doc.name))
        with register_write():
            RecordSet("Management Entry", "Debt Offset", doc.name).replace([])
        frappe.db.sql('delete from "tabIncome Expense" where registrar_type = %s and registrar = %s', ("Debt Offset", doc.name))
        return doc

    def test_patch_is_last(self):
        lines = [x.strip() for x in (APP / "patches.txt").read_text().splitlines() if x.strip()]
        self.assertEqual(lines[-1], f"beeone_app.patches.{PATCH}")

    def test_supplier_side_larger_is_exchange_gain(self):
        doc = self._posted_with_diff(supplier_amount=130, customer_amount=100)
        self.assertEqual(_entries(doc.name), [])
        importlib.import_module(f"beeone_app.patches.{PATCH}").execute()
        rows = _entries(doc.name)
        self.assertEqual(sorted((r.debit_account, r.credit_account, flt(r.amount)) for r in rows),
            [("31.1", "30.1", 100.0), ("31.1", "60", 30.0)])
        self.assertEqual(sum(flt(r.amount) for r in rows if r.credit_account == "60"), 30.0)
        self.assertEqual(sum(flt(r.amount) for r in rows if r.credit_account == "30.1"), 100.0)
        income = frappe.get_all("Income Expense", filters={"registrar_type": "Debt Offset", "registrar": doc.name},
            fields=["income", "expense"])
        self.assertEqual([(flt(r.income), flt(r.expense)) for r in income], [(30.0, 0.0)])
        entries, totals = _balances(doc.organization)
        self.assertEqual(entries, totals)
        # a repeated run changes nothing
        importlib.import_module(f"beeone_app.patches.{PATCH}").execute()
        self.assertEqual(len(_entries(doc.name)), len(rows))
        self.assertEqual(_balances(doc.organization), (entries, totals))

    def test_customer_side_larger_is_exchange_loss(self):
        doc = self._posted_with_diff(supplier_amount=100, customer_amount=160.5)
        importlib.import_module(f"beeone_app.patches.{PATCH}").execute()
        rows = _entries(doc.name)
        self.assertEqual(sum(flt(r.amount) for r in rows if r.debit_account == "70"), 60.5)
        income = frappe.get_all("Income Expense", filters={"registrar_type": "Debt Offset", "registrar": doc.name},
            fields=["income", "expense"])
        self.assertEqual([(flt(r.income), flt(r.expense)) for r in income], [(0.0, 60.5)])
        entries, totals = _balances(doc.organization)
        self.assertEqual(entries, totals)
