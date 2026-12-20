"""T-3048: the income limit of the group 3 is one for the calendar year over all the rates (ПКУ п. 291.4, 293.4)."""

from datetime import date

import frappe

from beeone_app.tax_reporting import fop_reminders, fop_taxes
from beeone_app.tax_reporting.report.ep_fop_return import ep_fop_return
from beeone_app.tests.reports.dataset import make_report_policy
from beeone_app.company.tax_parameters import SEED_DATE_2025, SEED_RECORDS_2025, seed_general_tax_parameters
from beeone_app.tests.tax_reporting import test_xml_profit
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.tax_reporting import test_t3039_fop_2025 as base
from beeone_app.tests.tax_reporting.test_t3039_fop_2025 import PARAMETERS_2026, org_parameter
from beeone_app.tests.factories.tax_reporting import make_tax_book_entry


class TestFopYearLimit(BeeOneTestCase):
    # the helpers of T-3039 without its tests
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        seed_general_tax_parameters(SEED_RECORDS_2025, SEED_DATE_2025)
        self.kved = test_xml_profit.TestXmlProfit.make_kved()

    fop, pick, declaration = base.TestFop2025.fop, base.TestFop2025.pick, base.TestFop2025.declaration

    def organization(self):
        for name, value in PARAMETERS_2026.items():
            if not frappe.db.exists("Tax Parameter", {"parameter": name, "valid_from": "2026-01-01",
                                                      "organization": ["is", "not set"]}):
                frappe.get_doc({"doctype": "Tax Parameter", "parameter": name, "value": value,
                                "valid_from": "2026-01-01"}).insert(ignore_permissions=True)
        org = self.fop("simplified_3", valid_from="2026-01-01", vat_payer=0)
        org_parameter(org, "ep3_income_limit", 400000, "2026-01-01")
        # the 5 % section until March, the 3 % section from April (a VAT payer)
        frappe.db.set_value("Organization", org, "vat_number", "123456789012")
        make_report_policy(organization=org, tax_system="simplified_3", vat_payer=1, vat_return_periodicity="month",
                           ssc_self_payer=0, single_tax_rate=3, comment="пільга", valid_from="2026-04-01")
        make_tax_book_entry(organization=org, entry_date="2026-02-10", amount=250000)  # 5 %, below the limit
        make_tax_book_entry(organization=org, entry_date="2026-05-10", amount=250000)  # 3 %, below the limit alone
        return org

    def test_sections_below_the_limit_together_above(self):
        org = self.organization()
        rows = fop_taxes.obligations(org, 2026, on="2026-07-05")
        first, second = self.pick(rows, "single_tax", "I кв."), self.pick(rows, "single_tax", "II кв.")
        self.assertEqual(12500, first["amount"])  # 250 000 × 5 %
        # 500 000 − 400 000 = 100 000 at 15 % = 15 000; the other 150 000 at 3 % = 4 500
        self.assertEqual((19500, 250000), (second["amount"], second["base"]))
        self.assertEqual([(100000, 15), (150000, 3)], sorted((i, r) for i, r in second["parts"]))
        self.assertEqual(second["amount"], self.declaration(org, 2026, 2)["R014G3"])  # the declaration says the same

    def test_report_shows_the_excess_over_all_the_sections(self):
        org = self.organization()
        result = ep_fop_return.execute({"organization": org, "year": 2026, "period_number": 2})[1]
        over = {r["group"]: r["value"] for r in result if r.get("indicator") == "Перевищення ліміту"}
        tax = {r["group"]: r["value"] for r in result if r.get("indicator") == "ЄП за квартал"}
        self.assertEqual({"ep_group_3_5pct": 0, "ep_group_3_3pct": 100000}, over)
        self.assertEqual(19500, tax["ep_group_3_3pct"])

    def test_reminder_counts_the_whole_year_income_and_names_the_excess(self):
        org = self.organization()
        (event,) = fop_reminders.limit_events(org, date(2026, 7, 5))
        self.assertIn("fop-limit", event["key"])
        self.assertIn("125 %", event["text"])
        self.assertIn("Перевищення", event["text"])
        self.assertIn("15 %", event["text"])
