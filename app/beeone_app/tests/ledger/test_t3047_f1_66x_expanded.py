# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3047: 661 / 662 / 663 of one employee are not offset in Ф1: a debit goes to 1155, a credit to 1630.

Source of truth: НП(С)БО 1 п. 8 (assets and liabilities are not offset), Методрекомендації №433, docs/бухоблік/звіт-ф1-баланс.md.
"""

from beeone_app.tests.ledger.test_t2814_f1_f2 import F1Case, d


class TestF1Employee66x(F1Case):
    def test_overpayment_on_661_and_debt_on_663_are_not_offset(self):
        employee = [("employee", "T3047-EMP-1")]
        self.entry("661", "311", 700, dr_subconto=employee)
        self.entry("311", "663", 1000, cr_subconto=employee)
        values = self.f1()
        self.assertEqual(values["1155"], d(700))
        self.assertEqual(values["1630"], d(1000))
        self.assertEqual(values["1300"], values["1900"])

    def test_same_subaccount_is_still_netted(self):
        employee = [("employee", "T3047-EMP-1")]
        self.entry("661", "311", 700, dr_subconto=employee)
        self.entry("311", "661", 200, cr_subconto=employee)
        values = self.f1()
        self.assertEqual(values["1155"], d(500))
        self.assertEqual(values["1630"], d(0))
