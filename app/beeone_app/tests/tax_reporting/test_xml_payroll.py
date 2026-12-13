# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The XML of the payroll reports (tax_reporting/xml_forms/tax_calc_pit.py, ssc_report.py, hire_notice.py): the monthly
package of the Податковий розрахунок (J0500110 v10 from 2025, J0500111 v11 from July 2026) with Д1, 4ДФ, Д5 linked both
ways, the months of a quarterly report, and the Повідомлення про прийняття працівника J3001005 — each checked by the
official XSD (xml_export.build)."""

import datetime
import json
from unittest.mock import patch

import frappe

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.xml_forms import hire_notice, tax_calc_pit
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization, make_responsible_person
from beeone_app.tests.factories.payroll import make_employee, make_individual, make_tax_id
from beeone_app.tests.factories.tax_reporting import make_reporting_setting

KATOTTG = "UA80000000000875983"
FILL = datetime.date(2026, 11, 20)


def _row(code, data):
    return frappe._dict(appendix_code=code, data=json.dumps(data))


class TestXmlPayroll(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization(legal_address=f"Україна, 03062, м. Київ, вул. Тестова, 1, {KATOTTG}").name
        make_reporting_setting(organization=self.org, tax_office_code="2657", tax_office_name="ГУ ДПС у м. Києві")
        boss = make_individual(last_name="Чорнобай", first_name="Владислав", middle_name="Іванович",
                               tax_id=make_tax_id(), documents=[])
        head = make_employee(organization=self.org, individual=boss.name)
        make_responsible_person(organization=self.org, employee=head.name, person_name="Владислав ЧОРНОБАЙ",
                                valid_from="2020-01-01")
        self.boss_tin = boss.tax_id
        self.woman = make_individual(last_name="Павлюк", first_name="Яна", middle_name="Михайлівна", gender="female",
                                     tax_id=make_tax_id(gender="female"), documents=[])
        self.man = make_individual(last_name="Крайн", first_name="Євгеній", middle_name="Едкарович",
                                   tax_id=make_tax_id(), documents=[])

    def _ssc(self, month, base_woman=12500, base_man=10000):
        return [
            {"tin": self.woman.tax_id, "full_name": "Павлюк Яна Михайлівна", "ssc_category": "1", "earning_type": month,
             "ssc_base": base_woman, "ssc_accrued": round(base_woman * 0.22, 2), "ssc_withheld": 0},
            {"tin": self.man.tax_id, "full_name": "Крайн Євгеній Едкарович", "ssc_category": "1", "earning_type": month,
             "ssc_base": base_man, "ssc_accrued": round(base_man * 0.22, 2), "ssc_withheld": 0},
        ]

    def _doc(self, kind, start, end, rows, periodicity="month", code="ЄСВ"):
        return frappe._dict(
            name=None, doctype="Regulated Report", organization=self.org, report_kind=kind, periodicity=periodicity,
            period_from=start, period_to=end, year=int(start[:4]), period_number=1, report_type="original",
            appendix_rows=[_row(code, r) for r in rows], rows=[], flags=frappe._dict(),
        )

    # ---------------------------------------------------------------- the version of the month

    def test_the_version_of_the_month(self):
        self.assertEqual(tax_calc_pit.version_of("2025-01-01"), "10")
        self.assertEqual(tax_calc_pit.version_of("2026-06-01"), "10")
        self.assertEqual(tax_calc_pit.version_of("2026-07-01"), "11")
        with self.assertRaises(xml_export.XmlExportError):
            tax_calc_pit.version_of("2024-12-01")

    # ---------------------------------------------------------------- ssc_report: the package J0500110 + Д1

    def test_the_ssc_report_of_a_month_is_the_package_of_the_розрахунок(self):
        doc = self._doc("ssc_report", "2025-10-01", "2025-10-31", self._ssc("2025-10"))
        files = xml_export.report_files(doc, FILL)
        self.assertEqual([xml_export.parse(data)[0] for _n, data in files], ["J0500110.xsd", "J0510110.xsd"])
        (main_name, main), (d1_name, d1) = files
        self.assertIn("J0500110100000000111020252657", main_name)
        _xsd, head, body = xml_export.parse(main)
        self.assertEqual((head["PERIOD_TYPE"], head["PERIOD_MONTH"], head["PERIOD_YEAR"]), ("1", "10", "2025"))
        self.assertEqual(head["LINKED_DOCS"]["DOC"][0]["FILENAME"], d1_name)
        self.assertEqual((body["HZ"], body["HZY"], body["HZM"], body["HNUM"]), ("1", "2025", "10", "1"))
        self.assertEqual((body["HKATOTTG"], body["HZIP"], body["HKBOS"]), (KATOTTG, "03062", self.boss_tin))
        self.assertEqual((body["R061G3"], body["R091G3"], body["R103G3"]), ("1", "1", "2"))
        self.assertEqual((body["R106G3"], body["R107G3"]), ("1", "1"))
        self.assertEqual((body["R0102G3"], body["R01021G3"]), ("22500.00", "22500.00"))
        self.assertEqual((body["R0103G3"], body["R0107G3"]), ("4950.00", "4950.00"))
        self.assertNotIn("R064G3", body)  # no 4ДФ rows for a new organization

        _xsd, head, body = xml_export.parse(d1)
        self.assertEqual(head["LINKED_DOCS"]["DOC"][0]["TYPE"], "2")
        self.assertEqual(head["LINKED_DOCS"]["DOC"][0]["FILENAME"], main_name)
        self.assertEqual(body["T1RXXXXG7S"], {1: self.man.tax_id, 2: self.woman.tax_id})  # by the name
        self.assertEqual(body["T1RXXXXG6"], {1: "1", 2: "0"})
        self.assertEqual(body["T1RXXXXG111S"][2], "Павлюк")
        self.assertEqual((body["T1RXXXXG101"][1], body["T1RXXXXG102"][1], body["T1RXXXXG14"][1]), ("10", "2025", "31"))
        self.assertEqual((body["T1RXXXXG17"][2], body["T1RXXXXG20"][2]), ("12500.00", "2750.00"))
        self.assertEqual((body["R01G17"], body["R01G20"]), ("22500.00", "4950.00"))

    def test_july_2026_is_filed_on_the_form_of_наказ_243(self):
        doc = self._doc("ssc_report", "2026-07-01", "2026-07-31", self._ssc("2026-07"))
        (_n, main), (_d, d1) = xml_export.report_files(doc, FILL)
        xsd, _head, body = xml_export.parse(main)
        self.assertEqual(xsd, "J0500111.xsd")
        self.assertEqual((body["R081G3"], body["R092G3"], body["R0107G3"]), ("1", "2", "4950.00"))
        self.assertEqual(xml_export.parse(d1)[0], "J0510111.xsd")

    def test_a_quarterly_report_gives_a_package_per_month(self):
        doc = self._doc("ssc_report", "2025-10-01", "2025-12-31", self._ssc("2025-10") + self._ssc("2025-11", 15000),
                        periodicity="quarter")
        with self.assertRaises(xml_export.XmlExportError):
            xml_export.report_files(doc, FILL)
        files = tax_calc_pit.month_files(doc, FILL)
        self.assertEqual(len(files), 4)  # October and November; December has no rows
        bases = [xml_export.parse(data)[2].get("R0102G3") for _n, data in files]
        self.assertEqual(bases, ["22500.00", None, "25000.00", None])
        self.assertEqual(sum(float(b) for b in bases if b), 47500.0)  # the quarter of the report

    # ---------------------------------------------------------------- tax_calc_pit: 4ДФ

    def test_the_4df_of_a_monthly_tax_calc_pit(self):
        rows = [{"tin": self.woman.tax_id, "full_name": "Павлюк Яна Михайлівна", "income_code": "101",
                 "accrued": 12500, "paid": 10000, "pit_accrued": 2250, "pit_withheld": 1800,
                 "military_levy_accrued": 625, "military_levy_withheld": 500, "hire_date": "2025-10-06"}]
        doc = self._doc("tax_calc_pit", "2025-10-01", "2025-10-31", rows, code="4ДФ")
        with patch.object(tax_calc_pit, "ssc_rows", return_value=self._ssc("2025-10")[:1]):
            files = xml_export.report_files(doc, FILL)
        self.assertEqual([xml_export.parse(d)[0] for _n, d in files], ["J0500110.xsd", "J0510110.xsd", "J0510410.xsd"])
        _xsd, head, body = xml_export.parse(files[0][1])
        self.assertEqual((body["R061G3"], body["R064G3"]), ("1", "1"))
        self.assertEqual(len(head["LINKED_DOCS"]["DOC"]), 2)
        _xsd, _head, body = xml_export.parse(files[2][1])
        self.assertEqual((body["HKATOTTG"], body["R00G01I"], body["T1RXXXXG05"][1]), (KATOTTG, "1", "101"))
        self.assertEqual((body["T1RXXXXG03A"][1], body["T1RXXXXG03"][1], body["T1RXXXXG04"][1]),
                         ("12500.00", "10000.00", "1800.00"))
        self.assertEqual(body["T1RXXXXG06D"][1], "06102025")
        self.assertEqual((body["R01G03A"], body["R01G5"], body["R02G01I"], body["R02G02I"]),
                         ("12500.00", "500.00", "1", "1"))

    def test_a_hire_of_the_month_makes_d5(self):
        moves = [{"document": "6-25", "posting_date": datetime.date(2025, 10, 21),
                  "effective_date": datetime.date(2025, 10, 22), "employee": "E", "employment_type": "main",
                  "dismissal_reason": None, "position": None, "individual": self.man.name, "operation": "hire"}]
        doc = self._doc("ssc_report", "2025-10-01", "2025-10-31", self._ssc("2025-10"))
        with patch.object(tax_calc_pit, "labour_moves", return_value=moves):
            files = xml_export.report_files(doc, FILL)
        self.assertEqual(xml_export.parse(files[2][1])[0], "J0510510.xsd")
        _xsd, _head, body = xml_export.parse(files[2][1])
        self.assertEqual((body["T1RXXXXG7"][1], body["T1RXXXXG8S"][1], body["T1RXXXXG101D"][1]),
                         ("1", self.man.tax_id, "22102025"))
        self.assertEqual(body["T1RXXXXG16S"][1], "Наказ № 6-25 від 21.10.2025")
        self.assertEqual(xml_export.parse(files[0][1])[2]["R065G3"], "1")

    def test_without_katottg_the_xml_is_not_made(self):
        frappe.db.set_value("Organization", self.org, "legal_address", "Україна, 03062, м. Київ, вул. Тестова, 1")
        doc = self._doc("ssc_report", "2025-10-01", "2025-10-31", self._ssc("2025-10"))
        with self.assertRaises(xml_export.XmlExportError) as caught:
            xml_export.report_files(doc, FILL)
        self.assertIn("КАТОТТГ", str(caught.exception))

    # ---------------------------------------------------------------- hire_notice

    def test_the_hire_notice(self):
        rows = [{"G4": "1", "G5": "1", "G6S": self.man.tax_id, "G81S": "Крайн", "G82S": "Євгеній", "G83S": "Едкарович",
                 "G9S": "6-25", "G10D": "21.10.2025", "G11D": "22.10.2025"}]
        doc = frappe._dict(name=None, organization=self.org, report_kind="hire_notice", periodicity="custom",
                           period_from="2025-10-01", period_to="2025-10-31", report_type="original",
                           flags=frappe._dict())
        with patch.object(hire_notice.blank, "rows", return_value=rows):
            (name, data), = xml_export.report_files(doc, FILL)
        self.assertIn("J3001005", name)
        xsd, head, body = xml_export.parse(data)
        self.assertEqual((xsd, head["C_DOC_VER"], head["PERIOD_MONTH"]), ("J3001005.xsd", "5", "10"))
        self.assertEqual((body["H01"], body["T1RXXXXG5"][1], body["T1RXXXXG6S"][1]), ("1", "1", self.man.tax_id))
        self.assertEqual((body["T1RXXXXG9"][1], body["T1RXXXXG10S"][1], body["T1RXXXXG11D"][1],
                          body["T1RXXXXG12D"][1]), ("1", "6-25", "21102025", "22102025"))
        self.assertEqual(body["HFILL"], "20112026")

    def _fop_notice(self, with_head):
        frappe.db.set_value("Organization", self.org, {"legal_entity_kind": "individual_entrepreneur", "edrpou": None,
                                                     "rnokpp": self.man.tax_id, "full_name": "Крайн Євгеній Едкарович"})
        if not with_head:
            frappe.db.delete("Responsible Person", {"organization": self.org})
        rows = [{"G4": "1", "G5": "1", "G6S": self.woman.tax_id, "G81S": "Павлюк", "G82S": "Яна", "G83S": "Михайлівна",
                 "G9S": "7-25", "G10D": "21.10.2025", "G11D": "22.10.2025"}]
        doc = frappe._dict(name=None, organization=self.org, report_kind="hire_notice", periodicity="custom",
                           period_from="2025-10-01", period_to="2025-10-31", report_type="original",
                           flags=frappe._dict())
        with patch.object(hire_notice.blank, "rows", return_value=rows):
            (name, data), = xml_export.report_files(doc, FILL)
        return name, xml_export.parse(data)

    def test_the_hire_notice_of_an_entrepreneur_is_f30(self):
        name, (xsd, head, body) = self._fop_notice(with_head=False)
        self.assertIn("F3001005", name)
        self.assertEqual((xsd, head["C_DOC"], head["C_DOC_VER"], head["TIN"]), ("F3001005.xsd", "F30", "5", self.man.tax_id))
        self.assertEqual((body["HTIN"], body["HNAME"]), (self.man.tax_id, "Крайн Євгеній Едкарович"))
        self.assertEqual((body["HKBOS"], body["HBOS"]), (self.man.tax_id, "Крайн Євгеній Едкарович"))
        self.assertEqual((body["T1RXXXXG6S"][1], body["T1RXXXXG10S"][1]), (self.woman.tax_id, "7-25"))
        self.assertNotIn("HKBUH", body)

    def test_the_hire_notice_of_an_entrepreneur_keeps_the_responsible_person(self):
        _name, (_xsd, _head, body) = self._fop_notice(with_head=True)
        self.assertEqual((body["HKBOS"], body["HBOS"]), (self.boss_tin, "Владислав ЧОРНОБАЙ"))
