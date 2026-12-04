"""The regulated reports of the user's 1С that HiveFirm did not have (tax_reporting/forms, 2026-11-24): the catalog of
«Усі звіти», the kinds and their generators (Ф3, Ф4, 10-ПОІ norm), the creation of a report for any period."""

import frappe

from beeone_app.tax_reporting.data import report_kinds
from beeone_app.tax_reporting.forms import cash_flow, equity, staff
from beeone_app.tax_reporting.forms.catalog import CATALOG, GROUPS
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.ledger import make_ledger_entry


class TestCatalog(HiveFirmTestCase):
    def test_every_report_of_1c_has_a_place(self):
        sources = [row[2] for row in CATALOG if row[2]]
        self.assertEqual(len(sources), 36, "the 36 reports of Справочник.РегламентированныеОтчеты")
        codes = {row["code"] for row in report_kinds.PREDEFINED}
        for group, title, _source, kind, note, route in CATALOG:
            self.assertIn(group, GROUPS)
            self.assertTrue(kind or route or note, title)
            if kind:
                self.assertIn(kind, codes, title)

    def test_kinds_are_on_the_site(self):
        report_kinds.ensure_predefined()
        for code in ("fin_cash_flow", "fin_equity", "fin_notes", "excise_return", "hire_notice", "stat_disabled",
                     "stat_vacancies", "stat_services", "stat_prices_industry"):
            self.assertTrue(frappe.db.exists("Report Kind", {"code": code}), code)
        self.assertEqual(frappe.db.get_value("Report Kind", {"code": "fin_statement"}, "generator"),
                         "beeone_app.tax_reporting.forms.fin_statement")

    def test_catalog_api(self):
        from beeone_app.tax_reporting.page.regulated_reporting.regulated_reporting import catalog

        report_kinds.ensure_predefined()
        groups = catalog(make_organization().name)
        self.assertEqual(sum(len(g["items"]) for g in groups), len(CATALOG))
        cash = next(i for g in groups for i in g["items"] if i["kind"] == "fin_cash_flow")
        self.assertEqual((cash["count"], cash["periodicity"]), (0, "year"))


class TestCashFlowAndEquity(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name
        entry = lambda dr, cr, amount, day="2026-03-10": make_ledger_entry(dr, cr, amount, self.org, day)  # noqa: E731
        entry("311", "361", 12000)       # paid by a customer
        entry("631", "311", 7000)        # paid to a supplier
        entry("661", "311", 2000)        # wages
        entry("311", "312", 500)         # between the cash accounts: no flow
        entry("311", "401", 1000, "2025-12-20")  # the capital paid before the year
        entry("79", "441", 4000, "2026-12-31")   # the profit of the year

    def test_cash_flow_lines(self):
        v = cash_flow.compute(self.org, "2026-01-01", "2026-12-31")
        self.assertEqual((v["3000"], v["3100"], v["3105"]), (12, 7, 2))
        self.assertEqual(v["3195"], 3)
        self.assertEqual(v["3405"], 1)
        self.assertEqual(v["3415"], v["3405"] + v["3400"] + v["3410"])

    def test_equity_columns(self):
        m = equity.matrix(self.org, "2026-01-01", "2026-12-31")
        self.assertEqual(m["4000"]["registered"], 1)
        self.assertEqual(m["4100"]["retained"], 4)
        self.assertEqual(m["4300"]["total"], 5)
        self.assertEqual(m["4290"]["total"], 0)


class TestStaffForms(HiveFirmTestCase):
    def test_norm_of_the_work_places(self):
        self.assertEqual([staff.norm_places(n) for n in (5, 8, 25, 26, 100)], [0, 1, 1, 1, 4])
