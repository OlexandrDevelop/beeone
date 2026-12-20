# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3033 (docs/звітність/звіт-пдфо-вз-есв.md, Додаток 4ДФ):

- AC1 the row of an employee with the PSP has the «Ознака соціальної пільги» (01..04, ПКУ 169.1, наказ Мінфіну № 4) in the
  report and in the XML (column 8);
- AC2 dividends: «виплачено» is the GROSS of the net paid, the PIT and the military levy are withheld only with a payout.
"""

import datetime
from unittest import mock

import frappe

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.report.unified_tax_calculation import appendix_4df
from beeone_app.tax_reporting.report.unified_tax_calculation import unified_tax_calculation as utc
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.counterparties import make_counterparty
from beeone_app.tests.factories.ledger import make_dividend_accrual
from beeone_app.tests.factories.payroll import make_employee_history, make_individual, make_tax_id
from beeone_app.tests.payroll.test_t2830_pit_ssc import _ensure
from beeone_app.tests.tax_reporting.test_t2831_tax_calc_pit import FILL, TestT2831TaxCalcPit, _accrual

AUGUST = (datetime.date(2026, 8, 1), datetime.date(2026, 8, 31))


class TestT3033Psp(TestT2831TaxCalcPit):
    def setUp(self):
        super().setUp()
        for parameter, value in (("living_wage", 3328), ("psp_share", 50), ("psp_income_multiplier", 1.4)):
            _ensure(parameter, "2026-01-01", value)  # PSP 1 664, the limit 4 660

    def _row(self, category=None, amount=4500):
        org, emp, ind = self._setup_org()
        frappe.db.set_value("Employee History", {"employee": emp}, "employment_type", "main")
        if category:
            person = frappe.get_doc("Individual", ind.name)
            person.append("psp_applications", {"category": category, "children": 2 if "children" in category else 0,
                                               "valid_from": "2026-01-01"})
            person.save(ignore_permissions=True)
        _accrual(org, emp, "2026-08-31", amount)
        rows = [r for r in utc.salary_rows(org, *AUGUST, "tax_calc_pit") if r["income_code"] == "101"]
        self.assertEqual(len(rows), 1, rows)
        return org, rows[0]

    def test_the_employee_with_psp_has_the_benefit_code_in_the_report_and_the_xml(self):
        org, row = self._row("base", 4500)
        self.assertEqual(row["accrued"], 4500)
        self.assertEqual(row["social_benefit_code"], "01")
        # PIT = (4 500 − 1 664) × 18 % = 510.48 — the PSP is really applied
        self.assertEqual(row["pit_accrued"], 510.48)
        report = self._report(org, "tax_calc_pit", 8)
        report.fill_all()
        files = xml_export.report_files(report, FILL)
        self.assertTrue(files)
        from beeone_app.tax_reporting.xml_forms import tax_calc_pit as xml

        doc = frappe.get_doc("Regulated Report", report.name)
        columns = xml.appendix_4(doc, [row])
        self.assertEqual(list(columns["T1RXXXXG08"].values()), ["01"])

    def test_the_codes_follow_the_category(self):
        for category, code in (("children", "02"), ("increased", "03"), ("children_increased", "03"),
                               ("maximum", "04")):
            _org, row = self._row(category, 2000)
            self.assertEqual(row["social_benefit_code"], code, category)

    def test_no_code_without_application_or_over_the_limit(self):
        _org, row = self._row(None, 4500)
        self.assertFalse(row.get("social_benefit_code"))
        _org, row = self._row("base", 5000)  # over the limit 4 660 (ПКУ 169.4.1): the PSP is not applied
        self.assertFalse(row.get("social_benefit_code"))


class TestT3033Dividends(TestT2831TaxCalcPit):
    START, END = datetime.date(2026, 3, 1), datetime.date(2026, 3, 31)

    def _founder(self):
        founder = make_counterparty(counterparty_kind="individual")
        return founder.name

    def _accrue(self, org, founder, day="2026-03-10"):
        doc = make_dividend_accrual(organization=org, posting_date=day, founders=[
            {"founder": founder, "share": 100, "amount": 10000, "pit_rate": 5, "military_levy_rate": 5}])
        doc.submit()
        return doc

    def _amounts(self, org, founder, paid_net):
        real = frappe.get_all

        def get_all(doctype, *args, **kwargs):
            if doctype == "Bank Payment":
                return [frappe._dict(counterparty=founder, document_amount=paid_net)] if paid_net else []
            if doctype == "Cash Payment":
                return []
            return real(doctype, *args, **kwargs)

        with mock.patch.object(appendix_4df.frappe, "get_all", side_effect=get_all):
            return appendix_4df.dividend_amounts(org, self.START, self.END)[founder]

    def test_accrual_without_payout_withholds_nothing(self):
        org = make_organization().name
        founder = self._founder()
        self._accrue(org, founder)
        item = self._amounts(org, founder, 0)
        self.assertEqual((item["accrued"], item["pit"], item["military_levy"]), (10000, 500, 500))
        self.assertEqual((item["paid"], item["pit_withheld"], item["military_levy_withheld"]), (0, 0, 0))
        with mock.patch.object(appendix_4df, "dividend_amounts", return_value={founder: item}):
            row = appendix_4df.dividend_rows(org, self.START, self.END)[0]
        self.assertEqual((row["pit_accrued"], row["pit_withheld"], row["military_levy_withheld"]), (500, 0, 0))

    def test_paid_is_the_gross_of_the_net_payout(self):
        org = make_organization().name
        founder = self._founder()
        self._accrue(org, founder)
        item = self._amounts(org, founder, 9000)  # the net of 10 000 − 5 % − 5 %
        self.assertEqual((item["paid"], item["pit_withheld"], item["military_levy_withheld"]), (10000, 500, 500))
        part = self._amounts(org, founder, 4500)  # a half
        self.assertEqual((part["paid"], part["pit_withheld"], part["military_levy_withheld"]), (5000, 250, 250))

    def test_the_payout_of_an_earlier_accrual_uses_its_rates(self):
        org = make_organization().name
        founder = self._founder()
        self._accrue(org, founder, "2026-02-10")
        item = self._amounts(org, founder, 9000)
        self.assertEqual((item["accrued"], item["paid"], item["pit_withheld"]), (0, 10000, 500))
