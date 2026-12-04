# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-051: the only way to write the entries of the regulated ledger — ``write_entries(doc, entries)``.

Source of truth: docs/бухоблік/регістр-бухгалтерський.md (sections: Хто пише, Контроль), docs/05-платформа.md
(row 33, «Правила однієї проводки»), docs/бухоблік/проводки-документів.md (step 5 of the algorithm).

Contract used by the tests (the docs do not name the keys, so the writer takes them from the register):
- ``write_entries(doc, entries) -> None``; ``doc`` is the registrar (here a Ledger Operation), ``entries`` are dicts with the
  keys of Ledger Entry (``account_dr``, ``account_cr``, ``amount``, ``qty_dr``, ``qty_cr``, ``currency_dr``, ``currency_cr``,
  ``currency_amount_dr``, ``currency_amount_cr``, ``content``, ``rule_code``, ``is_manual``) and, as in
  ``normalize_accounting_entry``, ``subconto_dr`` / ``subconto_cr``: {kind: value} or {dynamic kind: (DocType, value)};
- the writer fills ``line_no``, ``posting_date``, ``posting_time`` of the document and ``subconto_{dr,cr}_{kind,doctype}_n``
  (and ``subconto_{dr,cr}_n``) in the order of the table «Субконто» of the account.

Where the task text differs from the docs / the shared stack (the differences are listed in the handoff):
- the task text uses the account codes 28, 702, 301, 302, 024, 361, 361-702: the tests create their own accounts with unique
  codes (the shared stack has no chart yet and fixed codes are not idempotent), the message text is asserted with those codes;
- the platform reasons are compared with ``_()`` of the platform text, not with a hard-coded language;
- «документ не проводиться» in a closed period is checked as a raised ValidationError of the writer with the platform text
  ``Cannot edit locked period`` (``check_period_lock``).
