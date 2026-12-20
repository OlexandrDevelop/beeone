# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3039: the single tax parameters of 2025, the XML of the 2025 declaration with the military levy lines for the groups
1, 2 and 3, a missing parameter is a clear error, and the payment schedule of the 3rd group equals the declaration
(the rate by month, 15 % on the excess over the limit, ПКУ п. 293.3, 293.4; пп. 16¹ підр. 1 розд. XX ПКУ)."""

import random
from datetime import date

import frappe

from beeone_app.company.tax_parameters import SEED_DATE_2025, SEED_RECORDS_2025, seed_general_tax_parameters, tax_parameter
from beeone_app.tax_reporting import fop_taxes, xml_export
from beeone_app.tax_reporting.blanks.forms import ep_fop as blank
from beeone_app.tax_reporting.xml_forms import profit_return as common
from beeone_app.tax_reporting.report.ep_fop_return import ep_fop_return
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.tax_reporting import make_reporting_setting, make_tax_book_entry
from beeone_app.tests.reports.dataset import make_report_policy
from beeone_app.tests.tax_reporting import test_xml_profit

PARAMETERS_2026 = {"min_wage": 8647, "living_wage": 3328, "ssc_rate": 22, "military_levy_ep12_share": 10,
                   "military_levy_ep3_rate": 1, "ep1_rate": 10, "ep2_rate": 20, "ep3_rate_no_vat": 5, "ep3_rate_vat": 3,
                   "ep1_income_limit": 1444000, "ep2_income_limit": 7211000, "ep3_income_limit": 10091000}


def org_parameter(org, name, value, valid_from):
    """An organization record written directly (the register validation forbids the council rates of the others)."""
    doc = frappe.get_doc({"doctype": "Tax Parameter", "parameter": name, "value": value, "valid_from": valid_from,
                          "organization": org})
    doc.set_new_name()
    doc.db_insert()


class TestFop2025(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        seed_general_tax_parameters(SEED_RECORDS_2025, SEED_DATE_2025)
        self.kved = test_xml_profit.TestXmlProfit.make_kved()

    def fop(self, tax_system, valid_from="2025-01-01", vat_payer=0, **extra):
        org = make_organization(legal_entity_kind="individual_entrepreneur", main_kved=self.kved.name,
                                **({"vat_number": "".join(random.choice("123456789") for _ in range(12))} if vat_payer else {}),
                                legal_address="Україна, 03062, місто Київ, вул. Тестова, 1, кв. 2", **extra).name
        make_reporting_setting(organization=org, tax_office_code="2657", tax_office_name="ГУ ДПС у м. Києві")
        make_report_policy(organization=org, tax_system=tax_system, vat_payer=vat_payer, ssc_self_payer=0,
                           vat_return_periodicity="month" if vat_payer else None,
                           single_tax_rate=(3 if vat_payer else 5) if tax_system == "simplified_3" else None,
                           comment="пільга", valid_from=valid_from)
        return org

    def files(self, doc):
        files = xml_export.report_files(doc, fill_date=frappe.utils.getdate("2026-01-20"))
        return [(name, *xml_export.parse(data)) for name, data in files]

    def pick(self, rows, kind, label_part):
        (row,) = [r for r in rows if r["charge_kind"] == kind and r["period_label"].startswith(label_part)]
        return row

    # ------------------------------------------------------------------ AC1: the parameters of 2025

    def test_parameters_of_2025_are_seeded(self):
        expected = {"ep1_rate": 10, "ep2_rate": 20, "ep3_rate_no_vat": 5, "ep3_rate_vat": 3, "ssc_rate": 22,
                    "military_levy_ep12_share": 10, "military_levy_ep3_rate": 1, "min_wage": 8000, "living_wage": 3028,
                    "ep1_income_limit": 1336000, "ep2_income_limit": 6672000, "ep3_income_limit": 9336000}
        got = {name: tax_parameter(name, None, date(2025, 12, 31)) for name in expected}
        self.assertEqual(expected, {name: float(value) for name, value in got.items()})
        seed_general_tax_parameters(SEED_RECORDS_2025, SEED_DATE_2025)  # idempotent
        self.assertEqual(1, frappe.db.count("Tax Parameter", {"parameter": "ep2_rate", "valid_from": "2025-01-01",
                                                              "organization": ["is", "not set"]}))

    def test_year_2025_calculation_groups_one_and_two(self):
        one, two = self.fop("simplified_1"), self.fop("simplified_2")
        row1 = {r["indicator"]: r["value"] for r in ep_fop_return.execute(
            {"organization": one, "year": 2025, "period_number": 4})[1] if r.get("indicator")}
        row2 = {r["indicator"]: r["value"] for r in ep_fop_return.execute(
            {"organization": two, "year": 2025, "period_number": 4})[1] if r.get("indicator")}
        self.assertEqual((302.8, 3633.6), (row1["Ставка групи 1 за місяць"], row1["ЄП за рік"]))  # 10 % × 3 028 × 12
        self.assertEqual((1600, 19200), (row2["Ставка групи 2 за місяць"], row2["ЄП за рік"]))  # 20 % × 8 000 × 12
        month = fop_taxes.obligations(two, 2025, on="2025-01-10")
        self.assertEqual((1600, 800), (self.pick(month, "single_tax", "січень")["amount"],
                                       self.pick(month, "military_levy", "січень")["amount"]))  # 10 % × 8 000

    def test_xml_2025_groups_one_and_two_have_the_levy_lines(self):
        one, two = self.fop("simplified_1"), self.fop("simplified_2")
        rows = [("ep_group_1", str(i), v) for i, v in enumerate(
            [1, 12, 0, 500000, 0, 0, 0, 0, 302.8, 0, 3633.6, 3633.6, 0, 0, 0], 1)]
        ((_n, xsd, head, body),) = self.files(test_xml_profit.report("ep_fop", rows, one, "year", 2025, 1, period_to="2025-12-31"))
        self.assertEqual(("F0103407.xsd", "5"), (xsd, head["PERIOD_TYPE"]))
        self.assertEqual(("1", "1", "9600.00"), (body["R08G1"], body["R08G12"], body["R022G3"]))  # 12 × 8 000 × 10 %
        rows = [("ep_group_2", str(i), v) for i, v in enumerate(
            [2, 12, 0, 900000, 0, 0, 0, 0, 0, 1600, 19200, 19200, 0, 0, 0], 1)]
        ((_n, xsd, _h, body),) = self.files(test_xml_profit.report("ep_fop", rows, two, "year", 2025, 1, period_to="2025-12-31"))
        self.assertEqual(("F0103407.xsd", "9600.00"), (xsd, body["R022G3"]))

    def test_xml_2025_third_group_has_the_levy_lines(self):
        org = self.fop("simplified_3")
        rows = [("ep_group_3_5pct", str(i), v) for i, v in enumerate(
            [3, 12, 0, 1200000, 800000, 400000, 5, 20000, 0, 0, 0, 15000, 1200000, 0, 20000], 1)]
        ((_n, xsd, _h, body),) = self.files(test_xml_profit.report("ep_fop", rows, org, "quarter", 2025, 4, period_to="2025-12-31"))
        self.assertEqual("F0103309.xsd", xsd)
        self.assertEqual(("12000.00", "8000.00", "4000.00"), (body["R023G3"], body["R024G3"], body["R025G3"]))
        self.assertEqual("60000.00", body["R011G3"])

    # ------------------------------------------------------------------ AC2: a missing parameter is an error

    def test_missing_levy_parameter_stops_the_xml_with_its_name(self):
        org = self.fop("simplified_2")
        frappe.db.delete("Tax Parameter", {"parameter": "military_levy_ep12_share"})
        rows = [("ep_group_2", str(i), v) for i, v in enumerate(
            [2, 12, 0, 900000, 0, 0, 0, 0, 0, 1600, 19200, 19200, 0, 0, 0], 1)]
        with self.assertRaises(xml_export.XmlExportError) as ctx:
            self.files(test_xml_profit.report("ep_fop", rows, org, "year", 2025, 1, period_to="2025-12-31"))
        self.assertIn("„military_levy_ep12_share“ на 01.01.2025", str(ctx.exception))

    def test_missing_rate_names_the_parameter_in_the_report(self):
        org = self.fop("simplified_2")
        frappe.db.delete("Tax Parameter", {"parameter": "ep2_rate"})
        with self.assertRaises(frappe.ValidationError) as ctx:
            ep_fop_return.execute({"organization": org, "year": 2025, "period_number": 4})
        self.assertIn("«ep2_rate» on 01.01.2025", str(ctx.exception))

    # ------------------------------------------------------------------ AC3: the schedule equals the declaration

    def declaration(self, org, year, quarter):
        """Lines of the declaration blank (R014G3 — to pay for the quarter) built from the report rows."""
        rows = [frappe._dict(section=r["group"], row_code=r["line"], value=r["value"])
                for r in ep_fop_return.execute({"organization": org, "year": year, "period_number": quarter})[1]
                if r.get("line") and r.get("group")]
        values = blank.form_values(frappe._dict(rows=rows, periodicity="quarter", period_number=quarter))
        return common.numbers(values)

    def test_schedule_rate_by_month_not_the_last_month(self):
        for name, value in PARAMETERS_2026.items():
            if not frappe.db.exists("Tax Parameter", {"parameter": name, "valid_from": "2026-01-01",
                                                      "organization": ["is", "not set"]}):
                frappe.get_doc({"doctype": "Tax Parameter", "parameter": name, "value": value,
                                "valid_from": "2026-01-01"}).insert(ignore_permissions=True)
        org = self.fop("simplified_3", valid_from="2026-01-01", vat_payer=0)
        frappe.db.set_value("Organization", org, "vat_number", "".join(random.choice("123456789") for _ in range(12)))
        make_report_policy(organization=org, tax_system="simplified_3", vat_payer=1, vat_return_periodicity="month",
                           ssc_self_payer=0, single_tax_rate=3,
                           comment="пільга", valid_from="2026-02-01")  # registered as a VAT payer in February
        for month in (1, 2, 3):
            make_tax_book_entry(organization=org, entry_date=f"2026-{month:02d}-10", amount=100000)
        tax = self.pick(fop_taxes.obligations(org, 2026, on="2026-04-05"), "single_tax", "I кв.")
        self.assertEqual(11000, tax["amount"])  # 100 000 × 5 % (January) + 200 000 × 3 % (February, March), not 9 000
        self.assertEqual(300000, tax["base"])
        self.assertEqual(tax["amount"], self.declaration(org, 2026, 1)["R014G3"])

    def test_schedule_income_over_the_limit_at_15_percent(self):
        for name, value in PARAMETERS_2026.items():
            if not frappe.db.exists("Tax Parameter", {"parameter": name, "valid_from": "2026-01-01",
                                                      "organization": ["is", "not set"]}):
                frappe.get_doc({"doctype": "Tax Parameter", "parameter": name, "value": value,
                                "valid_from": "2026-01-01"}).insert(ignore_permissions=True)
        org = self.fop("simplified_3", valid_from="2026-01-01", vat_payer=0)
        org_parameter(org, "ep3_income_limit", 400000, "2026-01-01")
        make_tax_book_entry(organization=org, entry_date="2026-02-10", amount=300000)
        make_tax_book_entry(organization=org, entry_date="2026-05-10", amount=200000)
        rows = fop_taxes.obligations(org, 2026, on="2026-07-05")
        first, second = self.pick(rows, "single_tax", "I кв."), self.pick(rows, "single_tax", "II кв.")
        self.assertEqual(15000, first["amount"])  # 300 000 × 5 %
        # 500 000 − limit 400 000 = 100 000 at 15 % = 15 000, the other 100 000 of the quarter at 5 % = 5 000
        self.assertEqual((20000, 200000), (second["amount"], second["base"]))
        self.assertEqual([(100000, 5), (100000, 15)], [(i, r) for i, r in second["parts"]])
        self.assertIn("15 %", fop_taxes.explain(second))
        self.assertEqual(second["amount"], self.declaration(org, 2026, 2)["R014G3"])
        self.assertEqual(2000, self.pick(rows, "military_levy", "II кв.")["amount"])  # the levy: 1 % of all the income

    # ------------------------------------------------------------------ AC1: the 3rd group of 2025 (NPS-1)

    def test_year_2025_third_group_calculation_schedule_and_xml(self):
        org = self.fop("simplified_3")
        for month, amount in (("2025-02-10", 100000), ("2025-05-10", 150000), ("2025-08-10", 200000),
                              ("2025-11-10", 150000), ("2025-12-10", 100000)):
            make_tax_book_entry(organization=org, entry_date=month, amount=amount)
        result = ep_fop_return.execute({"organization": org, "year": 2025, "period_number": 4})[1]
        lines = {r["indicator"]: r["value"] for r in result if r.get("indicator")}
        self.assertEqual((700000, 450000, 250000, 5, 12500), (
            lines["Дохід наростаючим підсумком"], lines["Дохід попередніх періодів"], lines["Дохід поточного кварталу"],
            lines["Ставка ЄП, %"], lines["ЄП за квартал"]))
        rows = fop_taxes.obligations(org, 2025, on="2026-01-05")
        tax, levy = self.pick(rows, "single_tax", "IV кв."), self.pick(rows, "military_levy", "IV кв.")
        self.assertEqual((250000, 5, 12500, date(2026, 2, 19)), (tax["base"], tax["rate"], tax["amount"], tax["deadline"]))
        self.assertEqual((250000, 1, 2500), (levy["base"], levy["rate"], levy["amount"]))  # 1 % of the quarter income
        self.assertEqual(tax["amount"], self.declaration(org, 2025, 4)["R014G3"])
        report_rows = [(r["group"], r["line"], r["value"]) for r in result if r.get("line") and r.get("group")]
        ((_n, xsd, _h, body),) = self.files(test_xml_profit.report("ep_fop", report_rows, org, "quarter", 2025, 4,
                                                                   period_to="2025-12-31"))
        self.assertEqual("F0103309.xsd", xsd)
        self.assertEqual(("7000.00", "4500.00", "2500.00"), (body["R023G3"], body["R024G3"], body["R025G3"]))
        self.assertEqual(("700000.00", "12500.00"), (body["R008G3"], body["R014G3"]))
