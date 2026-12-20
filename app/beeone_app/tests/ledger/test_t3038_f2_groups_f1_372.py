# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3038: the lines of Ф2 take the account groups closed by К4; Ф1 does not offset 3721 against 3722.

Source of truth: Інструкція №291 (the classes 7 and 9: 70–74, 90–98 are closed to 79 at the end of the period),
НП(С)БО 1 п. 5 розд. II (Ф2: every income and expense of the period is in a line), НП(С)БО 10 п. 12 (the receivable and the
payable are not offset), docs/бухоблік/звіт-ф2-фінансові-результати.md, docs/бухоблік/звіт-ф1-баланс.md (1155, 1420, 1690),
docs/бухоблік/закриття-періоду.md (К4).
"""

import re

import frappe

from beeone_app.ledger.closing.step_k4 import PREFIXES, closed_accounts
from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
from beeone_app.ledger.data.f2_lines_section2_3 import F2_SMALL_LINES
from beeone_app.tests.factories.ledger import make_ledger_account
from beeone_app.tests.ledger.test_t2814_f1_f2 import END, START, F1Case, d

# accounts outside the standard lists: a gratuitous asset (Дт 69 Кт 745), 741, 941, 971, 721, 961 and the user subaccounts
EXTRA = ("721", "741", "745", "941", "961", "971", "7101", "9401")
_ROOT = re.compile(r"Ч[КД]\((\d+)\)")


def roots_of(lines):
    return {root for line in lines for root in _ROOT.findall(line[2])}


class TestF2GroupsAgreeWithK4(F1Case):
    def make_extra_accounts(self):
        for code in EXTRA:
            if not frappe.db.exists("Ledger Account", code):
                make_ledger_account(code=code, account_kind="passive" if code[0] == "7" else "active")

    def test_every_account_closed_by_k4_is_in_a_line_of_f2(self):
        self.make_extra_accounts()
        closed = closed_accounts()
        for code in EXTRA:
            self.assertIn(code, closed)
        roots = roots_of(F2_SECTION1_LINES)
        for account in closed:
            self.assertTrue(any(account.startswith(root) for root in roots), f"{account} is closed by К4 but is in no line of Ф2")
        # every prefix of К4 has its line, 91 (К3) and 79 have none
        for prefix in PREFIXES:
            self.assertIn(prefix, roots, f"the group {prefix} of К4 has no line of Ф2")
        self.assertNotIn("91", roots)

    def test_small_form_lines_use_the_same_groups(self):
        small = {line[0]: line[2] for line in F2_SMALL_LINES}
        self.assertEqual((small["2000"], small["2050"], small["2300"]), ("ЧК(70)", "ЧД(90)", "ЧД(98)"))

    def test_2350_equals_the_change_of_1420(self):
        from beeone_app.ledger.report.income_statement_f2.formulas import evaluate as evaluate_f2

        self.make_extra_accounts()
        self.entry("311", "702", 1000)
        self.entry("902", "281", 400)
        self.entry("92", "661", 100)
        self.entry("941", "311", 30)
        self.entry("9401", "311", 10)
        self.entry("311", "7101", 15)
        self.entry("311", "741", 25)
        self.entry("311", "745", 50)
        self.entry("971", "311", 20)
        self.entry("311", "721", 5)
        self.entry("961", "311", 7)
        f2 = {code: d(value) for code, value in evaluate_f2(F2_SECTION1_LINES, self.payer, START, END).items()}
        self.assertEqual(f2["2000"], d(1000))
        self.assertEqual(f2["2120"], d(15))
        self.assertEqual(f2["2180"], d(40))
        self.assertEqual(f2["2200"], d(5))
        self.assertEqual(f2["2240"], d(75))
        self.assertEqual(f2["2255"], d(7))
        self.assertEqual(f2["2270"], d(20))
        # 600 + 15 − 100 − 40 = 475; 475 + 5 + 75 − 7 − 20 = 528
        self.assertEqual(f2["2190"], d(475))
        self.assertEqual(f2["2290"], d(528))
        self.assertEqual(f2["2350"], d(528))
        # no dividends are declared, the opening column of 1420 is empty: the change of 1420 is its closing value
        self.assertEqual(self.f1()["1420"], f2["2350"] - f2["2355"])


class TestF1Employee372(F1Case):
    def test_3721_and_3722_of_one_employee_are_not_offset(self):
        employee = [("employee", "T3038-EMP-1")]
        self.entry("3721", "311", 5000, dr_subconto=employee)
        self.entry("311", "3722", 3000, cr_subconto=employee)
        values = self.f1()
        self.assertEqual(values["1155"], d(5000))
        self.assertEqual(values["1690"], d(3000))

    def test_same_subaccount_of_one_employee_is_still_netted(self):
        employee = [("employee", "T3038-EMP-1")]
        self.entry("3721", "311", 5000, dr_subconto=employee)
        self.entry("311", "3721", 1200, cr_subconto=employee)
        values = self.f1()
        self.assertEqual(values["1155"], d(3800))
        self.assertEqual(values["1690"], d(0))
