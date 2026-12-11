# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The XML of the profit tax declaration (J0100129 + РІ J0111829), the single tax declarations of a legal entity
(J0103509) and of an entrepreneur (F0103309 / F0103407), the property and income declaration (F0100215 + Ф2 F0121415)
and the excise declaration (J0209513): each report is built, validated by the official XSD of ДПС (the builder does it)
and its key elements are checked."""

import frappe

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.data import report_kinds
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_economic_activity, make_organization, make_responsible_person
from beeone_app.tests.factories.payroll import make_employee, make_individual
from beeone_app.tests.factories.tax_reporting import make_reporting_setting, make_tax_parameter

PROFIT = [("declaration", f"{i:02d}", v) for i, v in enumerate(
    [33926000, 120000, 5000, 34051000, 30100000, 2500000, 50000, 32650000, 1401000, 20000, 150000, 1271000, 228780, 0,
     228780, 150000, 78780, 300000], 1)] + [("adjustments", "loss_used", 100000)]


def report(kind, rows, organization, periodicity="quarter", year=2026, number=3, **extra):
    end = {"month": f"{year}-10-31", "year": f"{year}-12-31"}.get(periodicity) or \
        {1: f"{year}-03-31", 2: f"{year}-06-30", 3: f"{year}-09-30", 4: f"{year}-12-31"}[number]
    values = dict(
        doctype="Regulated Report", report_kind=kind, organization=organization, periodicity=periodicity, year=year,
        period_number=number, period_from=f"{year}-01-01", period_to=end, report_type="original",
        posting_date="2026-10-20", filed_on="2026-10-20", flags=frappe._dict(),
        rows=[frappe._dict(section=s, row_code=code, value=value, row_title=code, text_value="", formula="")
              for s, code, value in rows])
    return frappe._dict({**values, **extra})


def parameter(name, value, on):
    """The common (not organization) tax parameter on a date, made when the site has another value."""
    from beeone_app.company.tax_parameters import tax_parameter

    if tax_parameter(name, None, on) != value:
        if frappe.db.exists("Tax Parameter", {"parameter": name, "valid_from": on, "organization": ["is", "not set"]}):
            frappe.db.set_value("Tax Parameter", {"parameter": name, "valid_from": on}, "value", value)
        else:
            make_tax_parameter(parameter=name, value=value, valid_from=on)


class TestXmlProfit(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.kved = self.make_kved()
        self.org = make_organization(legal_address="Україна, 03062, місто Київ, вул.Чистяківська, будинок 23, офіс 3",
                                     phone="+38 (097) 622-32-82", email="office@example.com",
                                     main_kved=self.kved.name).name
        make_reporting_setting(organization=self.org, tax_office_code="2657",
                               tax_office_name="ГУ ДПС у м. Києві (Святошинський р-н)")
        self.head_tin = "3474613973"
        employee = make_employee(organization=self.org, individual=make_individual(tax_id=self.head_tin).name)
        make_responsible_person(organization=self.org, employee=employee.name, person_name="Владислав ЧОРНОБАЙ")

    @staticmethod
    def make_kved():
        """A class of KVED under a section and a group (the catalog wants a parent group)."""
        section = next((s for s in "UTSRQPONMLKJIHGFEDCBA" if not frappe.db.exists("Economic Activity", s)), None)
        section = make_economic_activity(code=section, title="Секція", is_group=1) if section else \
            frappe.get_doc("Economic Activity", "U")
        for n in range(10, 100):
            group, code = f"{n}.9", f"{n}.99"
            if not frappe.db.exists("Economic Activity", group) and not frappe.db.exists("Economic Activity", code):
                break
        make_economic_activity(code=group, title="Група", is_group=1, parent_kved=section.name)
        return make_economic_activity(code=code, title="Неспеціалізована оптова торгівля", parent_kved=group)

    def files(self, doc):
        files = xml_export.report_files(doc, fill_date=frappe.utils.getdate("2026-10-20"))
        return [(name, *xml_export.parse(data)) for name, data in files]

    # ------------------------------------------------------------ the profit tax

    def test_annual_profit_declaration_with_the_appendix_ri(self):
        (main_name, xsd, head, body), (ri_name, ri_xsd, ri_head, ri_body) = self.files(
            report("profit_return", PROFIT, self.org, "year", 2025, 1, period_to="2025-12-31"))
        self.assertEqual((xsd, ri_xsd), ("J0100129.xsd", "J0111829.xsd"))
        self.assertEqual((head["PERIOD_TYPE"], head["PERIOD_MONTH"], head["PERIOD_YEAR"]), ("5", "12", "2025"))
        self.assertEqual((body["HZ"], body["HY"], body["H02"], body["HZY"]), ("1", "1", "1", "2025"))
        self.assertEqual((body["HKVED"], body["HSTI"], body["HZIP"]), (self.kved.code, "ГУ ДПС у м. Києві (Святошинський р-н)", "03062"))
        self.assertEqual((body["R001G3"], body["R002G3"], body["R003G3"], body["R004G3"]),
                         ("34051000", "1401000", "-130000", "1271000"))
        self.assertEqual((body["R006G1"], body["R006G3"], body["R017G3"], body["R018G3"], body["R019G3"]),
                         ("18.00", "228780", "228780", "150000", "78780"))
        self.assertNotIn("R016G3", body)
        self.assertEqual((body["HD6"], body["HKBOS"], body["HFILL"]), ("1", self.head_tin, "20102026"))
        self.assertEqual(head["LINKED_DOCS"]["DOC"][0]["FILENAME"], ri_name)
        self.assertEqual((ri_body["R001G3"], ri_body["R002G3"], ri_body["R003G3"], ri_body["R0324G3"]),
                         ("20000", "150000", "-130000", "100000"))
        self.assertEqual((ri_body["HY"], ri_body["HTIN"], ri_head["C_DOC_SUB"]), ("1", body["HTIN"], "118"))
        self.assertTrue(main_name.startswith("2657") and "J0100129" in main_name and main_name.endswith("51220252657.xml"))

    def test_half_year_without_differences_is_the_declaration_alone(self):
        rows = [r for r in PROFIT if r[1] not in ("10", "11", "loss_used")]
        files = self.files(report("profit_return", rows, self.org, "quarter", 2026, 2))
        self.assertEqual(len(files), 1)
        name, _xsd, head, body = files[0]
        # the 2nd quarter of a cumulative declaration is «півріччя»: PERIOD_TYPE 3, HHY, the base period a quarter
        self.assertEqual((head["PERIOD_TYPE"], head["PERIOD_MONTH"]), ("3", "6"))
        self.assertEqual((body["HHY"], body["H01"]), ("1", "1"))
        self.assertNotIn("HD6", body)
        self.assertNotIn("R003G3", body)
        self.assertTrue(name.endswith("30620262657.xml"))

    def test_a_reduction_of_the_tax_needs_the_appendix_zp(self):
        rows = [(s, c, 5000 if c == "14" else v) for s, c, v in PROFIT]
        with self.assertRaises(xml_export.XmlExportError) as caught:
            xml_export.report_files(report("profit_return", rows, self.org, "year", 2025, 1, period_to="2025-12-31"))
        self.assertIn("ЗП", str(caught.exception))

    def test_a_period_before_the_version_is_not_exported(self):
        # v26 (J0100126) is the first version BeeOne has: from the periods ending 01.04.2024
        with self.assertRaises(xml_export.XmlExportError):
            xml_export.report_files(report("profit_return", PROFIT, self.org, "quarter", 2024, 1))

    # ------------------------------------------------------------ the single tax

    def test_single_tax_legal_entity_without_the_military_levy(self):
        parameter("military_levy_ep3_rate", 1, "2026-01-01")
        rows = [("declaration", str(i), v) for i, v in enumerate([1, 2500000, 1600000, 900000, 3, 27000, 20000, 7000, 3, 0], 1)]
        ((name, xsd, head, body),) = self.files(report("ep_llc", rows, self.org, "quarter", 2026, 3))
        self.assertEqual((xsd, head["PERIOD_TYPE"], head["PERIOD_MONTH"]), ("J0103509.xsd", "4", "9"))
        self.assertEqual((body["HNY"], body["HZ"], body["H3KV"], body["HKVED"]), ("1", "1", "1", self.kved.code))
        self.assertEqual((body["R001G3"], body["R005G3"], body["R006G3"], body["R008G3"]),
                         ("2500000.00", "2500000.00", "75000.00", "75000.00"))
        self.assertEqual((body["R009G3"], body["R010G3"], body["R012G3"]), ("48000.00", "27000.00", "27000.00"))
        # section V is for the entrepreneurs only (пп. 1.2, 1.3 п. 16¹ підрозд. 10 розд. XX ПКУ, footnote 4 of the form)
        for line in ("R019G3", "R020G3", "R021G3", "R019G4", "R020G4", "R021G4"):
            self.assertNotIn(line, body)
        self.assertNotIn("R001G4", body)
        self.assertTrue(name.endswith("40920262657.xml"))

    def test_single_tax_entrepreneur_third_group_is_quarterly(self):
        fop = self.entrepreneur()
        parameter("military_levy_ep3_rate", 1, "2026-01-01")
        rows = [("ep_group_3_5pct", str(i), v) for i, v in enumerate(
            [3, 9, 2, 1200000, 800000, 400000, 5, 20000, 0, 0, 0, 15000, 1200000, 0, 20000], 1)]
        ((_name, xsd, head, body),) = self.files(report("ep_fop", rows, fop, "quarter", 2026, 3))
        self.assertEqual((xsd, head["PERIOD_TYPE"], head["TIN"]), ("F0103309.xsd", "4", body["HTIN"]))
        self.assertEqual((body["H3KV"], body["HNACTL"], body["T1RXXXXG1S"], body["T1RXXXXG2S"]),
                         ("1", "2", {1: self.kved.code}, {1: "Неспеціалізована оптова торгівля"}))
        self.assertEqual((body["R006G3"], body["R008G3"], body["R011G3"], body["R012G3"], body["R013G3"], body["R014G3"]),
                         ("1200000.00", "1200000.00", "60000.00", "60000.00", "40000.00", "20000.00"))
        self.assertEqual((body["R023G3"], body["R024G3"], body["R025G3"]), ("12000.00", "8000.00", "4000.00"))
        self.assertEqual(body["HBOS"], "Тестовий Підприємець")

    def test_single_tax_entrepreneur_second_group_is_annual(self):
        fop = self.entrepreneur()
        for name, value in (("military_levy_ep12_share", 10), ("min_wage", 8647)):
            parameter(name, value, "2026-01-01")
        rows = [("ep_group_2", str(i), v) for i, v in enumerate(
            [2, 12, 0, 900000, 0, 0, 0, 0, 0, 1600, 19200, 19200, 0, 0, 0], 1)]
        ((_name, xsd, head, body),) = self.files(report("ep_fop", rows, fop, "year", 2026, 1))
        self.assertEqual((xsd, head["PERIOD_TYPE"], head["PERIOD_MONTH"], body["HY"]), ("F0103407.xsd", "5", "12", "1"))
        self.assertEqual((body["R003G3"], body["R03G1"], body["R03G4"], body["R008G3"]),
                         ("900000.00", "1600.00", "1600.00", "900000.00"))
        self.assertEqual((body["R08G1"], body["R08G12"], body["R022G3"]), ("1", "1", "10376.40"))

    def entrepreneur(self):
        fop = make_organization(legal_entity_kind="individual_entrepreneur", main_kved=self.kved.name,
                                legal_address="Україна, 03062, місто Київ, вул. Тестова, 1, кв. 2").name
        make_reporting_setting(organization=fop, tax_office_code="2657", tax_office_name="ГУ ДПС у м. Києві")
        return fop

    # ------------------------------------------------------------ the property and income declaration

    def test_property_income_declaration_with_the_appendix_f2(self):
        fop = self.entrepreneur()
        rows = [("declaration", str(i), v) for i, v in enumerate(
            [500000, 200000, 0, 300000, 18, 54000, 5, 15000, 40000, 14000, 15000, 1000], 1)]
        (_m, xsd, head, body), (f2_name, f2_xsd, f2_head, f2) = self.files(
            report("property_income_return", rows, fop, "year", 2026, 1))
        self.assertEqual((xsd, f2_xsd, head["PERIOD_TYPE"]), ("F0100215.xsd", "F0121415.xsd", "5"))
        self.assertEqual((body["HCITY"], body["HSTREET"], body["HZIP"]), ("місто Київ", "вул. Тестова, 1, кв. 2", "03062"))
        self.assertEqual((body["H01"], body["H03"], body["H07"], body["HD2"]), ("1", "1", "1", "1"))
        self.assertEqual((body["R010G3"], body["R010G6"], body["R01011G3"], body["R01013G3"], body["R012G3"]),
                         ("301000.00", "14000.00", "300000.00", "1000.00", "301000.00"))
        self.assertEqual((body["R0201G3"], body["R0211G3"]), ("14000.00", "15000.00"))
        self.assertEqual(head["LINKED_DOCS"]["DOC"][0]["FILENAME"], f2_name)
        self.assertEqual((f2["R01G4"], f2["R01G7"], f2["R01G9"], f2["T1RXXXXG3S"]),
                         ("500000.00", "200000.00", "300000.00", {1: self.kved.code}))
        self.assertEqual((f2["R011G3"], f2["R012G3"], f2["R014G3"], f2["R021G3"], f2["R023G3"]),
                         ("54000.00", "40000.00", "14000.00", "15000.00", "15000.00"))

    # ------------------------------------------------------------ the excise tax

    def test_excise_declaration_of_a_retail_seller(self):
        doc = report("excise_return", [("declaration", "Д1", 4500.4), ("declaration", "Д2", 0)], self.org, "month",
                     2026, 10, period_from="2026-10-01")
        ((name, xsd, head, body),) = self.files(doc)
        self.assertEqual((xsd, head["PERIOD_TYPE"], head["PERIOD_MONTH"]), ("J0209513.xsd", "1", "10"))
        self.assertEqual((body["HZM"], body["HZY"], body["R500100G4"], body["H00G8"]), ("10", "2026", "4500", "1"))
        self.assertNotIn("R500200G4", body)
        self.assertEqual((body["HDATE1"], body["HKBOS"]), ("20102026", self.head_tin))
        self.assertIn("J0209513", name)

    def test_the_excise_kind_is_the_excise_declaration(self):
        kind = report_kinds.BY_CODE["excise_return"]
        self.assertEqual((kind["form_code"], kind["form_sub"], kind["form_version"], kind["xsd_name"]),
                         ("J02", "095", "13", "J0209513.xsd"))

    # ------------------------------------------------------------ the blanks of 2025 with the military levy

    def test_the_blank_of_2025_prints_no_military_levy_of_a_legal_entity(self):
        from beeone_app.tax_reporting.blanks import values
        from beeone_app.tax_reporting.blanks.forms import ep_llc

        parameter("military_levy_ep3_rate", 1, "2026-01-01")
        rows = [("declaration", str(i), v) for i, v in enumerate([1, 2500000, 1600000, 900000, 3, 27000, 20000, 7000, 3, 0], 1)]
        doc = report("ep_llc", rows, self.org, "quarter", 2026, 3)
        ((sheet, cells, _extra),) = ep_llc.pages(doc, values.header(doc))
        self.assertIn("R025G3", sheet["names"])  # the 2025 blank: section V, lines 19–25
        self.assertFalse(any(cells.get(line) for line in ("R019G3", "R020G3", "R021G3")))
        edrpou = frappe.db.get_value("Organization", self.org, "edrpou")
        self.assertEqual(cells["HTIN_1"], edrpou[0])

    def test_the_blank_of_2025_prints_the_military_levy_of_an_entrepreneur(self):
        from beeone_app.tax_reporting.blanks import values
        from beeone_app.tax_reporting.blanks.forms import ep_fop

        fop = self.entrepreneur()
        for name, value in (("military_levy_ep12_share", 10), ("min_wage", 8647)):
            parameter(name, value, "2026-01-01")
        rows = [("ep_group_2", str(i), v) for i, v in enumerate(
            [2, 12, 0, 900000, 0, 0, 0, 0, 0, 1600, 19200, 19200, 0, 0, 0], 1)]
        doc = report("ep_fop", rows, fop, "year", 2026, 1)
        ((sheet, cells, _extra),) = ep_fop.pages(doc, values.header(doc))
        self.assertIn("R029G3", sheet["names"])  # the 2025 blank: section VIII
        self.assertEqual((cells["R08G1"], cells["R08G12"], cells["R022G3"]), ("X", "X", "10 376,40"))
