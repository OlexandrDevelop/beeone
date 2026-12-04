# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of the financial statements and of 1-ПВ (tax_reporting/xml_forms/fin_*.py, stat_labour.py): the form of the
statement chosen by the accounting policy (full J0900108 + J0900207, small J0901107, micro J0901205), Ф3 J0900904,
Ф4 J0901005, Ф5 J0901301, 1-ПВ S0301121; each package is validated by the XSD of ДПС when built."""

import frappe

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.xml_forms import fin_notes, fin_statement, stat_labour
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization, make_responsible_person
from beeone_app.tests.factories.ledger import make_ledger_entry, make_ledger_policy
from beeone_app.tests.factories.tax_reporting import make_reporting_setting


def _doc(org, kind, **values):
    base = dict(doctype="Regulated Report", organization=org, report_kind=kind, periodicity="year", year=2026,
                period_number=1, period_from="2026-01-01", period_to="2026-12-31", report_type="original", rows=[],
                appendix_rows=[], flags=frappe._dict())
    return frappe._dict({**base, **values})


def _body(data):
    return xml_export.parse(data)[2]


class TestXmlFin(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization(phone="+38 (044) 123-45-67").name
        make_reporting_setting(organization=self.org, tax_office_code="2657")
        make_responsible_person(organization=self.org)
        entry = lambda dr, cr, amount, day="2026-03-10": make_ledger_entry(dr, cr, amount, self.org, day)  # noqa: E731
        entry("311", "401", 10000)     # the registered capital paid in
        entry("281", "631", 5000)      # goods bought
        entry("361", "702", 12000)     # sold
        entry("902", "281", 4000)      # their cost
        entry("311", "361", 11000)     # paid by the customer (1 000 owed)
        entry("631", "311", 3000)      # paid to the supplier (2 000 owed)
        entry("371", "311", 700)       # an advance paid (1130 of the full form)

    def _policy(self, form):
        make_ledger_policy(organization=self.org, period="2026-01-01", statement_form=form)

    def test_full_form_is_the_balance_with_the_income_statement_linked(self):
        self._policy("full")
        files = xml_export.report_files(_doc(self.org, "fin_statement"))
        self.assertEqual([n[14:22] for n, _d in files], ["J0900108", "J0900207"])
        name, head, body = xml_export.parse(files[0][1])
        self.assertEqual((head["C_DOC_SUB"], head["C_DOC_VER"]), ("001", "8"))
        self.assertEqual(head["LINKED_DOCS"]["DOC"][0]["C_DOC_VER"], "7")
        self.assertEqual(head["LINKED_DOCS"]["DOC"][0]["FILENAME"], files[1][0])
        self.assertEqual((body["HPERIOD"], body["HZY"], body["HFILL"], body["H01"]), ("31 грудня", "2026", "01012027", "1"))
        self.assertEqual(body["HKOATUU"], "8000000000")
        self.assertEqual(body["R1300G4"], body["R1900G4"])
        f2 = _body(files[1][1])
        self.assertEqual(f2["R2000G3"], "12")
        self.assertEqual(f2["R2050G3"], "4")

    def test_small_form_folds_the_lines_it_has_not(self):
        self._policy("small")
        files = xml_export.report_files(_doc(self.org, "fin_statement"))
        self.assertEqual(len(files), 1)
        name, head, body = xml_export.parse(files[0][1])
        self.assertEqual(name, "J0901107.xsd")
        self.assertEqual(head["C_DOC_VER"], "7")
        self.assertNotIn("R1130G4", body)
        # the advance (1130) is in «інша поточна дебіторська заборгованість» 1155
        self.assertEqual(body["R1155G4"], "0.7")
        lines = sum(float(body.get(f"R{c}G4", 0)) for c in ("1100", "1110", "1125", "1135", "1155", "1160", "1165",
                                                             "1170", "1190"))
        self.assertAlmostEqual(lines, float(body["R1195G4"]), places=1)
        self.assertEqual(body["R1300G4"], body["R1900G4"])
        self.assertEqual((body["R2000G3"], body["R2050G3"], body["HPERIOD1"]), ("12.0", "4.0", "рік"))
        assets, liabilities, result = fin_statement.totals(_doc(self.org, "fin_statement"))
        self.assertEqual(assets, liabilities)
        self.assertEqual(str(result), body["R2350G3"])

    def test_micro_form(self):
        self._policy("micro")
        files = xml_export.report_files(_doc(self.org, "fin_statement"))
        name, head, body = xml_export.parse(files[0][1])
        self.assertEqual((name, head["C_DOC_SUB"], head["C_DOC_VER"]), ("J0901205.xsd", "012", "5"))
        # 1125 + 1130 are the receivables 1155 of the micro form
        self.assertEqual(body["R1155G4"], "1.7")
        self.assertEqual(body["R1300G4"], body["R1900G4"])

    def test_cash_flow_equity_notes(self):
        self._policy("full")
        expected = {"fin_cash_flow": "J0900904.xsd", "fin_equity": "J0901005.xsd", "fin_notes": "J0901301.xsd"}
        for kind, xsd in expected.items():
            (file_name, data), = xml_export.report_files(_doc(self.org, kind))
            name, head, body = xml_export.parse(data)
            self.assertEqual(name, xsd)
            self.assertEqual(file_name[14:22], xsd[:8])
            if kind == "fin_cash_flow":
                self.assertEqual(body["R3000G3"], "11")
            if kind == "fin_equity":
                self.assertEqual(body["R4300G3"], "10")
        # every cell of the printed Ф5 has its element in the XSD
        self.assertEqual(fin_notes.values(_doc(self.org, "fin_notes"))[1], [])

    def test_no_koatuu_outside_the_known_cities(self):
        frappe.db.set_value("Organization", self.org, "legal_address", "м. Львів, вул. Тестова, 1")
        self._policy("small")
        with self.assertRaises(xml_export.XmlExportError):
            xml_export.report_files(_doc(self.org, "fin_statement"))

    def test_labour_report_body_by_the_xsd(self):
        doc = _doc(self.org, "stat_labour", periodicity="quarter", period_from="2026-01-01", period_to="2026-03-31")
        (document,) = stat_labour.documents(doc)
        self.assertEqual(document.xsd, "S0301121.xsd")
        body = document.body
        self.assertEqual((body["OBL"], body["RAY"], body["ZERO_ZVIT"]), ("80", "000", 1))
        self.assertEqual(stat_labour.element("П7010_2"), "B7010")
        self.assertEqual(stat_labour.element("П5010_1"), "A5010")
        # the head of a form of Держстат has no C_STI_ORIG / C_DOC_STAN: the values of its XSD only
        schema = xml_export.schema(document.xsd)
        head = {k: v for k, v in xml_export.head_values(doc, document).items() if k in {e.name for e in schema.head}}
        data = xml_export.build(document.xsd, head, body)
        self.assertIn(b"<C_DOC_VER>21</C_DOC_VER>", data)
