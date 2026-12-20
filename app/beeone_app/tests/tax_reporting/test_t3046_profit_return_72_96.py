# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3046: lines 03 and 07 of the profit declaration take the turnovers of 72 and 96.

Norm: Інструкція №291 (72 «Дохід від участі в капіталі», 96 «Втрати від участі в капіталі»), НП(С)БО 1 (Ф2 2200 / 2255),
ПКУ ст. 134.1.1 (the base is the financial result before tax of the P(S)BO statements; line 09 is Ф2 2290 − 2295, which
already has 72 / 96, so 04 − 08 must agree with it), ст. 134.1.1 — the differences only for the payers with the income
over 40 million (or by their choice), lines 10 / 11 (РІ 01 / 02). docs/звітність/декларація-прибуток.md.
"""

import frappe

from beeone_app.tax_reporting.report.profit_tax_return.profit_tax_return import calculate, form_values
from beeone_app.tests.factories.ledger import make_ledger_account
from beeone_app.tests.ledger.t2267_harness import put_entry
from beeone_app.tests.reports.test_reports_data import ReportsDataCase

FILTERS = dict(year=2026, periodicity="quarter", period_number=4)


class TestProfitReturn7296(ReportsDataCase):
    def calc(self):
        return calculate(dict(organization=self.ds.organization, **FILTERS))[0]

    def test_72_and_96_are_in_lines_03_and_07(self):
        for code, kind in (("72", "passive"), ("96", "active")):
            if not frappe.db.exists("Ledger Account", code):
                make_ledger_account(code=code, account_kind=kind)
        before = self.calc()
        put_entry(self.ds.organization, "2026-11-10", dr="311", cr="72", amount=1200)  # dividends received
        put_entry(self.ds.organization, "2026-11-11", dr="96", cr="311", amount=300)  # the share of the loss of an associate
        after = self.calc()
        self.assertEqual(after["03"] - before["03"], 1200)
        self.assertEqual(after["07"] - before["07"], 300)
        self.assertEqual(after["04"] - before["04"], 1200)
        self.assertEqual(after["08"] - before["08"], 300)
        # line 09 (Ф2) agrees with 04 − 08 for the same entries
        self.assertEqual(after["09"] - before["09"], 900)
        self.assertEqual((after["09"] - before["09"]), (after["04"] - after["08"]) - (before["04"] - before["08"]))

    def test_no_differences_line_03_of_the_declaration_stays_zero(self):
        """An income ≤ 40 million without differences: 10 = 11 = 0 (РІ is not made), the object = 09, РІ line 03 = 10 − 11 = 0."""
        values = self.calc()
        self.assertEqual((values["10"], values["11"]), (0, 0))
        self.assertEqual(values["12"], values["09"])
        pure, _ = form_values({"01": 1000, "03": 1200, "05": 400, "07": 300}, {}, 18)
        self.assertEqual((pure["04"], pure["08"], pure["09"], pure["10"] - pure["11"], pure["12"]), (2200, 700, 1500, 0, 1500))
        self.assertEqual(pure["13"], 270)
