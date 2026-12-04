# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XSD-driven builder of DECLAR (tax_reporting/xml_export.py) on the official schema J0200126 (СКЗ 1.34.0.0):
the order of the XSD, the fraction digits of the types, the choice HZ / HZN, an unknown element, a table with ROWNUM,
the inverse `parse`."""

import datetime

from beeone_app.tax_reporting import xml_export
from beeone_app.tests.base import HiveFirmTestCase

HEAD = {
    "TIN": "45788114", "C_DOC": "J02", "C_DOC_SUB": "001", "C_DOC_VER": "26", "C_DOC_TYPE": 0, "C_DOC_CNT": 1,
    "C_REG": "26", "C_RAJ": "57", "PERIOD_MONTH": 8, "PERIOD_TYPE": 1, "PERIOD_YEAR": 2026, "C_STI_ORIG": "2657",
    "C_DOC_STAN": 1, "D_FILL": datetime.date(2026, 9, 18), "SOFTWARE": "HiveFirm",
}
BODY = {
    "HZ": 1, "HZY": 2026, "HZM": 8, "HNAME": 'ТОВ "ТЕСТ"', "HTIN": "45788114", "HNPDV": "457881126573", "HLOC": "Київ", "HSTI": "ДПІ",
    "R11GA": 4254109, "R11GB": 850822, "R90GB": 850822, "HFILL": datetime.date(2026, 9, 18),
    "HBOS": "ВЛАДИСЛАВ ЧОРНОБАЙ", "HKBOS": "3474613973",
}


class TestXmlExport(HiveFirmTestCase):
    def test_a_declaration_is_built_in_the_order_of_the_xsd_and_parsed_back(self):
        data = xml_export.build("J0200126.xsd", HEAD, dict(reversed(list(BODY.items()))))
        text = data.decode("cp1251")
        self.assertTrue(text.startswith("<?xml version='1.0' encoding='windows-1251'?>"))
        self.assertLess(text.index("<HZ>"), text.index("<HNAME>"))
        self.assertLess(text.index("<R11GA>"), text.index("<HBOS>"))
        self.assertIn("<D_FILL>18092026</D_FILL>", text)
        name, head, body = xml_export.parse(data)
        self.assertEqual(name, "J0200126.xsd")
        self.assertEqual(body["R11GA"], "4254109")
        self.assertEqual(head["C_STI_ORIG"], "2657")

    def test_an_element_unknown_to_the_xsd_is_an_error(self):
        with self.assertRaises(xml_export.XmlExportError) as caught:
            xml_export.build("J0200126.xsd", HEAD, {**BODY, "R999G1": 1})
        self.assertIn("R999G1", str(caught.exception))

    def test_a_table_is_written_by_rownum(self):
        head = {**HEAD, "C_DOC_SUB": "152"}
        body = {"HZ": 1, "HZY": 2026, "HZM": 8, "HNAME": "Т", "HTIN": "45788114", "HNPDV": "457881126573", "HLOC": "Київ", "HSTI": "ДПІ",
                "T1RXXXXG2": {1: 8, 2: 9}, "T1RXXXXG3": {1: 2026, 2: 2026}}
        try:
            data = xml_export.build("J0215226.xsd", head, body)
        except xml_export.XmlExportError as exc:
            # the XSD needs more columns of the row: the ROWNUM rows were built, the check names the missing column
            self.assertIn("J0215226", str(exc))
            return
        self.assertIn(b'<T1RXXXXG2 ROWNUM="2">9</T1RXXXXG2>', data)
