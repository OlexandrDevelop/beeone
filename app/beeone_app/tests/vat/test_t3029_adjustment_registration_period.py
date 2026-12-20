# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3029: a decrease by an adjustment calculation is declared in the month of its registration in the ERPN.

Source of truth: PKU art. 192.1 (a decrease of the tax obligations by a calculation registered in the ERPN is reflected
in the period of the registration), docs/пдв/розрахунок-коригування.md (А2), docs/пдв/регістр-податкові-зобовʼязання.md.
Example: РК of 28.03 for -10 base / -2 VAT, registered by the buyer on 10.04 -> the April return.
"""

from unittest import mock

import frappe
from frappe.utils import getdate

from beeone_app.tax_reporting import e_filing
from beeone_app.tax_reporting.report.vat_return import vat_return
from beeone_app.tests.ledger.test_t2263_postings import TestTaxInvoiceAdjustmentPosting, rows_of


class TestAdjustmentRegistrationPeriod(TestTaxInvoiceAdjustmentPosting):
    def posted(self):
        doc = self.make()
        doc.adjustment_date = "2026-03-28"
        doc.save()
        with mock.patch("beeone_app.ledger.postings.vat._payer", return_value=True):
            doc.submit()
        return doc

    def vat(self, doc, month_from, month_to):
        totals = vat_return._liabilities(doc.organization, month_from, month_to)
        return round(sum(v["vat_amount"] for v in totals.values()), 2)

    def test_unregistered_row_then_receipt_moves_it_to_april(self):
        doc = self.posted()
        (row,) = rows_of("VAT Liabilities", doc)
        self.assertEqual((-10, -2, "2026-03-01", 0), (row.base, row.vat_amount, str(row.tax_period), row.registered))
        self.assertEqual(0, self.vat(doc, "2026-03-01", "2026-03-31"))  # an unregistered decrease is not declared

        e_filing._set_source_state(
            "Tax Invoice Adjustment", doc.name, "registered", "9001", frappe.utils.get_datetime("2026-04-10 12:00:00")
        )
        (row,) = rows_of("VAT Liabilities", doc)
        self.assertEqual(
            (-10, -2, "2026-04-01", 1, "2026-04-10", "receipt"),
            (row.base, row.vat_amount, str(row.tax_period), row.registered, str(getdate(row.registered_date)), row.movement),
        )
        self.assertEqual(0, self.vat(doc, "2026-03-01", "2026-03-31"))
        self.assertEqual(-2, self.vat(doc, "2026-04-01", "2026-04-30"))

    def test_status_without_registration_keeps_the_row(self):
        doc = self.posted()
        e_filing._set_source_state("Tax Invoice Adjustment", doc.name, "sent")
        (row,) = rows_of("VAT Liabilities", doc)
        self.assertEqual(("2026-03-01", 0), (str(row.tax_period), row.registered))
        self.assertEqual(1, len(rows_of("VAT Liabilities", doc)))

    def test_repeated_receipt_keeps_a_single_row(self):
        """Repeated receipt does not duplicate the rows."""
        doc = self.posted()
        for _i in range(2):
            e_filing._set_source_state(
                "Tax Invoice Adjustment", doc.name, "registered", "9001", frappe.utils.get_datetime("2026-04-10")
            )
        self.assertEqual(1, len(rows_of("VAT Liabilities", doc)))
