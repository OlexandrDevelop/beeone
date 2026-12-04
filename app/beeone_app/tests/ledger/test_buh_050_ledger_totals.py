# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-050: DocType «Ledger Totals», the totals hook of the register «Ledger Entry», rebuild of the totals.

Source of truth: docs/бухоблік/регістр-бухгалтерський.md (sections: Структура — підсумки і відповідність для хука
``beeone_accounting_totals``; Підсумки та продуктивність), the platform ``frappe.beeone.accounting_totals``.

Where the task text differs from the docs / the shared stack (the differences are listed in the handoff):
- the task text uses the accounts 301, 702, 281 and the subconto «Статті руху»: the tests create their own accounts and
  subconto kinds with unique codes (fixed codes are not idempotent on the shared stack);
- the entries are written by ``make_ledger_entry`` (a RecordSet of the register) and by ``write_entries`` (BUH-051);
- the docs name no permissions of «Ledger Totals» (the platform writes it), so no role actions are asserted;
- the register record must have ``totals_doctype = "Ledger Totals"`` (docs: «Запис Register …»): chart.py is outside the
  write-set of the task, the developer must extend it (see the handoff).
"""

import importlib

import frappe
from frappe.beeone import accounting_totals
from frappe.beeone.registers.meta import get_register

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.ledger import (
    make_ledger_account,
    make_ledger_entry,
    make_ledger_operation,
    make_ledger_policy,
    make_subconto_kind,
)

TOTALS = "Ledger Totals"
ENTRY = "Ledger Entry"
COLUMNS = [
    "period", "organization", "account", "subconto_1", "subconto_2", "subconto_3", "currency", "debit", "credit",
    "qty_debit", "qty_credit", "currency_debit", "currency_credit",
]


def totals_module():
    try:
        return importlib.import_module("beeone_app.ledger.totals")
    except ImportError:
        raise AssertionError("module beeone_app.ledger.totals does not exist") from None


class TestLedgerTotals(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name
        self.dr = make_ledger_account().name
        self.cr = make_ledger_account().name

    def totals(self, account, **filters):
        self.assertTrue(frappe.db.exists("DocType", TOTALS), "DocType Ledger Totals does not exist")
        return frappe.get_all(
            TOTALS,
            filters={"organization": self.org, "account": account, **filters},
            fields=["name", *COLUMNS],
            order_by="period asc",
        )

    def all_totals(self):
        return sorted(
            (tuple(str(row[c]) for c in COLUMNS) for row in frappe.get_all(TOTALS, filters={"organization": self.org}, fields=COLUMNS))
        )

    def post(self, amount=1000, date="2026-03-10", **values):
        return make_ledger_entry(
            account_dr=values.pop("account_dr", self.dr),
            account_cr=values.pop("account_cr", self.cr),
            amount=amount,
            organization=self.org,
            posting_date=date,
            **values,
        )

    # -- structure -----------------------------------------------------------------------------------------------------

    def test_doctype_structure(self):
        self.assertTrue(frappe.db.exists("DocType", TOTALS), "DocType Ledger Totals does not exist")
        meta = frappe.get_meta(TOTALS)
        types = {
            "period": "Date", "organization": "Link", "account": "Link", "subconto_1": "Data", "subconto_2": "Data",
            "subconto_3": "Data", "currency": "Link", "debit": "Currency", "credit": "Currency",
            "qty_debit": "Float", "qty_credit": "Float", "currency_debit": "Currency", "currency_credit": "Currency",
        }
        for fieldname, fieldtype in types.items():
            field = meta.get_field(fieldname)
            self.assertIsNotNone(field, fieldname)
            # Currency and Float are interchangeable for a sum column; the platform needs a numeric column
            if fieldtype in ("Currency", "Float"):
                self.assertIn(field.fieldtype, ("Currency", "Float", "Int"), fieldname)
            else:
                self.assertEqual(field.fieldtype, fieldtype, fieldname)
        self.assertEqual(meta.get_field("organization").options, "Organization")
        self.assertEqual(meta.get_field("account").options, "Ledger Account")
        for fieldname in ("subconto_1", "subconto_2", "subconto_3"):
            self.assertLessEqual(int(meta.get_field(fieldname).length or 140), 140, fieldname)

    # -- mapping and hook ----------------------------------------------------------------------------------------------

    def test_mapping_keys(self):
        mapping = totals_module().accounting_totals_mapping()
        self.assertEqual(mapping["chart"], "Ledger Account")
        self.assertEqual(mapping["organization"], "organization")
        self.assertEqual(mapping["amount"], "amount")
        self.assertEqual(mapping["account"], {"debit": "account_dr", "credit": "account_cr"})
        self.assertEqual(
            mapping["subconto"],
            {
                "debit": ["subconto_dr_1", "subconto_dr_2", "subconto_dr_3"],
                "credit": ["subconto_cr_1", "subconto_cr_2", "subconto_cr_3"],
            },
        )
        self.assertEqual(mapping["quantity"], {"debit": "qty_dr", "credit": "qty_cr"})
        self.assertEqual(mapping["currency"], {"debit": "currency_dr", "credit": "currency_cr"})
        self.assertEqual(mapping["currency_amount"], {"debit": "currency_amount_dr", "credit": "currency_amount_cr"})
        totals = mapping["totals"]
        self.assertEqual(totals["period"], "period")
        self.assertEqual(totals["organization"], "organization")
        self.assertEqual(totals["account"], "account")
        self.assertEqual(totals["subconto"], ["subconto_1", "subconto_2", "subconto_3"])
        self.assertEqual(totals["currency"], "currency")
        self.assertEqual((totals["debit"], totals["credit"]), ("debit", "credit"))
        self.assertEqual(totals["quantity"], {"debit": "qty_debit", "credit": "qty_credit"})
        self.assertEqual(totals["currency_amount"], {"debit": "currency_debit", "credit": "currency_credit"})
        meta = frappe.get_meta(TOTALS)
        flat = [totals["period"], totals["organization"], totals["account"], *totals["subconto"], totals["currency"],
                totals["debit"], totals["credit"], *totals["quantity"].values(), *totals["currency_amount"].values()]
        for column in flat:
            self.assertIsNotNone(meta.get_field(column), column)

    def test_hook_registered(self):
        from beeone_app.ledger import platform

        self.assertEqual(
            platform.ACCOUNTING_TOTALS, {ENTRY: "beeone_app.ledger.totals.accounting_totals_mapping"}
        )
        hooked = frappe.get_hooks("beeone_accounting_totals")
        path = hooked.get(ENTRY) if isinstance(hooked, dict) else None
        if isinstance(path, (list, tuple)):
            path = path[-1]
        self.assertEqual(path, "beeone_app.ledger.totals.accounting_totals_mapping")
        self.assertEqual(frappe.get_attr(path)(), totals_module().accounting_totals_mapping())

    def test_register_uses_totals_doctype(self):
        reg = get_register(ENTRY)
        self.assertEqual(reg.totals_doctype, TOTALS)
        self.assertEqual(reg.register_kind, "Accounting")
        self.assertIsNotNone(accounting_totals.mapping_for(reg))

    # -- the platform keeps the totals ---------------------------------------------------------------------------------

    def test_totals_after_posting(self):
        self.post(1000, "2026-03-10")
        (debit,) = self.totals(self.dr)
        self.assertEqual(str(debit.period), "2026-03-01")
        self.assertEqual((debit.debit, debit.credit), (1000, 0))
        (credit,) = self.totals(self.cr)
        self.assertEqual(str(credit.period), "2026-03-01")
        self.assertEqual((credit.debit, credit.credit), (0, 1000))

    def test_totals_two_months(self):
        self.post(300, "2026-03-31")
        self.post(500, "2026-04-01")
        rows = self.totals(self.dr)
        self.assertEqual([str(r.period) for r in rows], ["2026-03-01", "2026-04-01"])
        self.assertEqual([r.debit for r in rows], [300, 500])
        self.assertEqual(len({r.name for r in rows}), 2)

    def test_totals_add_up_within_month(self):
        self.post(300, "2026-03-02")
        self.post(200, "2026-03-20")
        (row,) = self.totals(self.dr)
        self.assertEqual(row.debit, 500)

    def test_totals_follow_replaced_set(self):
        entry = self.post(1000, "2026-03-10")
        make_ledger_entry(
            account_dr=self.dr, account_cr=self.cr, amount=400, organization=self.org, posting_date="2026-03-10",
            registrar=entry.registrar,
        )
        (row,) = self.totals(self.dr)
        self.assertEqual(row.debit, 400)

    def test_quantity_totals(self):
        stock = make_ledger_account(quantity_accounting=1).name
        self.post(1000, "2026-03-10", account_dr=stock, qty_dr=5)
        (row,) = self.totals(stock)
        self.assertEqual((row.qty_debit, row.qty_credit), (5, 0))
        self.assertEqual(row.debit, 1000)

    def test_reversal_negative_amount(self):
        self.post(1000, "2026-03-10")
        self.post(-200, "2026-03-15")
        (row,) = self.totals(self.dr)
        self.assertEqual(row.debit, 800)
        (other,) = self.totals(self.cr)
        self.assertEqual(other.credit, 800)

    def test_turnover_only_subconto_empty(self):
        regular = make_subconto_kind(reference_doctype="Organization").name
        turnover = make_subconto_kind(reference_doctype="Organization").name
        account = make_ledger_account(subconto=[regular, turnover])
        account.reload()
        account.subconto[1].turnover_only = 1
        account.save(ignore_permissions=True)
        make_ledger_policy(organization=self.org)
        doc = make_ledger_operation(organization=self.org, posting_date="2026-03-10")
        writer = importlib.import_module("beeone_app.ledger.entry_writer").write_entries
        writer(
            doc,
            [{
                "account_dr": account.name,
                "account_cr": self.cr,
                "amount": 100,
                "subconto_dr": {regular: self.org, turnover: self.org},
            }],
        )
        (row,) = self.totals(account.name)
        self.assertEqual(row.subconto_1, self.org)
        self.assertFalse(row.subconto_2)
        self.assertEqual(row.debit, 100)

    # -- rebuild -------------------------------------------------------------------------------------------------------

    def test_rebuild_restores_totals(self):
        self.post(1000, "2026-03-10")
        self.post(250, "2026-04-05")
        before = self.all_totals()
        self.assertEqual(len(before), 4)
        frappe.db.delete(TOTALS, {"organization": self.org})
        self.assertEqual(self.all_totals(), [])
        totals_module().rebuild_totals()
        self.assertEqual(self.all_totals(), before)

    def test_rebuild_limited_by_organization_and_period(self):
        self.post(1000, "2026-03-10")
        self.post(250, "2026-04-05")
        before = self.all_totals()
        frappe.db.delete(TOTALS, {"organization": self.org, "period": ("<=", "2026-04-01")})
        totals_module().rebuild_totals(self.org, "2026-04-17")
        # only the months from April are counted again; March stays deleted
        self.assertEqual({row[0] for row in self.all_totals()}, {"2026-04-01"})
        totals_module().rebuild_totals(organization=self.org)
        self.assertEqual(self.all_totals(), before)

    def test_rebuild_delegates_to_platform(self):
        from unittest import mock

        with mock.patch("frappe.beeone.accounting_totals.rebuild", return_value=7) as rebuild:
            totals_module().rebuild_totals(self.org, "2026-03-01")
        rebuild.assert_called_once()
        args, kwargs = rebuild.call_args
        bound = dict(zip(("register", "organization", "from_period"), args))
        bound.update(kwargs)
        self.assertEqual(
            (bound["register"], bound["organization"], bound["from_period"]), (ENTRY, self.org, "2026-03-01")
        )
