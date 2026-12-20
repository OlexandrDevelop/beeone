"""T-3028: the registration deadline of a tax invoice / adjustment calculation (PKU art. 201.10) and the scale of the
estimated penalty (PKU art. 120-1.1: 2/5/10/20 %, art. 120-1.2: 50 % after 365 days).

Source of truth: docs/пдв/формування-пн.md, docs/пдв/податкова-накладна.md, docs/пдв/розрахунок-коригування.md.
"""

import frappe
from frappe.utils import getdate

from beeone_app.tax_reporting.doctype.tax_parameter import tax_parameter as tp
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.vat.doctype.tax_invoice.tax_invoice import registration_deadline
from beeone_app.vat.page.tax_invoice_generation import tax_invoice_generation as page


class TestRegistrationDeadline(BeeOneTestCase):
    def test_first_half_of_month_ends_with_the_month(self):
        """AC1: composed on the 1st-15th - the last day of the same month (the leap day and February included)."""
        for composed, expected in {
            "2026-03-01": "2026-03-31",
            "2026-02-14": "2026-02-28",  # BeeOne gave 01.03 (14.02 + 15 days)
            "2026-02-15": "2026-02-28",
            "2028-02-15": "2028-02-29",
            "2026-12-15": "2026-12-31",
            "2026-04-15": "2026-04-30",
        }.items():
            self.assertEqual(str(registration_deadline(composed)), expected, composed)

    def test_second_half_of_month_ends_on_the_15th_of_the_next(self):
        """AC1: composed on the 16th-last day - the 15th of the next month (December goes over the year)."""
        for composed, expected in {
            "2026-03-20": "2026-04-15",  # BeeOne gave 04.04 (20.03 + 15 days)
            "2026-03-16": "2026-04-15",
            "2026-01-31": "2026-02-15",
            "2026-02-28": "2026-03-15",
            "2026-12-16": "2027-01-15",
            "2026-12-31": "2027-01-15",
        }.items():
            self.assertEqual(str(registration_deadline(composed)), expected, composed)

    def test_generation_page_uses_the_same_rule(self):
        self.assertEqual(str(page.register_deadline("2026-02-14")), "2026-02-28")
        self.assertEqual(str(page.register_deadline("2026-03-20")), "2026-04-15")
        row = page.event_row(None, {"event_date": "2026-03-20", "vat_amount": 1000}, "2026-04-20")
        self.assertEqual((str(row["register_deadline"]), row["overdue_days"]), ("2026-04-15", 5))
        self.assertEqual(row["estimated_penalty"], 20.0)  # 5 days late: 2 % of 1000

    def test_adjustment_calculation_follows_the_same_rule(self):
        """AC2: a calculation of 14.02 is to be registered until 28.02, of 20.03 - until 15.04, of 20.12 - until 15.01."""
        for composed, expected in {"2026-02-14": "2026-02-28", "2026-03-20": "2026-04-15", "2026-12-20": "2027-01-15"}.items():
            doc = frappe.new_doc("Tax Invoice Adjustment")
            doc.adjustment_date = composed
            doc.fill_register_deadline()
            self.assertEqual(str(getdate(doc.register_deadline)), expected, composed)

    def test_tax_invoice_fill_dates(self):
        doc = frappe.new_doc("Tax Invoice")
        doc.invoice_date = "2026-02-14"
        doc.posting_date = "2026-02-14"
        doc.fill_dates()
        self.assertEqual(str(getdate(doc.register_deadline)), "2026-02-28")


class TestPenaltyScale(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        tp.seed_penalty_parameters()
        from beeone_app.company.tax_parameters import tax_parameter  # noqa: F401  (the register cache is cleared by the seed)

    def penalty(self, days):
        return page.estimated_penalty(1000, days, None, "2026-12-20")

    def test_scale_2_5_10_20_and_50(self):
        """AC3: VAT 1 000: 10 days - 2 % = 20; 20 - 5 % = 50; 45 - 10 % = 100; 100 - 20 % = 200; over 365 - 50 % = 500."""
        self.assertEqual(self.penalty(0), 0.0)
        self.assertEqual(self.penalty(1), 20.0)
        self.assertEqual(self.penalty(15), 20.0)
        self.assertEqual(self.penalty(16), 50.0)
        self.assertEqual(self.penalty(30), 50.0)
        self.assertEqual(self.penalty(31), 100.0)
        self.assertEqual(self.penalty(60), 100.0)
        self.assertEqual(self.penalty(61), 200.0)
        self.assertEqual(self.penalty(365), 200.0)
        self.assertEqual(self.penalty(366), 500.0)

    def test_amount_is_rounded_to_kopecks(self):
        self.assertEqual(page.estimated_penalty(1234.56, 10, None, "2026-12-20"), 24.69)  # 2 %

    def test_seed_replaces_the_superseded_scale(self):
        """A seeded 10/20/30/40 record with the old comment is corrected; a record changed by the user is kept."""
        filters = {"valid_from": tp.SEED_DATE, "organization": ["is", "not set"]}
        old = frappe.db.get_value("Tax Parameter", {**filters, "parameter": "penalty_rate_tier1"}, "name")
        frappe.db.set_value("Tax Parameter", old, {"value": 10, "comment": tp.PENALTY_OLD_COMMENT})
        custom = frappe.db.get_value("Tax Parameter", {**filters, "parameter": "penalty_rate_tier2"}, "name")
        frappe.db.set_value("Tax Parameter", custom, {"value": 7, "comment": "своя ставка"})
        tp.seed_penalty_parameters()
        self.assertEqual(frappe.db.get_value("Tax Parameter", old, "value"), 2)
        self.assertEqual(frappe.db.get_value("Tax Parameter", custom, "value"), 7)
