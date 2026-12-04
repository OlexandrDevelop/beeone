# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-052: the readers of the register «Ledger Entry» — turnover, balance, entries, corr_turnover, entry_balances.

Source of truth: docs/бухоблік/регістр-бухгалтерський.md (sections: Типові запити; Призначення — усе читання функціями
``accounting_query``), the platform ``frappe.beeone.accounting_query``.

The docs and the specification do not name the shape of the results, so the tests fix this contract (see the handoff):
- the arguments are the organization name, the account codes (``Ledger Account`` names), dates (``str`` or ``date``); the
  period ``date_from … date_to`` and ``on_date`` are inclusive days; ``levels`` are 1-based subconto slots (≤ 3);
- ``turnover`` and ``balance`` return a list of dicts; a row has ``account``, ``levels`` (values of the asked slots, in order),
  ``currency`` ("" unless ``currency=True``); ``turnover`` adds ``debit``, ``credit``, ``qty_debit``, ``qty_credit``,
  ``currency_debit``, ``currency_credit``; ``balance`` adds ``amount`` (debit minus credit), ``quantity``, ``currency_amount``;
- ``entries`` returns a list of dicts of Ledger Entry rows (ordered by date and name), at most ``limit``;
- ``corr_turnover`` returns a list of dicts ``account``, ``corr_account``, ``debit``, ``credit``;
- ``entry_balances`` returns a list of dicts ``account``, ``subs`` (3 values), ``types`` (3 kinds), ``currency``, ``debit``,
  ``credit`` (the expanded balance: the side of every row is its own), ``amount`` (debit minus credit), ``currency_amount``.

Where the task text differs from the docs / the shared stack (listed in the handoff):
- the task text uses the accounts 301, 702, 361, 902, 281, 282, 302: the tests create their own accounts with unique codes
  (fixed codes are not idempotent on the shared stack);
