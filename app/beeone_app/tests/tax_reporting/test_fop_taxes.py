# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2882: the taxes of the sole proprietor (single tax, military levy, ESV for oneself) counted on the fly.

Sources: ПКУ п. 293.2, 293.3, 295.1, 295.3, пп. 16¹ розд. XX; Закон 2464-VI ч. 8 ст. 9.
"""

from datetime import date

import frappe

from beeone_app.tax_reporting import fop_taxes
from beeone_app.tax_reporting.report.ep_fop_return import ep_fop_return
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.tax_reporting import (
    make_budget_settlement_entry, make_tax_book_entry, make_tax_parameter)
from beeone_app.tests.reports.dataset import make_report_policy

VALUES = {"min_wage": 8647, "living_wage": 3328, "ssc_rate": 22, "military_levy_ep12_share": 10,
          "military_levy_ep3_rate": 1, "ep1_rate": 10, "ep2_rate": 20, "ep3_rate_no_vat": 5, "ep3_rate_vat": 3,
          "ep1_income_limit": 1444000, "ep2_income_limit": 7211000, "ep3_income_limit": 10091000}


class TestFopTaxes(BeeOneTestCase):
    def fop(self, tax_system, ssc=1, **rates):
        org = make_organization(legal_entity_kind="individual_entrepreneur").name
        for name, value in VALUES.items():  # the common records; the seed may be absent in a test site
            if not frappe.db.exists("Tax Parameter", {"parameter": name, "valid_from": "2026-01-01",
                                                      "organization": ["is", "not set"]}):
                make_tax_parameter(parameter=name, value=value, valid_from="2026-01-01")
        for name, value in rates.items():  # the council rate of the organization
            self.council_rate(org, name, value)
        make_report_policy(organization=org, tax_system=tax_system, vat_payer=0, ssc_self_payer=ssc,
                           single_tax_rate=5 if tax_system == "simplified_3" else None,
                           ssc_base_kind="minimum" if ssc else None, comment="" if ssc else "пільга")
        return org

    def council_rate(self, org, name, value):
        """The docs forbid an organization record of ep*_rate (the register validation), so it is written directly:
        the reader tax_parameter() honours a record of the organization all the same (T-2882 task contract)."""
        doc = frappe.get_doc({"doctype": "Tax Parameter", "parameter": name, "value": value,
                              "valid_from": "2026-01-01", "organization": org})
        doc.set_new_name()
        doc.db_insert()

    def pick(self, rows, kind, label_part):
        (row,) = [r for r in rows if r["charge_kind"] == kind and label_part in r["period_label"]]
        return row

    def test_third_group_fourth_quarter(self):
        org = self.fop("simplified_3")
        make_tax_book_entry(organization=org, entry_date="2026-11-10", amount=148000)
        make_tax_book_entry(organization=org, entry_date="2026-12-10", amount=100000)
        rows = fop_taxes.obligations(org, 2026, on="2027-01-05")
        tax, levy = self.pick(rows, "single_tax", "IV кв."), self.pick(rows, "military_levy", "IV кв.")
        self.assertEqual((12400, 2480, date(2027, 2, 19)), (tax["amount"], levy["amount"], tax["deadline"]))
        self.assertEqual(date(2026, 10, 1), tax["tax_period"])
        self.assertEqual(date(2027, 2, 19), levy["deadline"])
        report = ep_fop_return.execute({"organization": org, "year": 2026, "period_number": 4})[1]
        (line,) = [r for r in report if r.get("indicator") == "ЄП за квартал"]
        self.assertEqual(line["value"], tax["amount"])
        self.assertIn("248 000,00", fop_taxes.explain(tax))

    def test_third_group_only_ended_quarters(self):
        org = self.fop("simplified_3")
        rows = fop_taxes.obligations(org, 2026, on="2026-12-14")
        self.assertEqual(["I кв. 2026", "II кв. 2026", "III кв. 2026"],
                         [r["period_label"] for r in rows if r["charge_kind"] == "single_tax"])

    def test_second_group_default_and_council_rate(self):
        org = self.fop("simplified_2")
        rows = fop_taxes.obligations(org, 2026, on="2026-03-10")
        tax, levy = self.pick(rows, "single_tax", "березень"), self.pick(rows, "military_levy", "березень")
        self.assertEqual((1729.40, 864.70, date(2026, 3, 20)), (tax["amount"], levy["amount"], tax["deadline"]))
        self.assertEqual(3, len([r for r in rows if r["charge_kind"] == "single_tax"]))  # up to the current month
        org = self.fop("simplified_2", ep2_rate=15)
        tax = self.pick(fop_taxes.obligations(org, 2026, on="2026-03-10"), "single_tax", "березень")
        self.assertEqual(1297.05, tax["amount"])

    def test_first_group(self):
        org = self.fop("simplified_1")
        tax = self.pick(fop_taxes.obligations(org, 2026, on="2026-02-10"), "single_tax", "січень")
        self.assertEqual(332.80, tax["amount"])

    def test_missing_parameter(self):
        org = make_organization(legal_entity_kind="individual_entrepreneur").name
        make_report_policy(organization=org, tax_system="simplified_2", vat_payer=0, ssc_self_payer=0,
                           comment="пільга")
        frappe.db.delete("Tax Parameter", {"parameter": "ep2_rate"})
        with self.assertRaises(frappe.ValidationError) as ctx:
            fop_taxes.obligations(org, 2026, on="2026-01-10")
        self.assertIn("Не задано параметр „ep2_rate“", str(ctx.exception))

    def test_ssc_without_and_with_document(self):
        org = self.fop("simplified_3")
        row = self.pick(fop_taxes.obligations(org, 2026, on="2026-04-05"), "ssc_self", "I кв.")
        self.assertEqual((5707.02, date(2026, 4, 20)), (row["amount"], row["deadline"]))
        doc = frappe.get_doc({
            "doctype": "SSC Self Calculation", "organization": org, "posting_date": "2026-03-28",
            "posting_time": "10:00:00", "year": 2026, "quarter": 1, "base_kind": "minimum", "rate": 22,
            "total_amount": 5700, "payment_deadline": "2026-04-20",
            "months": [{"month": f"2026-{m:02d}-01", "base": 8647, "rate": 22, "amount": 1900} for m in (1, 2, 3)],
        }).insert(ignore_permissions=True)
        doc.submit()
        row = self.pick(fop_taxes.obligations(org, 2026, on="2026-04-05"), "ssc_self", "I кв.")
        self.assertEqual((5700, doc.name), (row["amount"], row["source"]))

    def test_ssc_not_for_non_payer(self):
        org = self.fop("simplified_3", ssc=0)
        rows = fop_taxes.obligations(org, 2026, on="2026-04-05")
        self.assertEqual([], [r for r in rows if r["charge_kind"] == "ssc_self"])

    def test_paid_reduces_due(self):
        org = self.fop("simplified_3")
        make_tax_book_entry(organization=org, entry_date="2026-11-10", amount=248000)
        make_budget_settlement_entry(organization=org, charge_kind="single_tax", tax_period="2026-10-01",
                                     accrued=0, paid=5000, date="2027-01-20")
        tax = self.pick(fop_taxes.obligations(org, 2026, on="2027-01-05"), "single_tax", "IV кв.")
        self.assertEqual((5000, 7400), (tax["paid"], tax["due"]))
