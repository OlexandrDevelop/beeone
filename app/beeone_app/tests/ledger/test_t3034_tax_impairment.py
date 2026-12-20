# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3034: the tax differences of the property after a write-down — the tax amortization over the rest of the term and the
write-down 972 / recovery 742 as differences.

Source of truth: docs/бухоблік/звіт-податкові-різниці.md (Види різниць), docs/майно/необоротні-активи.md; ПКУ ст. 138.1,
138.2, 138.3.3; П(С)БО 28 п. 15, 18.
Scenario 1: machine 120 000, book term 120 months (1 000 a month), tax minimum 60 (so the tax term is 120 too), written
down after 60 months: the carrying amount 60 000, recoverable 30 000, the term that is left is 60 months.
"""

from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.tests.ledger.test_t2828_tax_assets import YEAR, TestTaxAmortizationScenario

D = Decimal


class TestTaxAfterWriteDown(TestTaxAmortizationScenario):
    def setUp(self):
        super().setUp()
        # the scenario runs 5 years ahead: the accrual month may not be later than the current one
        patcher = mock.patch("beeone_app.assets.doctype.depreciation.depreciation.nowdate", return_value="2031-12-31")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _impair(self, asset, day, recoverable):
        return frappe.get_doc({"doctype": "Asset Impairment", "organization": self.org, "posting_date": day,
            "posting_time": "23:00:00", "reflect_in_ledger": 1,
            "assets": [{"asset": asset, "recoverable_amount": recoverable}]}).insert(ignore_permissions=True).submit()

    def _accept_long(self, life):
        asset = self._accept(useful_life_months=life)
        frappe.db.set_value("Fixed Asset", asset, "useful_life_months", life)
        return asset

    def test_the_tax_amortization_after_the_write_down_spreads_the_rest_over_the_rest_of_the_term(self):
        asset = self._accept_long(120)
        months = [f"{2026 + (m + 1) // 12}-{(m + 1) % 12 + 1:02d}-01" for m in range(60)]
        self._accrue(*months)
        self.assertEqual(self._amounts(asset, "2026-01-01", "2031-01-31"), (60000, 60000))
        self._impair(asset, "2031-01-31", 30000)
        self._accrue("2031-02-01")
        book, tax = self._amounts(asset, "2031-02-01", "2031-02-28")
        # book: (60 000 − 30 000) / 60 left; tax: the residual 60 000 / the 60 months left, not the whole 60 000
        self.assertEqual((book, tax), (500, 1000))
        self._accrue("2031-03-01")
        self.assertEqual(self._amounts(asset, "2031-03-01", "2031-03-31"), (500, 1000))

    def test_the_write_down_972_increases_and_the_recovery_742_decreases_the_result(self):
        from beeone_app.ledger import tax_differences as td

        asset = self._accept_long(12)
        self._accrue("2026-02-01", "2026-03-01")
        # carrying 120 000 − 20 000 = 100 000; recoverable 70 000 → the loss 30 000 (Дт 972 Кт 131)
        self._impair(asset, "2026-03-31", 70000)
        td._CACHE.clear()
        self.assertEqual(td._impairment_results(self.org, *YEAR), {asset: (30000, 0)})
        book, tax = self._amounts(asset)
        # book: 2 × 10 000 + the loss 30 000; tax: 2 × 2 000 (the minimum term 60 months)
        self.assertEqual((book, tax), (50000, 4000))
        rows = td.kind_rows(self.org, *YEAR, only_kind=td.AMORTIZATION_KIND)
        self.assertEqual((rows[0]["book_amount"], rows[0]["tax_amount"], rows[0]["adjustment"]), (50000, 4000, 46000))
        self.assertEqual(td.declaration_differences(self.org, *YEAR), (50000, 4000))
        # the recovery: the carrying amount grows to the loss at most 30 000 → Дт 131 Кт 742
        self._accrue("2026-04-01")
        self._impair(asset, "2026-04-30", 120000)
        td._CACHE.clear()
        self.assertEqual(td._impairment_results(self.org, *YEAR), {asset: (30000, 30000)})
        rows = td.kind_rows(self.org, *YEAR, only_kind=td.AMORTIZATION_KIND)
        # the recovery 30 000 decreases the result (tax side) within the loss
        self.assertEqual(rows[0]["tax_amount"], D("6000") + 30000)
        self.assertEqual(td.declaration_differences(self.org, *YEAR)[1], 36000)

    def test_the_recovery_is_limited_by_the_earlier_loss(self):
        from beeone_app.ledger import tax_differences as td
        from beeone_app.tests.factories.ledger import make_ledger_entry

        asset = self._accept_long(12)
        make_ledger_entry("972", "131", 200, self.org, "2026-03-31", subconto_cr_1=asset, rule_code="ЗК-1")
        make_ledger_entry("131", "742", 150, self.org, "2026-04-30", subconto_dr_1=asset, rule_code="ЗК-3")
        make_ledger_entry("131", "742", 150, self.org, "2026-06-30", subconto_dr_1=asset, rule_code="ЗК-3")
        td._CACHE.clear()
        self.assertEqual(td._impairment_results(self.org, "2026-01-01", "2026-04-30"), {asset: (200, 150)})
        # June: 200 of the loss − 150 recovered earlier = 50 left
        self.assertEqual(td._impairment_results(self.org, "2026-05-01", "2026-06-30"), {asset: (0, 50)})
