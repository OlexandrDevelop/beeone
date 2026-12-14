# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2856: the patches of the management entries rebuild «Management Totals» through accounting_totals, and the
patch t2856 repairs the totals of sites where the older patches already ran."""

import re
from collections import defaultdict
from pathlib import Path

import frappe
from frappe.utils import flt

from beeone_app.tests.base import BeeOneTestCase

APP = Path(__file__).resolve().parents[2]
PATCHES = APP / "patches"
OLD_PATCHES = (
    "t2838_management_entries_of_documents",
    "t2839_management_entries_of_warehouse_documents",
    "t2840_management_entries_payroll_retail_production",
    "t2842_management_result_registers",
    "t2843_production_norm_labour",
)
NEW_PATCH = "t2856_rebuild_management_totals"


def _balances(organization):
    """(entries, totals): debit - credit per account for the organization."""
    entries, totals = defaultdict(float), defaultdict(float)
    for row in frappe.get_all(
        "Management Entry",
        filters={"organization": organization},
        fields=["debit_account", "credit_account", "amount"],
    ):
        entries[row.debit_account] += flt(row.amount)
        entries[row.credit_account] -= flt(row.amount)
    for row in frappe.get_all(
        "Management Totals", filters={"organization": organization}, fields=["account", "debit", "credit"]
    ):
        totals[row.account] += flt(row.debit) - flt(row.credit)
    return (
        {k: round(v, 2) for k, v in entries.items() if round(v, 2)},
        {k: round(v, 2) for k, v in totals.items() if round(v, 2)},
    )


class TestT2856RebuildManagementTotals(BeeOneTestCase):
    def test_old_patches_use_accounting_totals(self):
        for name in OLD_PATCHES:
            source = (PATCHES / f"{name}.py").read_text()
            self.assertIn('accounting_totals.rebuild("Management Entry")', source, name)
            self.assertNotIn("rebuild_totals", source, name)

    def test_new_patch_runs_after_the_old_ones_in_patches_txt(self):
        lines = [x.strip() for x in (APP / "patches.txt").read_text().splitlines() if x.strip()]
        self.assertIn(f"beeone_app.patches.{NEW_PATCH}", lines)
        for name in OLD_PATCHES:
            self.assertLess(lines.index(f"beeone_app.patches.{name}"), lines.index(f"beeone_app.patches.{NEW_PATCH}"))

    def test_patch_repairs_diverged_totals(self):
        import importlib

        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.finance import make_management_account, make_management_entry

        org = make_organization().name
        a60, a45, a50 = (make_management_account().name for _ in range(3))
        make_management_entry(organization=org, debit_account=a60, credit_account=a45, amount=98280.44, date="2026-11-10")
        make_management_entry(organization=org, debit_account=a60, credit_account=a45, amount=299243.16, date="2026-12-10")
        entries, totals = _balances(org)
        self.assertEqual(entries, totals)
        # what move_capital_entries does: the accounts of the entries are changed by raw SQL, the totals stay
        frappe.db.sql(
            'update "tabManagement Entry" set credit_account = %s where organization = %s', (a50, org)
        )
        entries, totals = _balances(org)
        self.assertNotEqual(entries, totals)
        importlib.import_module(f"beeone_app.patches.{NEW_PATCH}").execute()
        entries, totals = _balances(org)
        print("entries:", dict(entries), "totals:", dict(totals))
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries, totals)
        # a repeated run changes nothing
        importlib.import_module(f"beeone_app.patches.{NEW_PATCH}").execute()
        self.assertEqual(_balances(org), (entries, totals))
