# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2832 (аудит 2026-12-11): the posting engine — kopeck rounding, required subconto, currency entries without hryvnia;
special wear — the off-balance 029 of the whole cost and its credit at the return and the writeoff.

Source of truth: docs/бухоблік/регістр-бухгалтерський.md («Хто пише»), docs/бухоблік/план-рахунків.md («Обов'язкові субконто»),
docs/бухоблік/проводки-документів.md (СО-1…СО-6), docs/майно/передача-спецодягу-в-експлуатацію.md.
"""

from decimal import Decimal

import frappe
from frappe import _

from beeone_app.ledger.data.required_subconto import is_required
from beeone_app.ledger.entry_writer import write_entries
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.ledger import (
    make_ledger_account,
    make_ledger_operation,
    make_ledger_policy,
    make_subconto_kind,
)
from beeone_app.tests.ledger.test_t2267_posting_special_wear import SpecialWearCase
from beeone_app.tests.ledger.t2267_harness import entries

ENTRY = "Ledger Entry"


class TestEngine(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name
        make_ledger_policy(organization=self.org)
        self.doc = make_ledger_operation(organization=self.org, posting_date="2026-01-15")
        self.dr = make_ledger_account().name
        self.cr = make_ledger_account().name

    def rows(self):
        return frappe.get_all(
            ENTRY, filters={"registrar_type": self.doc.doctype, "registrar": self.doc.name},
            fields=["amount", "account_dr", "account_cr", "currency_dr", "currency_amount_dr", "currency_amount_cr"],
            order_by="line_no",
        )

    def entry(self, **values):
        return {"account_dr": self.dr, "account_cr": self.cr, "amount": 100, "content": "Продаж", **values}

    # AC1: kopecks, half up
    def test_amount_rounded_half_up_to_kopecks(self):
        write_entries(self.doc, [
            self.entry(amount=Decimal("10.005"), content="a"),
            self.entry(amount=Decimal("10.0049"), content="b"),
            self.entry(amount=Decimal("-10.005"), content="c"),
            self.entry(amount=1.2345, content="d"),
        ])
        self.assertEqual([Decimal(str(r.amount)) for r in self.rows()],
                         [Decimal("10.01"), Decimal("10.00"), Decimal("-10.01"), Decimal("1.23")])

    def test_collapsed_rows_are_rounded_after_the_sum(self):
        write_entries(self.doc, [self.entry(amount=Decimal("0.004")), self.entry(amount=Decimal("0.004"))])
        # 0.008 → 0.01: the sum is rounded, not the parts
        self.assertEqual([Decimal(str(r.amount)) for r in self.rows()], [Decimal("0.01")])

    def test_amount_below_a_kopeck_without_quantity_is_skipped(self):
        write_entries(self.doc, [self.entry(amount=Decimal("0.004"))])
        self.assertEqual(self.rows(), [])

    # AC2: required subconto
    def _required_account(self, required=1):
        kind = make_subconto_kind(reference_doctype="Organization").name
        return make_ledger_account(subconto=[(kind, required)]).name, kind

    def test_empty_required_subconto_is_refused(self):
        account, kind = self._required_account()
        with self.assertRaises(frappe.ValidationError) as ctx:
            write_entries(self.doc, [self.entry(account_dr=account, rule_code="Т-1")])
        message = str(ctx.exception)
        self.assertIn(_("Subaccount {0} of account {1} is required").format(kind, account), message)
        self.assertTrue(message.startswith("Не вдалося сформувати проводку") or "Failed to build" in message, message)
        self.assertEqual(self.rows(), [])

    def test_filled_required_subconto_is_written(self):
        account, kind = self._required_account()
        write_entries(self.doc, [self.entry(account_dr=account, subconto_dr={kind: self.org})])
        self.assertEqual(len(self.rows()), 1)

    def test_not_required_subconto_may_be_empty(self):
        account, _kind = self._required_account(required=0)
        write_entries(self.doc, [self.entry(account_dr=account)])
        self.assertEqual(len(self.rows()), 1)

    def test_manual_and_carried_over_entries_are_not_refused(self):
        account, _kind = self._required_account()
        write_entries(self.doc, [self.entry(account_dr=account, is_manual=1, rule_code="1С")])
        self.assertEqual(len(self.rows()), 1)

    def test_required_kinds_of_the_chart(self):
        self.assertEqual(is_required("361", "counterparty"), 1)
        self.assertEqual(is_required("631", "counterparty"), 1)
        self.assertEqual(is_required("3721", "counterparty"), 0)
        self.assertEqual(is_required("281", "item"), 1)
        self.assertEqual(is_required("281", "batch"), 0)
        self.assertEqual(is_required("661", "employee"), 1)
        self.assertEqual(is_required("311", "counterparty"), 0)

    def test_predefined_accounts_are_flagged(self):
        flagged = frappe.db.get_value(
            "Ledger Account Subconto", {"parent": "361", "subconto_kind": "counterparty"}, "is_required"
        )
        self.assertEqual(flagged, 1)
        self.assertEqual(frappe.db.get_value(
            "Ledger Account Subconto", {"parent": "361", "subconto_kind": "contract"}, "is_required"), 0)

    # AC3: currency entry without hryvnia
    def test_currency_amount_without_hryvnia_is_written_for_a_currency_account(self):
        currency = make_ledger_account(currency_accounting=1).name
        write_entries(self.doc, [self.entry(account_dr=currency, amount=0, currency_dr="USD", currency_amount_dr=50)])
        (row,) = self.rows()
        self.assertEqual((Decimal(str(row.amount)), row.currency_dr, row.currency_amount_dr), (Decimal("0"), "USD", 50))

    def test_currency_amount_without_hryvnia_on_a_plain_account_is_not_written_as_money(self):
        write_entries(self.doc, [self.entry(amount=0, currency_dr="USD", currency_amount_dr=50)]) if False else None
        with self.assertRaises(frappe.ValidationError):
            write_entries(self.doc, [self.entry(amount=0, currency_dr="USD", currency_amount_dr=50)])


class TestSpecialWear029(SpecialWearCase):
    def setUp(self):
        super().setUp()
        if not frappe.db.exists("Ledger Account", "029"):
            frappe.get_doc({
                "doctype": "Ledger Account", "code": "029", "account_name": "Малоцінні активи в експлуатації",
                "account_kind": "active", "off_balance": 1, "quantity_accounting": 1,
                "subconto": [{"subconto_kind": "item", "turnover_only": 0}],
            }).insert(ignore_permissions=True)

    def _issue(self, method, expensed):
        from beeone_app.tests.ledger.t2267_harness import make_doc

        return make_doc(
            "Special Wear Issue", self.payer, warehouse=self.warehouse, department=self.department, writeoff_method=method,
            income_expense_item=self.expense_item,
            items=[{"item": self.item, "quantity": 2, "cost": 1000, "expensed": expensed}],
        )

    def _on_029(self, result):
        return [e for e in result if "029" in (e.get("account_dr"), e.get("account_cr"))]

    def test_issue_debits_029_for_the_whole_cost_of_every_method(self):
        for method, expensed in (("at_once", 1000), ("half", 500), ("even", 0)):
            (row,) = self._on_029(entries(self._issue(method, expensed)))
            self.assertEqual((row["account_dr"], Decimal(str(row["amount"])), row["qty_dr"]), ("029", Decimal(1000), 2), method)
            self.assertIsNone(row.get("account_cr"))

    def test_return_credits_029_for_the_whole_cost(self):
        from beeone_app.tests.ledger.t2267_harness import make_doc

        for unexpensed in (600, 1000, 0):
            doc = make_doc("Special Wear Return", self.payer, warehouse=self.warehouse, department=self.department,
                           allocations=[self.allocation(1000, unexpensed)])
            (row,) = self._on_029(entries(doc))
            self.assertEqual((row["account_cr"], Decimal(str(row["amount"])), row["qty_cr"]), ("029", Decimal(1000), 2), unexpensed)
            self.assertIsNone(row.get("account_dr"))

    def test_writeoff_credits_029_for_the_whole_cost(self):
        from beeone_app.tests.ledger.t2267_harness import make_doc

        for unexpensed in (300, 0):
            doc = make_doc("Special Wear Writeoff", self.payer, department=self.department,
                           allocations=[self.allocation(1000, unexpensed)])
            (row,) = self._on_029(entries(doc))
            self.assertEqual((row["account_cr"], Decimal(str(row["amount"])), row["qty_cr"]), ("029", Decimal(1000), 2), unexpensed)
