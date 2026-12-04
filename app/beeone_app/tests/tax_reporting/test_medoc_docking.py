# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Медове стикування» (docs/звітність/медове-стикування.md, tax_reporting/medoc_docking.py).

The payload of a posted tax invoice and of an adjustment for HiveFirm Конектор: the blank of M.E.Doc from the XML of
ДПС, PDate, the stable ExDocID and the fields of the header, of TAB1 and of the totals as «Медова стиковка» 6.58
fills them (`Формирование_НН`, `Формирование_Дод2`); a document that cannot go is an error of the list, not of the
whole push; the answers of the connector become the states and the records of the log; the page lists the documents
with the statuses of M.E.Doc. The data of the documents is the one of the T-2580 tests.
"""

import base64

import frappe

from beeone_app.tax_reporting import medoc_docking, medoc_export
from beeone_app.tests.tax_reporting import test_t2580_medoc_export as t2580

INVOICE, ADJUSTMENT = "Tax Invoice", "Tax Invoice Adjustment"


class TestMedocDocking(t2580.TestMedocExport):
    # the documents of T-2580; its own tests are not run here again (a non-callable attribute is not a test)
    locals().update({name: None for name in dir(t2580.TestMedocExport) if name.startswith("test")})

    def test_invoice_payload(self):
        p = medoc_docking.payload_of(INVOICE, self.invoice.name)
        self.assertEqual(p["blank"], "J1201016")
        self.assertEqual(p["period"], str(self.date_from))
        self.assertEqual(p["id"], medoc_docking.medoc_id(INVOICE, self.invoice.name))
        self.assertEqual(len(p["id"]), 36)
        self.assertEqual([s["dataset"] for s in p["steps"]], ["", "TAB1", ""])
        header, table, totals = p["steps"][0]["rows"][0], p["steps"][1]["rows"], p["steps"][2]["rows"][0]
        self.assertEqual(header["N11"], {"date": str(self.invoice.invoice_date)})
        self.assertEqual(header["N2_11"], "17")
        self.assertEqual(header["N2_1"], "17")
        self.assertEqual(header["NAKL_TYPE"], 1)
        self.assertEqual(header["FIRM_INN"], self.ipn)
        self.assertEqual(header["N4"], self.invoice.buyer_tin)
        self.assertEqual(header["N13"], "")
        # the contract of the invoice (N8 the kind, N81 the number when it has one)
        self.assertEqual(header["N8"], "Договір поставки")
        self.assertEqual(header.get("N81"), frappe.db.get_value("Counterparty Contract", self.invoice.contract,
                                                                "contract_number") or None)
        self.assertEqual(table[0]["TAB1_A1"], 1)
        self.assertEqual(table[0]["TAB1_A8"], "20")
        self.assertIn("TAB1_A13", table[0])
        self.assertIsInstance(table[0]["TAB1_A10"], (int, float))
        self.assertEqual(totals["A7_11"], round(totals["A5_7"] + totals["A6_7"], 2))
        self.assertIn(totals["UKTPRESENCE"], ("Наявний", "Наявний частково", "Відсутній"))
        # the same document always has the same ExDocID: a second transfer updates it in M.E.Doc
        self.assertEqual(medoc_docking.payload_of(INVOICE, self.invoice.name)["id"], p["id"])

    def test_adjustment_payload(self):
        p = medoc_docking.payload_of(ADJUSTMENT, self.adjustment.name)
        self.assertEqual(p["blank"], "J1201216")
        header, table, totals = p["steps"][0]["rows"][0], p["steps"][1]["rows"], p["steps"][2]["rows"][0]
        self.assertEqual(header["N1_11"], "3")
        self.assertEqual(header["N2_11"], "17")
        self.assertEqual(header["N2"], {"date": str(self.invoice.invoice_date)})
        self.assertIn(header["N16"], (0, 1))
        self.assertEqual(header["N26"], 1 - header["N16"])
        self.assertEqual(table[0]["TAB1_A"], 1)
        self.assertEqual(table[0]["TAB1_A01"], "1")
        self.assertEqual(table[0]["TAB1_A013"], -10)
        self.assertEqual(table[0]["TAB1_A020"], -2)
        self.assertEqual(totals["A2_92"], totals["A2_9"])

    def test_payloads_keep_errors_per_document(self):
        out = medoc_docking.payloads([{"doctype": INVOICE, "name": self.invoice.name},
                                      {"doctype": INVOICE, "name": self.broken.name},
                                      {"doctype": "Regulated Report", "name": self.report.name}])
        self.assertEqual([d["name"] for d in out["docs"]], [self.invoice.name])
        self.assertEqual({e["name"] for e in out["errors"]}, {self.broken.name})
        # a report whose blanks M.E.Doc has not taught yet is neither sent nor an error: the page calibrates them
        self.assertTrue(out["calibrate"])
        self.assertTrue(all(f["kind"] == "report" for f in out["calibrate"]))

    def test_results_and_statuses(self):
        mid = medoc_docking.medoc_id(INVOICE, self.invoice.name)
        states = medoc_docking.save_results([
            {"doctype": INVOICE, "name": self.invoice.name, "id": mid, "ok": True, "send_status": 0, "doc_status": 2},
            {"doctype": ADJUSTMENT, "name": self.adjustment.name, "ok": False, "error": "licence"},
        ])
        state = states[f"{INVOICE}\x01{self.invoice.name}"]
        self.assertEqual(state["status"], "Готується, Правильний")
        self.assertNotIn(f"{ADJUSTMENT}\x01{self.adjustment.name}", states)
        self.assertEqual(frappe.db.count("MEDoc Export Log", {"reference_name": self.invoice.name, "mode": "connector"}), 1)
        medoc_docking.save_statuses({mid: {"send_status": 9, "doc_status": 6}, "UNKNOWN": None})
        row = frappe.db.get_value("MEDoc Document State", {"medoc_id": mid}, ["send_status", "doc_status"], as_dict=True)
        self.assertEqual((row.send_status, row.doc_status), (9, 6))
        listed = {r["name"]: r for r in medoc_docking.tax_documents(self.org.name, str(self.date_from),
                                                                     str(self.date_to))["rows"]}
        self.assertEqual(listed[self.invoice.name]["erpn"], "Прийнято в ДПС")
        self.assertEqual(listed[self.invoice.name]["status"], "Прийнято, Відправлений")
        self.assertTrue(listed[self.invoice.name]["transferred_at"])
        self.assertIsNone(listed[self.adjustment.name]["transferred_at"])
        self.assertEqual(listed[self.adjustment.name]["medoc_id"],
                         medoc_docking.medoc_id(ADJUSTMENT, self.adjustment.name))
        only = medoc_docking.tax_documents(self.org.name, str(self.date_from), str(self.date_to), kind="adjustments")
        self.assertEqual({r["doctype"] for r in only["rows"]}, {ADJUSTMENT})

    def test_values(self):
        self.assertEqual(medoc_docking.num("1 234,50"), 1234.5)
        self.assertEqual(medoc_docking.num("20"), 20)
        self.assertEqual(medoc_docking.num(""), 0)
        self.assertEqual(medoc_docking.date_value("30102026"), {"date": "2026-10-30"})
        self.assertIsNone(medoc_docking.date_value(""))
        body = {"HNUM": "15", "HNUM1": "", "HNUM2": "2"}
        self.assertEqual(medoc_docking.full_number(body, "HNUM", "HNUM1", "HNUM2"), "15//2")
        body["HNUM1"] = "3"
        self.assertEqual(medoc_docking.full_number(body, "HNUM", "HNUM1", "HNUM2"), "15/3/2")
        rows = [{"G4": "2520"}, {"G4": ""}]
        self.assertEqual(medoc_docking.presence(rows, "G4"), "Наявний частково")
        self.assertEqual(medoc_docking.presence(rows, "G33"), "Відсутній")
        self.assertEqual(medoc_export.TITLES[INVOICE], "Податкова накладна")


class TestMedocForms(t2580.TestMedocExport):
    """A blank of a report learned from a calibration (medoc_forms): the markers of the connector found in the XML of
    M.E.Doc give «element → field»; the report then goes as the steps of those fields, the appendices with `parent`."""

    locals().update({name: None for name in dir(t2580.TestMedocExport) if name.startswith("test")})

    def _calibration(self, data):
        """What the connector would answer for the blank of `data`: field F<n> per element, the XML of M.E.Doc with
        the marker of that field in place of the value."""
        from lxml import etree

        root = etree.fromstring(data)
        fields, n = [], 0
        for el in root.find("DECLARBODY"):
            n += 1
            table = el.get("ROWNUM") is not None
            if table and int(el.get("ROWNUM")) > 1:
                n -= 1
                continue
            fields.append({"dataset": "TAB1" if table else "", "name": f"F{n}", "marker": str(900000 + n),
                           "kind": "number", "row": 1})
            el.text = str(900000 + n)
        return {"ok": True, "fields": fields,
                "xml": base64.b64encode(etree.tostring(root, encoding="windows-1251")).decode()}

    def test_learn_and_transfer_report(self):
        from beeone_app.tax_reporting import medoc_forms, xml_export

        files = [f for package in xml_export.report_packages(self.report.name) for f in package]
        out = medoc_docking.payloads([{"doctype": "Regulated Report", "name": self.report.name}])
        blanks = {f["blank"] for f in out["calibrate"]}
        self.assertTrue(blanks)
        self.assertFalse(out["docs"])
        for file_name, data in files:
            head, _body = medoc_forms.read_xml(data)
            blank = medoc_forms.blank_of(head)
            saved = medoc_forms.save_calibration(blank, self._calibration(data), "11.02.216")
            self.assertGreater(saved["matched"], 0)
        docs = medoc_docking.payloads([{"doctype": "Regulated Report", "name": self.report.name}])["docs"]
        self.assertEqual(len(docs), len(files))
        self.assertIsNone(docs[0]["parent"])
        self.assertTrue(all(d["parent"] == docs[0]["id"] for d in docs[1:]))
        self.assertEqual(docs[0]["period"], f"{self.date_to.year}-{self.date_to.month:02d}-01")
        self.assertEqual(docs[0]["period_type"], 0)
        header = docs[0]["steps"][0]["rows"][0]
        # every element of the main file went to its field, with the value of the report
        _head, body = medoc_forms.read_xml(files[0][1])
        plain = [(tag, text) for tag, rownum, text in body if rownum is None]
        self.assertEqual(len(header), len({t for t, _x in plain}))
        self.assertIn(medoc_docking.num(plain[-1][1]) if plain[-1][1].replace(".", "", 1).isdigit() else plain[-1][1],
                      header.values())

    def test_match_kinds(self):
        from beeone_app.tax_reporting import medoc_forms

        xml = ("<?xml version='1.0' encoding='windows-1251'?><DECLAR><DECLARHEAD><C_DOC>J02</C_DOC></DECLARHEAD>"
               "<DECLARBODY><HZ>1</HZ><R01G3>900001.00</R01G3><HNAME>Z2</HNAME><HFILL>03012001</HFILL>"
               "<T1RXXXXG2 ROWNUM=\"1\">900004</T1RXXXXG2><T1RXXXXG2 ROWNUM=\"2\">950004</T1RXXXXG2><HX>7</HX>"
               "</DECLARBODY></DECLAR>").encode("cp1251")
        fields = [{"dataset": "", "name": "A1", "marker": "900001", "kind": "number"},
                  {"dataset": "", "name": "NAME", "marker": "Z2", "kind": "string"},
                  {"dataset": "", "name": "D", "marker": "2001-01-03", "kind": "date"},
                  {"dataset": "TAB1", "name": "TAB1_A", "marker": "900004", "kind": "number", "row": 1},
                  {"dataset": "", "name": "HZ", "marker": "900005", "kind": "number"}]
        learned = medoc_forms.match(fields, xml)
        m = learned["map"]
        self.assertEqual(m["R01G3"]["field"], "A1")
        self.assertEqual(m["HNAME"]["field"], "NAME")
        self.assertEqual(m["HFILL"]["field"], "D")
        self.assertEqual((m["T1RXXXXG2"]["dataset"], m["T1RXXXXG2"]["field"], m["T1RXXXXG2"]["table"]),
                         ("TAB1", "TAB1_A", True))
        self.assertEqual(m["HZ"]["field"], "HZ")  # a check box: the field of the same name
        self.assertEqual(learned["unmatched"], ["HX"])
        steps = medoc_forms.steps_of(m, [("HZ", None, "1"), ("R01G3", None, "1234.50"), ("HFILL", None, "15092026"),
                                         ("T1RXXXXG2", 1, "10"), ("T1RXXXXG2", 2, "20")])
        self.assertEqual(steps[0]["rows"][0], {"HZ": 1, "A1": 1234.5, "D": {"date": "2026-09-15"}})
        self.assertEqual(steps[1], {"dataset": "TAB1", "rows": [{"TAB1_A": 10}, {"TAB1_A": 20}]})
        self.assertEqual(steps[2]["dataset"], "")