"""

import importlib

import frappe
from frappe import _

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.finance import make_period_lock
from beeone_app.tests.factories.ledger import (
    make_ledger_account,
    make_ledger_operation,
    make_ledger_policy,
    make_subconto_kind,
)

ENTRY = "Ledger Entry"
DOC_DATE = "2026-01-15"
FIELDS = [
    "name", "line_no", "organization", "posting_date", "posting_time", "account_dr", "account_cr", "amount",
    "qty_dr", "qty_cr", "currency_dr", "currency_cr", "currency_amount_dr", "currency_amount_cr", "content",
    "subconto_dr_1", "subconto_dr_kind_1", "subconto_dr_doctype_1", "subconto_dr_2", "subconto_dr_kind_2",
    "subconto_dr_doctype_2", "subconto_cr_1", "subconto_cr_kind_1", "subconto_cr_doctype_1",
]


def write_entries(doc, entries):
    try:
        writer = importlib.import_module("beeone_app.ledger.entry_writer").write_entries
    except (ImportError, AttributeError):
        raise AssertionError("write_entries(doc, entries) of beeone_app.ledger.entry_writer does not exist") from None
    return writer(doc, entries)


def prefix(dr, cr, content):
    return f"Не вдалося сформувати проводку {dr} — {cr} ({content}): "


class TestLedgerEntryValidation(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self._lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"
        self.org = make_organization().name
        make_ledger_policy(organization=self.org)
        self.doc = make_ledger_operation(organization=self.org, posting_date=DOC_DATE)
        self.plain_dr = make_ledger_account().name
        self.plain_cr = make_ledger_account().name

    def tearDown(self):
        frappe.local.lang = self._lang
        super().tearDown()

    def rows(self, doc=None):
        doc = doc or self.doc
        return frappe.get_all(
            ENTRY, filters={"registrar_type": doc.doctype, "registrar": doc.name}, fields=FIELDS, order_by="line_no"
        )

    def entry(self, **values):
        return {"account_dr": self.plain_dr, "account_cr": self.plain_cr, "amount": 100, "content": "Продаж", **values}

    def failure(self, entries):
        with self.assertRaises(frappe.ValidationError) as ctx:
            write_entries(self.doc, entries)
        return str(ctx.exception)

    def group(self):
        """A group account: «is_group» follows the presence of subaccounts (ledger_account.py validate)."""
        group = make_ledger_account().name
        make_ledger_account(group + "1", parent_account=group)
        return group

    def kind(self, dynamic=False):
        if dynamic:
            return make_subconto_kind(is_dynamic=1, allowed_doctypes="Organization").name
        return make_subconto_kind(reference_doctype="Organization").name

    # -- rules of normalize_accounting_entry -------------------------------------------------------------------------

    def test_group_account_rejected(self):
        group = self.group()
        entry = self.entry(account_dr=group, content="Продаж")
        message = self.failure([entry])
        self.assertTrue(message.startswith(prefix(group, self.plain_cr, "Продаж")), message)
        self.assertIn(_("Account {0} is a group and cannot be posted").format(group), message)
        self.assertEqual(self.rows(), [])

    def test_quantity_zeroed_on_non_quantity_account(self):
        write_entries(self.doc, [self.entry(qty_dr=3)])
        (row,) = self.rows()
        self.assertEqual(row.qty_dr, 0)

    def test_quantity_kept_on_quantity_account(self):
        quantity = make_ledger_account(quantity_accounting=1).name
        write_entries(self.doc, [self.entry(account_dr=quantity, qty_dr=3)])
        (row,) = self.rows()
        self.assertEqual(row.qty_dr, 3)

    def test_currency_kept_only_on_currency_account(self):
        currency = make_ledger_account(currency_accounting=1).name
        write_entries(
            self.doc,
            [
                self.entry(account_dr=currency, currency_dr="USD", currency_amount_dr=100, content="Валюта"),
                self.entry(currency_dr="USD", currency_amount_dr=100, content="Без валюти"),
            ],
        )
        with_currency, without = self.rows()
        self.assertEqual((with_currency.currency_dr, with_currency.currency_amount_dr), ("USD", 100))
        self.assertFalse(without.currency_dr)
        self.assertEqual(without.currency_amount_dr, 0)

    def test_subconto_not_defined_on_account(self):
        foreign = self.kind()
        message = self.failure([self.entry(subconto_dr={foreign: self.org})])
        self.assertTrue(message.startswith(prefix(self.plain_dr, self.plain_cr, "Продаж")), message)
        self.assertIn(_("Account {0} does not define subaccount {1}").format(self.plain_dr, foreign), message)
        self.assertEqual(self.rows(), [])

    def test_more_than_three_subconto(self):
        kinds = [self.kind() for _n in range(4)]
        account = make_ledger_account(subconto=kinds[:3]).name
        message = self.failure([self.entry(account_dr=account, subconto_dr={k: self.org for k in kinds})])
        self.assertTrue(message.startswith(prefix(account, self.plain_cr, "Продаж")), message)
        self.assertEqual(self.rows(), [])

    def test_dynamic_subconto_requires_pair(self):
        dynamic = self.kind(dynamic=True)
        account = make_ledger_account(subconto=[dynamic]).name
        message = self.failure([self.entry(account_dr=account, subconto_dr={dynamic: self.org})])
        self.assertTrue(message.startswith(prefix(account, self.plain_cr, "Продаж")), message)
        self.assertIn(_("Subaccount {0} requires a DocType and a value").format(dynamic), message)

    def test_subconto_kinds_and_types_filled_from_account(self):
        plain, dynamic = self.kind(), self.kind(dynamic=True)
        debit = make_ledger_account(subconto=[plain, dynamic]).name
        credit = make_ledger_account(subconto=[plain]).name
        write_entries(
            self.doc,
            [
                self.entry(
                    account_dr=debit,
                    account_cr=credit,
                    subconto_dr={dynamic: ("Organization", self.org), plain: self.org},
                    subconto_cr={plain: self.org},
                )
            ],
        )
        (row,) = self.rows()
        # the order of the columns is the order of the table «Субконто» of the account, not of the dict
        self.assertEqual((row.subconto_dr_kind_1, row.subconto_dr_doctype_1, row.subconto_dr_1), (plain, "Organization", self.org))
        self.assertEqual((row.subconto_dr_kind_2, row.subconto_dr_doctype_2, row.subconto_dr_2), (dynamic, "Organization", self.org))
        self.assertEqual((row.subconto_cr_kind_1, row.subconto_cr_doctype_1, row.subconto_cr_1), (plain, "Organization", self.org))

    def test_one_side_only_off_balance(self):
        off = make_ledger_account(off_balance=1).name
        write_entries(self.doc, [self.entry(account_dr=off, account_cr=None, content="Забалансова")])
        (row,) = self.rows()
        self.assertEqual(row.account_dr, off)
        self.assertFalse(row.account_cr)
        message = self.failure([self.entry(account_cr=None, content="Баланс")])
        self.assertTrue(message.startswith(prefix(self.plain_dr, "", "Баланс")) or message.startswith("Не вдалося сформувати проводку"), message)
        self.assertIn(_("A missing account side is allowed only for off-balance accounts"), message)
        self.assertEqual(self.rows(), [])

    def test_balance_with_off_balance_mix(self):
        off = make_ledger_account(off_balance=1).name
        message = self.failure([self.entry(account_cr=off)])
        self.assertTrue(message.startswith(prefix(self.plain_dr, off, "Продаж")), message)
        self.assertIn(_("Balance-sheet and off-balance accounts cannot be combined"), message)

    def test_zero_amount_and_qty_rejected_or_skipped(self):
        quantity = make_ledger_account(quantity_accounting=1).name
        write_entries(
            self.doc,
            [
                self.entry(amount=0, content="Порожня"),
                self.entry(account_dr=quantity, amount=0, qty_dr=5, content="Кількість"),
            ],
        )
        (row,) = self.rows()
        self.assertEqual((row.content, row.amount, row.qty_dr, row.line_no), ("Кількість", 0, 5, 1))

    def test_negative_amount_storno(self):
        write_entries(self.doc, [self.entry(amount=-50)])
        (row,) = self.rows()
        self.assertEqual(row.amount, -50)

    # -- writing the set ---------------------------------------------------------------------------------------------

    def test_identical_entries_collapsed(self):
        write_entries(self.doc, [self.entry(amount=100), self.entry(amount=250), self.entry(amount=7, content="Інша")])
        first, other = self.rows()
        self.assertEqual((first.amount, first.line_no), (350, 1))
        self.assertEqual((other.amount, other.line_no), (7, 2))

    def test_error_message_format(self):
        group = self.group()
        message = self.failure([self.entry(), self.entry(account_cr=group, content="Реалізація")])
        self.assertTrue(message.startswith(prefix(self.plain_dr, group, "Реалізація")), message)
        self.assertGreater(len(message), len(prefix(self.plain_dr, group, "Реалізація")))
        self.assertEqual(self.rows(), [])

    def test_period_lock_blocks(self):
        make_period_lock(organization=self.org, lock_date="2026-01-31")
        with self.assertRaises(frappe.ValidationError) as ctx:
            write_entries(self.doc, [self.entry()])
        self.assertIn(_("Cannot edit locked period"), str(ctx.exception))
        self.assertEqual(self.rows(), [])

    def test_period_after_lock_is_written(self):
        make_period_lock(organization=self.org, lock_date="2026-01-10")
        write_entries(self.doc, [self.entry()])
        self.assertEqual(len(self.rows()), 1)

    def test_org_without_ledger_clears_set(self):
        doc = make_ledger_operation(organization=self.org, posting_date="2026-03-10")
        write_entries(doc, [self.entry()])
        self.assertEqual(len(self.rows(doc)), 1)
        # the policy of the month of the document (a policy has one record per month) switches the ledger off
        # BUH-041 no longer lets a legal entity or a month with entries switch the ledger off: the record is earlier data
        policy = frappe.get_doc({"doctype": "Ledger Policy", "organization": self.org, "period": "2026-03-01", "ledger_enabled": 0,
                                 "statement_form": "small", "result_closing_period": "month"})
        policy.flags.ignore_validate = True
        policy.insert(ignore_permissions=True)
        frappe.local.ledger_policy_cache = {}
        self.assertIsNone(write_entries(doc, [self.entry()]))
        self.assertEqual(self.rows(doc), [])

    def test_org_never_in_ledger_writes_nothing(self):
        outsider = make_organization().name
        doc = make_ledger_operation(organization=outsider, posting_date=DOC_DATE)
        self.assertIsNone(write_entries(doc, [self.entry()]))
        self.assertEqual(self.rows(doc), [])

    def test_line_no_sequential(self):
        entries = [self.entry(content=f"Проводка {n}", amount=10 * n) for n in (1, 2, 3)]
        write_entries(self.doc, entries)
        rows = self.rows()
        self.assertEqual([r.line_no for r in rows], [1, 2, 3])
        self.assertEqual([r.content for r in rows], ["Проводка 1", "Проводка 2", "Проводка 3"])

    def test_header_taken_from_document(self):
        write_entries(self.doc, [self.entry()])
        (row,) = self.rows()
        self.assertEqual(str(row.posting_date), DOC_DATE)
        self.assertEqual(str(row.posting_time), "10:00:00")
        self.assertEqual(row.organization, self.org)

    def test_replace_on_repost(self):
        write_entries(self.doc, [self.entry(amount=1, content="A"), self.entry(amount=2, content="B")])
        self.assertEqual(len(self.rows()), 2)
        write_entries(self.doc, [self.entry(amount=3, content="C")])
        (row,) = self.rows()
        self.assertEqual((row.content, row.amount, row.line_no), ("C", 3, 1))
        other = make_ledger_operation(organization=self.org, posting_date=DOC_DATE)
        write_entries(other, [self.entry(amount=9)])
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(len(self.rows(other)), 1)
