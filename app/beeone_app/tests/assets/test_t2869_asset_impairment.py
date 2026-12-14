# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2869: Asset Impairment, «Зменшення (відновлення) корисності» (П(С)БО 28).

AC1: ЗК-1…ЗК-4 — the loss Дт 972 (or Дт 411 / 412 within the surplus) Кт 13x, the reversal Дт 13x Кт 742 within the loss
recognised earlier. AC2: the depreciation after the document is accrued on the new carrying amount (the real documents on the
dev stack). Source of truth: docs/майно/зменшення-корисності.md, П(С)БО 28 п. 15, 18.
"""

from decimal import Decimal

import frappe

from beeone_app.tests.assets import test_t2827_depreciation_methods as base
from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class, put_entry

PostingCase = posting_case_class()
D = Decimal


class TestImpairmentPostings(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.assets import make_fixed_asset

        self.machine = make_fixed_asset(asset_group="machinery").name
        self.licence = make_fixed_asset(asset_group="intangible").name

    def _doc(self, asset, carrying, recoverable):
        return make_doc(
            "Asset Impairment", self.payer, assets=[{"asset": asset, "carrying_amount": carrying, "recoverable_amount": recoverable}]
        )

    def _earlier(self, dr, cr, amount, asset=None, registrar_type="Asset Impairment"):
        asset = asset or self.machine
        put_entry(self.payer, "2026-06-30", registrar_type=registrar_type, dr=dr, cr=cr, amount=amount,
                  dr_subconto=[("fixed_asset", asset)], cr_subconto=[("fixed_asset", asset)])

    def test_loss_without_surplus_to_972(self):
        result = entries(self._doc(self.machine, 600, 400))
        self.assertEqual(codes(result), ["ЗК-1"])
        self.assertEntry(result[0], "972", "131", 200, dr__fixed_asset=self.machine, cr__fixed_asset=self.machine)

    def test_intangible_asset_credits_133(self):
        self.assertEntry(entries(self._doc(self.licence, 600, 400))[0], "972", "133", 200, cr__fixed_asset=self.licence)

    def test_loss_first_reduces_the_surplus(self):
        put_entry(self.payer, "2026-06-30", dr="104", cr="411", amount=150, dr_subconto=[("fixed_asset", self.machine)],
                  cr_subconto=[("fixed_asset", self.machine)])
        result = by_code(entries(self._doc(self.machine, 600, 400)))
        self.assertEntry(result["ЗК-2"], "411", "131", 150, dr__fixed_asset=self.machine)
        self.assertEntry(result["ЗК-1"], "972", "131", 50)

    def test_loss_within_the_surplus_has_no_expense(self):
        put_entry(self.payer, "2026-06-30", dr="127", cr="412", amount=500, dr_subconto=[("fixed_asset", self.licence)],
                  cr_subconto=[("fixed_asset", self.licence)])
        result = entries(self._doc(self.licence, 600, 400))
        self.assertEqual(codes(result), ["ЗК-2"])
        self.assertEntry(result[0], "412", "133", 200)

    def test_reversal_to_742_within_the_earlier_loss(self):
        self._earlier("972", "131", 200)
        # the recoverable amount is 300 above the carrying amount, only 200 were lost
        result = entries(self._doc(self.machine, 400, 700))
        self.assertEqual(codes(result), ["ЗК-3"])
        self.assertEntry(result[0], "131", "742", 200, dr__fixed_asset=self.machine, cr__fixed_asset=self.machine)

    def test_reversal_below_the_loss_is_the_difference(self):
        self._earlier("972", "131", 200)
        self.assertEntry(entries(self._doc(self.machine, 400, 450))[0], "131", "742", 50)

    def test_reversal_is_reduced_by_the_earlier_reversal(self):
        self._earlier("972", "131", 200)
        self._earlier("131", "742", 150)
        self.assertEntry(entries(self._doc(self.machine, 500, 900))[0], "131", "742", 50)

    def test_no_reversal_without_an_earlier_loss(self):
        self.assertEqual(entries(self._doc(self.machine, 400, 700)), [])
        # a write-down of the revaluation (975) is not an impairment loss
        self._earlier("975", "411", 300, registrar_type="Asset Revaluation")
        self.assertEqual(entries(self._doc(self.machine, 400, 700)), [])

    def test_reversal_of_the_part_charged_to_the_surplus_goes_back_to_411(self):
        self._earlier("411", "131", 100)
        self._earlier("972", "131", 50)
        result = by_code(entries(self._doc(self.machine, 400, 600)))
        self.assertEntry(result["ЗК-3"], "131", "742", 50)
        self.assertEntry(result["ЗК-4"], "131", "411", 100, cr__fixed_asset=self.machine)

    def test_equal_amounts_no_entries(self):
        self.assertEqual(entries(self._doc(self.machine, 400, 400)), [])

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc(self.machine, 600, 400))


class TestImpairmentDocument(base.TestDepreciationScenarios):
    """The real documents: the register «Майно», the entries and the depreciation after the document (AC2)."""

    def _impair(self, asset, day, recoverable):
        return frappe.get_doc({
            "doctype": "Asset Impairment", "organization": self.org, "posting_date": day, "posting_time": "23:00:00",
            "reflect_in_ledger": 1, "assets": [{"asset": asset, "recoverable_amount": recoverable}],
        }).insert(ignore_permissions=True).submit()

    def _entries(self, doc):
        return [(e.account_dr, e.account_cr, D(str(e.amount))) for e in frappe.get_all(
            "Ledger Entry", filters={"registrar_type": "Asset Impairment", "registrar": doc.name},
            fields=["account_dr", "account_cr", "amount"], order_by="idx asc")]

    def _register(self, asset):
        from beeone_app.assets.doctype.depreciation.depreciation import asset_balance

        return asset_balance(self.org, asset, "2027-01-01")

    def _loss(self):
        # 12 000 over 10 months: 1 200 a month; after February…June the depreciation is 6 000 and the carrying amount 6 000
        asset = self._accept(life=10)
        self._accrue("2026-02-01", "2026-03-01", "2026-04-01", "2026-05-01", "2026-06-01")
        return asset, self._impair(asset, "2026-06-30", 3000)

    def test_loss_posts_972_and_raises_the_depreciation(self):
        asset, doc = self._loss()
        row = doc.assets[0]
        self.assertEqual((row.carrying_amount, row.impairment_loss, row.recovery), (6000, 3000, 0))
        self.assertEqual(self._entries(doc), [("972", "131", D("3000.00"))])
        self.assertEqual(self._register(asset), (D(12000), D(9000)))

    def test_the_depreciation_is_accrued_on_the_new_carrying_amount(self):
        asset, _doc = self._loss()
        months = ("2026-07-01", "2026-08-01", "2026-09-01", "2026-10-01", "2026-11-01")
        self._accrue(*months)
        # 3 000 over the 5 months of the term that are left (before the document: 1 200 a month)
        self.assertEqual([self._amount(asset, m) for m in months], [D("600.00")] * 5)
        self.assertEqual(self._register(asset), (D(12000), D(12000)))

    def test_reversal_posts_742_within_the_loss_and_restores_the_depreciation_base(self):
        asset, _doc = self._loss()
        self._accrue("2026-07-01")
        # carrying 12 000 − 9 600 = 2 400; the recoverable amount 9 000 would exceed the loss of 3 000: the limit is 3 000
        reversal = self._impair(asset, "2026-07-31", 9000)
        self.assertEqual((reversal.assets[0].carrying_amount, reversal.assets[0].recovery), (2400, 3000))
        self.assertEqual(self._entries(reversal), [("131", "742", D("3000.00"))])
        self.assertEqual(self._register(asset), (D(12000), D(6600)))
        # the next month is accrued on the carrying amount 5 400 over the 4 months that are left
        self._accrue("2026-08-01")
        self.assertEqual(self._amount(asset, "2026-08-01"), D("1350.00"))

    def test_cancel_removes_the_entries_and_the_restarted_term(self):
        asset, doc = self._loss()
        doc.cancel()
        self.assertEqual(self._register(asset), (D(12000), D(6000)))
        self.assertFalse(frappe.db.exists("Asset Depreciation Params", {"asset": asset, "restart_term": 1}))
        self._accrue("2026-07-01")
        self.assertEqual(self._amount(asset, "2026-07-01"), D("1200.00"))

    def test_checks(self):
        asset = self._accept()
        self._accrue("2026-02-01")
        with self.assertRaisesRegex(frappe.ValidationError, "дорівнює балансовій"):
            self._impair(asset, "2026-02-28", 11000)
        with self.assertRaisesRegex(frappe.ValidationError, "Спочатку нарахуйте амортизацію"):
            self._impair(asset, "2026-03-31", 100)
        with self.assertRaisesRegex(frappe.ValidationError, "від'ємною"):
            self._impair(asset, "2026-02-28", -1)


class TestNotesForm5(base.TestDepreciationScenarios):
    """Ф5, the tables of the intangible and fixed assets: the column 11 «Втрати від зменшення корисності»."""

    def test_the_loss_and_the_reversal_are_in_the_column_11_not_in_the_depreciation(self):
        from beeone_app.tax_reporting.blanks.forms import fin_notes
        from beeone_app.tests.factories.ledger import make_ledger_entry

        asset = self._accept()
        for dr, cr, amount in (("972", "131", 500), ("131", "742", 120)):
            make_ledger_entry(dr, cr, amount, self.org, "2026-06-30", subconto_dr_1=asset if dr == "131" else None,
                              subconto_cr_1=asset if cr == "131" else None)
        doc = frappe._dict(organization=self.org, period_from="2026-01-01", period_to="2026-12-31", periodicity="year", year=2026,
                           period_number=1)
        cells = fin_notes.cells(doc)
        self.assertEqual(cells["П260_11"], 500 - 120)
        self.assertEqual(cells["П260_10"], 0)
        self.assertEqual(cells["П260_9"], 0)


# the scenarios of T-2827 are inherited only for their setup and helpers, they are not run again here
for _name in dir(base.TestDepreciationScenarios):
    if _name.startswith("test_"):
        setattr(TestImpairmentDocument, _name, None)
        setattr(TestNotesForm5, _name, None)
