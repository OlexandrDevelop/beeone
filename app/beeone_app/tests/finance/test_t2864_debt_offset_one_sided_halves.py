# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2864: the halves of a Debt Offset split by the loader of 1С (one table of debts each) are posted through the auxiliary
account 00, not as an exchange difference; the exchange difference stays for a foreign-currency document, the difference
of the accounting currency is an error (docs/взаєморозрахунки/взаємозалік.md А1, docs/фінанси/регістр-управлінський.md)."""

import importlib
from collections import defaultdict
from pathlib import Path

import frappe
from frappe.utils import flt

from beeone_app.tests.base import BeeOneTestCase

APP = Path(__file__).resolve().parents[2]
PATCH = "t2864_debt_offset_one_sided_via_auxiliary"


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
        fields=["debit_account", "credit_account", "amount"], order_by="creation asc")


def _income_expense(name):
    return frappe.get_all("Income Expense", filters={"registrar_type": "Debt Offset", "registrar": name}, fields=["name"])


def _with_debts(doc):
    """The debts of both sides that the rows of the offset settle."""
    from beeone_app.tests.factories.settlements import make_customer_settlements_row, make_supplier_settlements_row

    for make_row, table in ((make_customer_settlements_row, "customer_debts"), (make_supplier_settlements_row, "supplier_debts")):
        make_row(doc.counterparty, doc.get(table)[0].contract, 500, posting_date="2026-01-10")
    return doc


def _run_patch():
    importlib.import_module(f"beeone_app.patches.{PATCH}").execute()


class TestT2864DebtOffsetOneSidedHalves(BeeOneTestCase):
    def _half(self, keep, amount=100.0, organization=None):
        """A posted offset reduced to one table (as a half of the document of 1С): the movements of the other side and
        the management entries are removed, the patch then posts it."""
        from frappe.beeone.registers.record_set import RecordSet, register_write

        from beeone_app.tests.factories.settlements import make_debt_offset

        doc = _with_debts(make_debt_offset(**({"organization": organization} if organization else {})))
        doc.submit()
        drop = "Supplier Settlements" if keep == "customer" else "Customer Settlements"
        frappe.db.sql(f'delete from "tab{drop}" where registrar_type = %s and registrar = %s', ("Debt Offset", doc.name))
        kept = "Customer Settlements" if keep == "customer" else "Supplier Settlements"
        frappe.db.sql(f'update "tab{kept}" set amount = %s where registrar_type = %s and registrar = %s',
            (-amount, "Debt Offset", doc.name))
        with register_write():
            RecordSet("Management Entry", "Debt Offset", doc.name).replace([])
        frappe.db.sql('delete from "tabIncome Expense" where registrar_type = %s and registrar = %s', ("Debt Offset", doc.name))
        return doc

    def test_patch_is_last(self):
        lines = [x.strip() for x in (APP / "patches.txt").read_text().splitlines() if x.strip()]
        self.assertEqual(lines[-1], f"beeone_app.patches.{PATCH}")

    def test_pair_of_halves_closes_00(self):
        from beeone_app.tests.factories.company import make_organization

        organization = make_organization().name
        supplier_half = self._half("supplier", 250.5, organization)
        customer_half = self._half("customer", 250.5, organization)
        _run_patch()
        self.assertEqual([(r.debit_account, r.credit_account, flt(r.amount)) for r in _entries(supplier_half.name)],
            [("31.1", "00", 250.5)])
        self.assertEqual([(r.debit_account, r.credit_account, flt(r.amount)) for r in _entries(customer_half.name)],
            [("00", "30.1", 250.5)])
        entries, totals = _balances(organization)
        self.assertNotIn("00", entries)
        self.assertNotIn("60", entries)
        self.assertNotIn("70", entries)
        self.assertEqual(entries, totals)
        for doc in (supplier_half, customer_half):
            self.assertEqual(_income_expense(doc.name), [])
        # a repeated run changes nothing
        _run_patch()
        self.assertEqual(len(_entries(supplier_half.name)), 1)
        self.assertEqual(_balances(organization), (entries, totals))

    def test_patch_replaces_exchange_entries_of_t2857(self):
        from frappe.beeone.registers import posting
        from frappe.beeone.registers.record_set import RecordSet, register_write

        doc = self._half("supplier", 100)
        entry = {"organization": doc.organization, "debit_account": "31.1", "credit_account": "60", "amount": 100,
            "content": "УП-ВЗЛ-1 Залік зустрічних вимог (курсова різниця)"}
        with register_write():
            RecordSet("Management Entry", "Debt Offset", doc.name, posting.document_moment(doc)).replace([entry])
        _run_patch()
        self.assertEqual([(r.debit_account, r.credit_account) for r in _entries(doc.name)], [("31.1", "00")])
        entries, totals = _balances(doc.organization)
        self.assertEqual(entries, totals)

    def test_accounting_currency_two_sided_difference_is_an_error(self):
        from beeone_app.tests.factories.settlements import make_debt_offset

        doc = _with_debts(make_debt_offset())
        doc.supplier_debts[0].settlement_amount = 130
        doc.supplier_debts[0].amount = 130
        with self.assertRaises(frappe.ValidationError):
            doc.submit()