- the functions are internal readers of the register: the docs name no role actions for them, so no role is asserted.
"""

import importlib
import inspect

import frappe

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.ledger import make_ledger_account, make_ledger_entry, make_subconto_kind


def q():
    try:
        return importlib.import_module("beeone_app.ledger.queries")
    except ImportError:
        raise AssertionError("module beeone_app.ledger.queries does not exist") from None


def fn(name):
    try:
        return getattr(q(), name)
    except AttributeError:
        raise AssertionError(f"beeone_app.ledger.queries.{name} does not exist") from None


class TestLedgerQueryLayer(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name
        self.dr = make_ledger_account().name
        self.cr = make_ledger_account().name

    def post(self, amount, date, dr=None, cr=None, org=None, **values):
        return make_ledger_entry(
            account_dr=dr or self.dr, account_cr=cr or self.cr, amount=amount, organization=org or self.org,
            posting_date=date, **values,
        )

    def one(self, rows, **expect):
        self.assertEqual(len(rows), 1, rows)
        for key, value in expect.items():
            self.assertEqual(rows[0][key], value, key)
        return rows[0]

    # -- signatures ----------------------------------------------------------------------------------------------------

    def test_signatures(self):
        expected = {
            "turnover": ["organization", "accounts", "date_from", "date_to", "levels", "currency"],
            "balance": ["organization", "accounts", "on_date", "levels"],
            "entries": ["organization", "account", "date_from", "date_to", "limit"],
            "corr_turnover": ["organization", "account", "date_from", "date_to"],
            "entry_balances": ["organization", "accounts", "on_date"],
        }
        for name, params in expected.items():
            self.assertEqual(list(inspect.signature(fn(name)).parameters), params, name)
        self.assertEqual(inspect.signature(fn("turnover")).parameters["levels"].default, ())
        self.assertIs(inspect.signature(fn("turnover")).parameters["currency"].default, False)

    # -- turnover and balance ------------------------------------------------------------------------------------------

    def test_turnover_full_months(self):
        self.post(1000, "2026-03-05")
        self.post(500, "2026-03-20")
        row = self.one(fn("turnover")(self.org, [self.dr], "2026-03-01", "2026-03-31"), account=self.dr, levels=())
        self.assertEqual((row["debit"], row["credit"]), (1500, 0))
        row = self.one(fn("turnover")(self.org, [self.cr], "2026-03-01", "2026-03-31"), account=self.cr)
        self.assertEqual((row["debit"], row["credit"]), (0, 1500))

    def test_turnover_partial_month_uses_entries(self):
        for amount, date in ((100, "2026-03-09"), (200, "2026-03-10"), (400, "2026-03-20"), (800, "2026-03-21")):
            self.post(amount, date)
        row = self.one(fn("turnover")(self.org, [self.dr], "2026-03-10", "2026-03-20"))
        self.assertEqual(row["debit"], 600)

    def test_turnover_period_spanning_months_equals_direct_sum(self):
        days = ("2026-02-27", "2026-03-01", "2026-03-31", "2026-04-01", "2026-04-15", "2026-05-02")
        for i, date in enumerate(days, 1):
            self.post(i * 10, date)
        cases = [
            ("2026-02-28", "2026-04-15"),
            ("2026-03-01", "2026-04-30"),
            ("2026-03-02", "2026-05-01"),
            ("2026-01-01", "2026-12-31"),
        ]
        for date_from, date_to in cases:
            direct = sum(
                i * 10 for i, date in enumerate(days, 1) if date_from <= date <= date_to
            )
            rows = fn("turnover")(self.org, [self.dr], date_from, date_to)
            self.assertEqual(sum(r["debit"] for r in rows), direct, (date_from, date_to))

    def test_turnover_reads_totals_for_whole_months(self):
        # a whole month is read from the totals, so a deleted entry row does not change it (the rule of the speed)
        entry = self.post(700, "2026-03-10")
        frappe.db.delete("Ledger Entry", {"name": entry.name})
        row = self.one(fn("turnover")(self.org, [self.dr], "2026-03-01", "2026-03-31"))
        self.assertEqual(row["debit"], 700)
        # the edge days are read from the entries: the deleted row is gone
        self.assertEqual(fn("turnover")(self.org, [self.dr], "2026-03-10", "2026-03-10"), [])

    def test_balance_on_date(self):
        self.post(1000, "2026-03-05")
        self.post(500, "2026-03-10")
        self.post(300, "2026-03-12", dr=self.cr, cr=self.dr)
        self.post(9000, "2026-03-16")
        row = self.one(fn("balance")(self.org, [self.dr], "2026-03-15"), account=self.dr)
        self.assertEqual(row["amount"], 1500 - 300)
        # the end of the day is included
        row = self.one(fn("balance")(self.org, [self.dr], "2026-03-16"))
        self.assertEqual(row["amount"], 1200 + 9000)

    def test_balance_before_any_entry(self):
        self.post(1000, "2026-03-05")
        rows = fn("balance")(self.org, [self.dr], "2026-03-04")
        self.assertEqual([r["amount"] for r in rows], [])

    def test_turnover_by_subconto_level(self):
        kind = make_subconto_kind(reference_doctype="Organization").name
        account = make_ledger_account(subconto=[kind]).name
        first, second = make_organization().name, make_organization().name
        self.post(100, "2026-03-05", dr=account, subconto_dr_1=first)
        self.post(60, "2026-03-06", dr=account, subconto_dr_1=first)
        self.post(250, "2026-03-07", dr=account, subconto_dr_1=second)
        rows = fn("turnover")(self.org, [account], "2026-03-01", "2026-03-31", levels=(1,))
        self.assertEqual(len(rows), 2, rows)
        by_value = {r["levels"][0]: r for r in rows}
        self.assertEqual(set(by_value), {first, second})
        self.assertEqual(by_value[first]["debit"], 160)
        self.assertEqual(by_value[second]["debit"], 250)
        # without levels the rows are folded into one
        self.one(fn("turnover")(self.org, [account], "2026-03-01", "2026-03-31"), debit=410)
        # the same for the edge days (read from the entries)
        rows = fn("turnover")(self.org, [account], "2026-03-06", "2026-03-07", levels=(1,))
        self.assertEqual({r["levels"][0]: r["debit"] for r in rows}, {first: 60, second: 250})

    def test_balance_by_subconto_level(self):
        kind = make_subconto_kind(reference_doctype="Organization").name
        account = make_ledger_account(subconto=[kind]).name
        first, second = make_organization().name, make_organization().name
        self.post(100, "2026-03-05", dr=account, subconto_dr_1=first)
        self.post(30, "2026-03-06", cr=account, subconto_cr_1=first)
        self.post(250, "2026-03-07", dr=account, subconto_dr_1=second)
        rows = fn("balance")(self.org, [account], "2026-03-31", levels=(1,))
        self.assertEqual({r["levels"][0]: r["amount"] for r in rows}, {first: 70, second: 250})

    def test_quantity_in_turnover(self):
        stock = make_ledger_account(quantity_accounting=1).name
        self.post(1000, "2026-03-05", dr=stock, qty_dr=5)
        self.post(400, "2026-03-06", cr=stock, qty_cr=2)
        row = self.one(fn("turnover")(self.org, [stock], "2026-03-01", "2026-03-31"))
        self.assertEqual((row["qty_debit"], row["qty_credit"]), (5, 2))
        self.assertEqual((row["debit"], row["credit"]), (1000, 400))
        row = self.one(fn("turnover")(self.org, [stock], "2026-03-06", "2026-03-06"))
        self.assertEqual((row["qty_debit"], row["qty_credit"]), (0, 2))
        self.assertEqual(self.one(fn("balance")(self.org, [stock], "2026-03-31"))["quantity"], 3)

    def test_currency_turnover(self):
        currency_account = make_ledger_account(currency_accounting=1).name
        self.post(4000, "2026-03-05", dr=currency_account, currency_dr="USD", currency_amount_dr=100)
        self.post(2000, "2026-03-06", cr=currency_account, currency_cr="USD", currency_amount_cr=50)
        row = self.one(
            fn("turnover")(self.org, [currency_account], "2026-03-01", "2026-03-31", currency=True), currency="USD"
        )
        self.assertEqual((row["currency_debit"], row["currency_credit"]), (100, 50))
        self.assertEqual((row["debit"], row["credit"]), (4000, 2000))
        # without the currency cut the row has no currency
        row = self.one(fn("turnover")(self.org, [currency_account], "2026-03-01", "2026-03-31"), currency="")
        self.assertEqual(row["debit"], 4000)

    def test_other_organization_excluded(self):
        other = make_organization().name
        self.post(1000, "2026-03-05")
        self.post(7000, "2026-03-06", org=other)
        self.one(fn("turnover")(self.org, [self.dr], "2026-03-01", "2026-03-31"), debit=1000)
        self.assertEqual(fn("turnover")(self.org, [self.dr], "2026-03-06", "2026-03-06"), [])
        self.one(fn("balance")(self.org, [self.dr], "2026-03-31"), amount=1000)
        self.assertEqual(len(fn("entries")(self.org, self.dr, "2026-03-01", "2026-03-31", 10)), 1)
        self.assertEqual([r["debit"] for r in fn("turnover")(other, [self.dr], "2026-03-01", "2026-03-31")], [7000])
        self.assertEqual([r["amount"] for r in fn("entry_balances")(other, [self.dr], "2026-03-31")], [7000])
        self.assertEqual([r["corr_account"] for r in fn("corr_turnover")(self.org, self.dr, "2026-03-01", "2026-03-31")], [self.cr])

    # -- entries, correspondence, expanded balances --------------------------------------------------------------------

    def test_entries_limit(self):
        for day in (3, 4, 5):
            self.post(10 * day, f"2026-03-0{day}")
        rows = fn("entries")(self.org, self.dr, "2026-03-01", "2026-03-31", limit=2)
        self.assertEqual(len(rows), 2)
        self.assertEqual([r["amount"] for r in rows], [30, 40])
        self.assertEqual(rows[0]["account_dr"], self.dr)
        self.assertEqual(len(fn("entries")(self.org, self.dr, "2026-03-01", "2026-03-31", limit=10)), 3)

    def test_entries_both_sides_and_period(self):
        self.post(10, "2026-03-03")
        self.post(20, "2026-03-04", dr=self.cr, cr=self.dr)
        self.post(30, "2026-04-04")
        rows = fn("entries")(self.org, self.dr, "2026-03-01", "2026-03-31", limit=10)
        self.assertEqual([r["amount"] for r in rows], [10, 20])

    def test_corr_turnover(self):
        expense = make_ledger_account().name
        first, second = make_ledger_account().name, make_ledger_account().name
        self.post(800, "2026-03-05", dr=expense, cr=first)
        self.post(200, "2026-03-06", dr=expense, cr=second)
        self.post(50, "2026-04-06", dr=expense, cr=second)
        rows = fn("corr_turnover")(self.org, expense, "2026-03-01", "2026-03-31")
        self.assertEqual({r["corr_account"]: (r["debit"], r["credit"]) for r in rows}, {first: (800, 0), second: (200, 0)})
        self.assertTrue(all(r["account"] == expense for r in rows))
        rows = fn("corr_turnover")(self.org, first, "2026-03-01", "2026-03-31")
        self.assertEqual({r["corr_account"]: (r["debit"], r["credit"]) for r in rows}, {expense: (0, 800)})

    def test_entry_balances_expanded_saldo(self):
        kind = make_subconto_kind(reference_doctype="Organization").name
        account = make_ledger_account(subconto=[kind]).name
        first, second = make_organization().name, make_organization().name
        self.post(100, "2026-03-05", dr=account, subconto_dr_1=first, subconto_dr_kind_1=kind)
        self.post(40, "2026-03-06", cr=account, subconto_cr_1=second, subconto_cr_kind_1=kind)
        rows = fn("entry_balances")(self.org, [account], "2026-03-31")
        self.assertEqual(len(rows), 2, rows)
        by_sub = {r["subs"][0]: r for r in rows}
        self.assertEqual((by_sub[first]["debit"], by_sub[first]["credit"]), (100, 0))
        self.assertEqual((by_sub[second]["debit"], by_sub[second]["credit"]), (0, 40))
        self.assertEqual(sum(r["debit"] for r in rows), 100)
        self.assertEqual(sum(r["credit"] for r in rows), 40)
        self.assertEqual(sum(r["amount"] for r in rows), 60)
        self.assertTrue(all(r["account"] == account and len(r["subs"]) == 3 for r in rows))
        # the date limits the balance
        rows = fn("entry_balances")(self.org, [account], "2026-03-05")
        self.assertEqual([(r["subs"][0], r["debit"], r["credit"]) for r in rows], [(first, 100, 0)])

    # -- no SQL around accounting_query --------------------------------------------------------------------------------

    def test_reads_through_accounting_query(self):
        from unittest import mock

        from frappe.beeone import accounting_query

        self.post(1000, "2026-03-05")
        calls = {
            "turnover": (self.org, [self.dr], "2026-03-01", "2026-03-31"),
            "balance": (self.org, [self.dr], "2026-03-31"),
            "entries": (self.org, self.dr, "2026-03-01", "2026-03-31", 5),
            "corr_turnover": (self.org, self.dr, "2026-03-01", "2026-03-31"),
            "entry_balances": (self.org, [self.dr], "2026-03-31"),
        }
        platform_names = {
            "turnover": "acc_turnover", "balance": "acc_balance", "entries": "acc_entries",
            "corr_turnover": "acc_corr_turnover", "entry_balances": "acc_entry_balances",
        }
        for name, args in calls.items():
            target = platform_names[name]
            real = getattr(accounting_query, target)
            with mock.patch.object(accounting_query, target, wraps=real) as spy:
                fn(name)(*args)
            self.assertTrue(spy.called, f"{name} does not call accounting_query.{target}")
            self.assertEqual(spy.call_args[0][0], "Ledger Entry", name)

    def test_no_direct_sql_on_ledger_entry(self):
        import re

        source = inspect.getsource(q())
        self.assertNotRegex(source, r"(?i)\bfrappe\.db\.sql\b|\bfrappe\.qb\b|tabLedger Entry|\bdb\.sql\b")
        self.assertIsNone(re.search(r"frappe\.get_all\(\s*[\"']Ledger Entry", source))
