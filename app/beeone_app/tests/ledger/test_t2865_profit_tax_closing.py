# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2865: «Розрахунок податку на прибуток» in the closing step К4 and the accounts 17 / 54 (П(С)БО 17;
docs/бухоблік/закриття-періоду.md, «К4»; docs/бухоблік/план-рахунків.md).

Scenario of the first quarter 2026 (closing of March): income 100 000, cost 60 000, a reserve accrual 10 000 (РЕЗ-3, a
temporary difference of ст. 139.1); the income of 2025 is above the threshold of ст. 134.1.1, so the differences apply.
Tax = (30 000 + 10 000) × 18 % = 7 200; the deferred tax asset = 10 000 × 18 % = 1 800.
"""

from decimal import Decimal

import frappe

from beeone_app.ledger.closing import step_k4
from beeone_app.ledger.data.f1_lines_asset import F1_ASSET_LINES
from beeone_app.ledger.data.f1_lines_liability import F1_LIABILITY_LINES
from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
from beeone_app.ledger.install import (
    install_accounts_class12, install_accounts_class34, install_accounts_class56, install_accounts_class7,
    install_accounts_class9, install_subaccounts, install_subconto_kinds, install_tax_kinds,
)
from beeone_app.ledger.report.balance_sheet_f1.formulas import evaluate as evaluate_f1
from beeone_app.ledger.report.income_statement_f2.formulas import evaluate as evaluate_f2
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_accounting_policy, make_organization
from beeone_app.tests.factories.ledger import make_ledger_entry, make_ledger_policy

CLOSING = "Ledger Period Closing"
END = "2026-03-31"


class ProfitTaxCase(BeeOneTestCase):
    statement_form = "full"

    def setUp(self):
        super().setUp()
        install_subconto_kinds()
        for install in (install_accounts_class12, install_accounts_class34, install_accounts_class56, install_accounts_class7, install_accounts_class9):
            install()
        install_subaccounts()
        install_tax_kinds()
        self.org = make_organization().name
        make_accounting_policy(organization=self.org)
        make_ledger_policy(organization=self.org, period="2026-01-01", statement_form=self.statement_form)
        self.entry("361", "702", 50_000_000, day="2025-06-10")
        self.entry("361", "702", 100_000)
        self.entry("902", "281", 60_000)
        self.entry("92", "471", 10_000, rule_code="РЕЗ-3")

    def entry(self, dr, cr, amount, day="2026-03-10", **values):
        return make_ledger_entry(dr, cr, amount, self.org, day, **values)

    def closing(self, period="2026-03-01"):
        return frappe.get_doc({"doctype": CLOSING, "organization": self.org, "period": period}).insert(ignore_permissions=True)

    def own(self, doc):
        rows = frappe.get_all(
            "Ledger Entry", {"registrar_type": CLOSING, "registrar": doc.name, "rule_code": "К4"},
            ["account_dr", "account_cr", "amount"], order_by="line_no",
        )
        result = {}
        for row in rows:
            key = (row.account_dr, row.account_cr)
            result[key] = result.get(key, Decimal(0)) + Decimal(str(row.amount))
        return result

    def tax_account(self):
        return frappe.db.get_value("Tax Kind", {"code": "income_tax"}, "account")


class TestProfitTaxClosing(ProfitTaxCase):
    def test_chart_has_the_deferred_tax_accounts(self):
        """AC1: 17 is an active and 54 a passive account without subaccounts."""
        self.assertEqual(frappe.db.get_value("Ledger Account", "17", ["account_kind", "is_group"]), ("active", 0))
        self.assertEqual(frappe.db.get_value("Ledger Account", "54", ["account_kind", "is_group"]), ("passive", 0))

    def test_quarter_end_accrues_current_and_deferred_tax(self):
        """AC2, AC3: Дт 981 Кт 641, Дт 17 Кт 981, then 981 is closed to 791; Ф1 1045 and Ф2 2300 show them."""
        doc = self.closing()
        result = step_k4.run_k4(doc)
        self.assertEqual(result.state, "done")
        own = self.own(doc)
        self.assertEqual(own[("981", self.tax_account())], Decimal("7200"))
        self.assertEqual(own[("17", "981")], Decimal("1800"))
        self.assertEqual(own[("791", "981")], Decimal("5400"))
        f1 = evaluate_f1(F1_ASSET_LINES + F1_LIABILITY_LINES, self.org, END)
        self.assertEqual(f1["1045"], 1800)
        self.assertEqual(f1["1500"], 0)
        f2 = evaluate_f2(F2_SECTION1_LINES, self.org, "2026-01-01", END)
        self.assertEqual((f2["2290"], f2["2300"]), (30_000, 5_400))

    def test_rerun_is_idempotent(self):
        doc = self.closing()
        step_k4.run_k4(doc)
        first = self.own(doc)
        step_k4.run_k4(doc)
        self.assertEqual(self.own(doc), first)

    def test_not_a_quarter_end_accrues_nothing(self):
        doc = self.closing("2026-02-01")
        step_k4.run_k4(doc)
        self.assertNotIn(("17", "981"), self.own(doc))
        self.assertFalse([key for key in self.own(doc) if key[0] == "981"])

    def test_next_quarter_accrues_only_the_increment(self):
        """The cumulative tax of the year less the accrued one: a quarter without a result adds nothing."""
        step_k4.run_k4(self.closing())
        second = self.closing("2026-06-01")
        step_k4.run_k4(second)
        self.assertEqual(self.own(second), {})

    def test_decrease_of_the_differences_reverses_the_asset(self):
        """The reserve is used in the second quarter (Дт 471): the temporary difference reverses, Дт 981 Кт 17."""
        first = self.closing()
        step_k4.run_k4(first)
        self.entry("471", "311", 10_000, day="2026-05-10")
        second = self.closing("2026-06-01")
        step_k4.run_k4(second)
        own = self.own(second)
        self.assertEqual(own[("981", "17")], Decimal("1800"))


class TestSmallBusiness(ProfitTaxCase):
    statement_form = "small"

    def test_np_sbo_25_accrues_current_tax_only(self):
        """AC3: the organization with the simplified statements (НП(С)БО 25) has no deferred taxes."""
        doc = self.closing()
        step_k4.run_k4(doc)
        own = self.own(doc)
        self.assertEqual(own[("981", self.tax_account())], Decimal("7200"))
        self.assertNotIn(("17", "981"), own)
        self.assertNotIn(("981", "54"), own)
        f2 = evaluate_f2(F2_SECTION1_LINES, self.org, "2026-01-01", END)
        self.assertEqual(f2["2300"], 7_200)


class TestPatch(ProfitTaxCase):
    def test_patch_creates_the_missing_accounts_and_keeps_the_rest(self):
        """AC1: a site without 17 / 54 gets them; a repeated run changes nothing."""
        from beeone_app.patches import t2865_deferred_tax_accounts

        for code in ("17", "54"):
            frappe.db.delete("Ledger Account Subconto", {"parent": code})
            frappe.db.delete("Ledger Account", {"name": code})
        before = frappe.db.count("Ledger Account")
        t2865_deferred_tax_accounts.execute()
        self.assertEqual(frappe.db.count("Ledger Account"), before + 2)
        self.assertEqual(frappe.db.get_value("Ledger Account", "54", "account_name"), "Відстрочені податкові зобов'язання")
        t2865_deferred_tax_accounts.execute()
        self.assertEqual(frappe.db.count("Ledger Account"), before + 2)
