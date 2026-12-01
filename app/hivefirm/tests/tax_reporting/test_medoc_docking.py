# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Медове стикування» (docs/звітність/медове-стикування.md, tax_reporting/medoc_docking.py).

The payload of a posted tax invoice and of an adjustment for HiveFirm Конектор: the blank of M.E.Doc from the XML of
ДПС, PDate, the stable ExDocID and the fields of the header, of TAB1 and of the totals as «Медова стиковка» 6.58
fills them (`Формирование_НН`, `Формирование_Дод2`); a document that cannot go is an error of the list, not of the
whole push; the answers of the connector become the states and the records of the log; the page lists the documents
with the statuses of M.E.Doc. The data of the documents is the one of the T-2580 tests.
"""

import frappe

from hivefirm.tax_reporting import medoc_docking, medoc_export
from hivefirm.tests.tax_reporting import test_t2580_medoc_export as t2580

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
        self.assertEqual({e["name"] for e in out["errors"]}, {self.broken.name, self.report.name})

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
