# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2557: the subaccounts of the second order as in 1C.

- the chart has 1121, 3721/3722, 6411…6416, 6431…6435, 6441…6443, 6851…6857, 731…733; their parents are groups;
- a posting rule that names a group writes the subaccount: 641 by the tax kind, 372/685 by the currency, 643 → 6432;
- a reader that asks a group alone gets the sums of its subaccounts under the group's code; asked together with the
  subaccounts (a trial balance) every account keeps its own.
"""

import frappe

from beeone_app.ledger import queries
from beeone_app.ledger.install import install_accounts_class56, install_tax_kinds
from beeone_app.ledger.subaccounts import posting_account, resolve_entry
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.ledger import make_ledger_account, make_ledger_entry


class TestT2557Subaccounts(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        install_accounts_class56()
        install_tax_kinds()

    def test_chart(self):
        for code, parent in (("1121", "112"), ("3721", "372"), ("3722", "372"), ("6412", "641"), ("6432", "643"),
                             ("6442", "644"), ("6851", "685"), ("732", "73"), ("221", "22")):
            self.assertEqual(frappe.db.get_value("Ledger Account", code, "parent_account"), parent, code)
            self.assertEqual(int(frappe.db.get_value("Ledger Account", parent, "is_group")), 1, parent)
        self.assertEqual(int(frappe.db.get_value("Ledger Account", "3722", "currency_accounting")), 1)
        self.assertEqual(int(frappe.db.get_value("Ledger Account", "3721", "currency_accounting")), 0)
        kinds = lambda code: frappe.get_all("Ledger Account Subconto", {"parent": code}, pluck="subconto_kind", order_by="idx")
        self.assertEqual(kinds("6432"), kinds("643"))
        self.assertEqual(frappe.db.get_value("Tax Kind", "vat", "account"), "6412")
        self.assertEqual(frappe.db.get_value("Tax Kind", "pit", "account"), "6411")

    def test_posting_account(self):
        self.assertEqual(posting_account("641", tax_kind="vat"), "6412")
        self.assertEqual(posting_account("641", tax_kind="pit"), "6411")
        self.assertEqual(posting_account("641"), "6415")
        self.assertEqual(posting_account("643"), "6432")
        self.assertEqual(posting_account("644"), "6442")
        self.assertEqual(posting_account("372"), "3721")
        self.assertEqual(posting_account("372", "USD"), "3722")
        self.assertEqual(posting_account("685", "EUR"), "6852")
        self.assertEqual(posting_account("152"), "1521")
        self.assertEqual(posting_account("281"), "281")
        entry = resolve_entry({"account_dr": "643", "account_cr": "641", "subconto_cr": {"tax_kind": "vat"}})
        self.assertEqual((entry["account_dr"], entry["account_cr"]), ("6432", "6412"))

    def test_group_reads_subaccounts(self):
        org = make_organization().name
        group = make_ledger_account(account_kind="active")
        sub_1 = make_ledger_account(code=group.name + "1", parent_account=group.name)
        sub_2 = make_ledger_account(code=group.name + "2", parent_account=group.name)
        other = make_ledger_account()
        make_ledger_entry(account_dr=sub_1.name, account_cr=other.name, amount=100, organization=org, posting_date="2026-03-05")
        make_ledger_entry(account_dr=sub_2.name, account_cr=other.name, amount=30, organization=org, posting_date="2026-03-06")

        rows = queries.turnover(org, [group.name], "2026-03-01", "2026-03-31")
        self.assertEqual([(r["account"], r["debit"]) for r in rows], [(group.name, 130)])
        rows = queries.balance(org, [group.name], "2026-03-31")
        self.assertEqual([(r["account"], r["amount"]) for r in rows], [(group.name, 130)])
        rows = queries.turnover(org, [group.name, sub_1.name, sub_2.name], "2026-03-01", "2026-03-31")
        self.assertEqual(sorted((r["account"], r["debit"]) for r in rows), [(sub_1.name, 100), (sub_2.name, 30)])
        self.assertEqual(len(queries.entries(org, group.name, "2026-03-01", "2026-03-31", 10)), 2)
        rows = queries.corr_turnover(org, group.name, "2026-03-01", "2026-03-31")
        self.assertEqual([(r["account"], r["corr_account"], r["debit"]) for r in rows], [(group.name, other.name, 130)])
        rows = queries.entry_balances(org, [group.name], "2026-03-31")
        self.assertEqual(sum(r["amount"] for r in rows), 130)
        self.assertEqual({r["account"] for r in rows}, {group.name})
