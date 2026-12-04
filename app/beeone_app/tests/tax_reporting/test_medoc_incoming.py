# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Медове стикування», the incoming documents (docs/звітність/медове-стикування.md, «Вхідні документи»,
tax_reporting/medoc_incoming.py).

The tax invoice of T-2580 is the document a supplier (the organization of T-2580) sent to its buyer: the buyer is an
organization here and imports the XML of ДПС of that invoice as an incoming ПН. The primary documents are the answers
of /v1/read with the fields of the blanks of «Медова стиковка» (1С82ВН, 1С82РАХ0). Everything is a draft; a document
is imported once; the registry rows are told apart by the direction, the firm and the blank.
"""

import base64
import secrets

import frappe

from beeone_app.tax_reporting import medoc_incoming
from beeone_app.tests.factories.company import (
    make_accounting_policy,
    make_business_unit,
    make_edrpou,
    make_organization,
)
from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
from beeone_app.tests.factories.finance import make_income_expense_item
from beeone_app.tests.factories.products import make_item
from beeone_app.tests.tax_reporting import test_t2580_medoc_export as t2580

STATE = "MEDoc Document State"


def _edrpou():
    while True:
        code = make_edrpou(secrets.randbelow(3_000_000))
        if not frappe.db.exists("Counterparty", {"edrpou": code}) and not frappe.db.exists("Organization",
                                                                                            {"edrpou": code}):
            return code


class TestMedocIncoming(t2580.TestMedocExport):
    # the documents of T-2580; its own tests are not run here again (a non-callable attribute is not a test)
    locals().update({name: None for name in dir(t2580.TestMedocExport) if name.startswith("test")})

    def setUp(self):
        super().setUp()
        party = frappe.db.get_value("Counterparty", self.invoice.counterparty, ["edrpou", "itn"], as_dict=True)
        # the buyer of the invoice of T-2580 is an organization of this database: the invoice is incoming for it
        self.buyer = make_organization(edrpou=party.edrpou, vat_number=party.itn)
        make_accounting_policy(organization=self.buyer.name, vat_payer=1, vat_return_periodicity="month")
        from beeone_app.company.settings import clear_settings_cache

        for field, unit_type in (("default_warehouse", "warehouse"), ("default_department", "department")):
            frappe.db.set_single_value("BeeOne Settings", field, make_business_unit(unit_type=unit_type).name)
        clear_settings_cache()
        if not frappe.db.exists("Income Expense Item", {"predefined_id": medoc_incoming.EXPENSE_ITEM}):
            make_income_expense_item(predefined_id=medoc_incoming.EXPENSE_ITEM, title="Інші витрати")
        self.unit = frappe.db.get_value("UOM", {"code": "796"}, "name")
        self.day = str(self.invoice.invoice_date)

    # ------------------------------------------------------------ helpers

    def _row(self, card, **values):
        """A row of /v1/incoming: an incoming document of the buyer from the organization of T-2580."""
        row = {"CardCode": card, "Doc_move": 0, "Doc_Date": f"{self.day}T00:00:00", "Firm_EDRPOU": self.buyer.edrpou,
               "Partner_EDRPOU": self.org.edrpou, "Partner_IPN": self.ipn, "Status": 8}
        row.update(values)
        return row

    def _invoice_entry(self, card):
        from beeone_app.vat.integrations import erpn

        _name, data = erpn.invoice_xml(self.invoice.name)
        row = self._row(card, CharCode="J1201016", Doc_type=10100, Doc_num="17", Vatsum=20, Reg_num="9123456789",
                        Reg_date=self.day, Exdoc_ID="B1D3A0F2-0000-4C1A-9E61-3C6D2F7A0001")
        return {"card_code": card, "row": row,
                "data": {"ok": True, "char_code": "J1201016", "main": {}, "tables": {},
                         "xml": base64.b64encode(data).decode()}}

    def _import(self, entries, parties=1, items=1):
        return medoc_incoming.import_documents(self.buyer.name, entries, parties, items)["results"]

    # ------------------------------------------------------------ ПН

    def test_incoming_tax_invoice_from_the_xml_of_dps(self):
        entry = self._invoice_entry(5001)
        # without the option the unknown supplier is an error of the document, nothing is made
        (result,) = self._import([entry], parties=0)
        self.assertFalse(result["ok"])
        self.assertIn(f"Контрагента з ЄДРПОУ {self.org.edrpou} немає", result["message"])
        self.assertFalse(frappe.db.exists(STATE, {"medoc_card_code": "5001"}))

        (result,) = self._import([entry])
        self.assertTrue(result["ok"], result["message"])
        self.assertEqual(result["doctype"], "Incoming Tax Invoice")
        doc = frappe.get_doc("Incoming Tax Invoice", result["name"])
        self.assertEqual(doc.docstatus, 0)
        self.assertEqual((doc.operation_kind, doc.organization), ("invoice", self.buyer.name))
        self.assertEqual(doc.supplier_invoice_number, "17")
        self.assertEqual(str(doc.supplier_invoice_date), self.day)
        self.assertEqual((doc.erpn_reg_number, str(doc.erpn_reg_date)), ("9123456789", self.day))
        self.assertEqual(doc.total_base, self.invoice.total_base)
        self.assertEqual(doc.total_vat, self.invoice.total_vat)
        self.assertEqual(len(doc.items), len(self.invoice.items))
        self.assertEqual(frappe.db.get_value("VAT Rate", doc.items[0].vat_rate, "rate"), 20)
        supplier = frappe.db.get_value("Counterparty", doc.counterparty, ["edrpou", "itn", "is_supplier"], as_dict=True)
        self.assertEqual((supplier.edrpou, supplier.itn, supplier.is_supplier), (self.org.edrpou, self.ipn, 1))
        self.assertIn("створено контрагента", result["message"])
        state = frappe.db.get_value(STATE, {"medoc_card_code": "5001"},
                                    ["direction", "reference_doctype", "reference_name", "medoc_id", "send_status"],
                                    as_dict=True)
        self.assertEqual((state.direction, state.reference_doctype, state.reference_name),
                         ("incoming", "Incoming Tax Invoice", doc.name))
        self.assertEqual((state.medoc_id, state.send_status), ("B1D3A0F2-0000-4C1A-9E61-3C6D2F7A0001", 8))

        # once: the second import is refused, the list shows the draft
        (again,) = self._import([entry])
        self.assertFalse(again["ok"])
        self.assertIn("уже завантажено", again["message"])
        self.assertEqual(frappe.db.count("Incoming Tax Invoice", {"organization": self.buyer.name}), 1)
        (listed,) = medoc_incoming.incoming_list(self.buyer.name, [entry["row"]])["rows"]
        self.assertEqual(listed["imported"], {"doctype": "Incoming Tax Invoice", "name": doc.name})
        self.assertEqual((listed["kind"], listed["party"], listed["status_text"]),
                         ("ПН", frappe.db.get_value("Counterparty", doc.counterparty, "counterparty_name"), "Отриманий"))
        # a deleted draft is not imported any more: it can be imported again
        frappe.delete_doc("Incoming Tax Invoice", doc.name, force=True, ignore_permissions=True)
        self.assertTrue(self._import([entry])[0]["ok"])

    def test_unregistered_or_foreign_tax_invoice_is_an_error_of_its_document_only(self):
        unregistered = self._invoice_entry(5002)
        unregistered["row"].pop("Reg_num")
        foreign = self._invoice_entry(5003)
        other = make_organization(vat_number="4" + "".join(secrets.choice("0123456789") for _ in range(11)))
        good = self._invoice_entry(5004)
        results = self._import([unregistered, good])
        self.assertEqual([r["ok"] for r in results], [False, True])
        self.assertIn("не зареєстрована в ЄРПН", results[0]["message"])
        (result,) = medoc_incoming.import_documents(other.name, [{**foreign, "row": {}}], 1, 1)["results"]
        self.assertFalse(result["ok"])
        self.assertIn("не на організацію", result["message"])

    # ------------------------------------------------------------ накладна, рахунок

    def test_incoming_shipment_with_a_known_item_a_new_item_a_service_and_a_new_supplier(self):
        known = make_item(item_name="Цвях будівельний " + frappe.generate_hash(length=6), stock_uom=self.unit)
        new_name = "Шуруп 5x50 " + frappe.generate_hash(length=6)
        supplier = _edrpou()
        main = {"NUM": "ВН-000077", "DOCDATE": "2026-11-20T00:00:00", "FIRM_NAME": "ТОВ «Кріплення»",
                "FIRM_EDRPOU": supplier, "FIRM_INN": "", "SIDE_EDRPOU_K": self.buyer.edrpou,
                "DOCSUM": 420, "SUMPDV": 70, "DOG_NUM": "Д-5", "DOG_DATE": "01.10.2026"}
        tab1 = [
            {"TAB1_A1": 1, "TAB1_NOMENKLATURA_NAME": known.item_name, "TAB1_A3": 2, "TAB1_A5": 60, "TAB1_A6": 120,
             "TAB1_NOMENKLATURA_CHARCODEUMEASURE": "шт", "TAB1_STAVKAPDV": 20, "TAB1_SUMPDV": 20, "TAB1_T": "Т"},
            {"TAB1_A1": 2, "TAB1_NOMENKLATURA_NAME": new_name, "TAB1_A3": 10, "TAB1_A5": 24, "TAB1_A6": 240,
             "TAB1_NOMENKLATURA_CHARCODEUMEASURE": "шт", "TAB1_NOMENKLATURA_NUMHBUMEASURE": "2009",
             "TAB1_STAVKAPDV": 20, "TAB1_SUMPDV": 40, "TAB1_T": "Т", "TAB1_NOMENKLATURA_NUM": "SH-550"},
            {"TAB1_A1": 3, "TAB1_NOMENKLATURA_NAME": "Доставка " + new_name, "TAB1_A3": 1, "TAB1_A5": 60,
             "TAB1_A6": 60, "TAB1_NOMENKLATURA_CHARCODEUMEASURE": "грн.", "TAB1_STAVKAPDV": 20, "TAB1_SUMPDV": 10,
             "TAB1_T": "П"},
        ]
        row = self._row(6001, CharCode="1С82ВН", Doc_type=10105, Doc_num="ВН-000077", Partner_EDRPOU=supplier,
                        Partner_IPN="")
        entry = {"card_code": 6001, "row": row, "data": {"ok": True, "char_code": "1С82ВН", "main": main,
                                                          "tables": {"TAB1": tab1}, "xml": None}}
        # without the option the new item is an error of the document
        (result,) = self._import([entry], items=0)
        self.assertFalse(result["ok"])
        self.assertIn(f"номенклатури «{new_name}» немає", result["message"])
        self.assertFalse(frappe.db.exists("Counterparty", {"edrpou": supplier}))  # rolled back with the document

        (result,) = self._import([entry])
        self.assertTrue(result["ok"], result["message"])
        doc = frappe.get_doc("Purchase Receipt", result["name"])
        self.assertEqual(doc.docstatus, 0)
        self.assertEqual((doc.supplier_number, str(doc.supplier_date), doc.operation_kind),
                         ("ВН-000077", "2026-11-20", "from_supplier"))
        self.assertEqual((doc.amount_includes_vat, doc.vat_taxation), (1, "taxable"))
        self.assertEqual((doc.document_amount, doc.vat_amount), (420, 70))
        self.assertEqual([r.item for r in doc.inventory][0], known.name)
        new_item = frappe.db.get_value("Item", doc.inventory[1].item, ["item_name", "item_type", "parent_item",
                                                                       "stock_uom"], as_dict=True)
        self.assertEqual((new_item.item_name, new_item.item_type, new_item.stock_uom), (new_name, "stock", self.unit))
        self.assertEqual(frappe.db.get_value("Item", new_item.parent_item, "item_name"), medoc_incoming.ITEM_GROUP)
        self.assertEqual(doc.inventory[1].supplier_sku, "SH-550")
        self.assertEqual([(r.qty, r.price, r.amount, r.vat_amount) for r in doc.inventory],
                         [(2, 60, 120, 20), (10, 24, 240, 40)])
        (service,) = doc.expenses
        self.assertEqual(frappe.db.get_value("Item", service.expense_item, ["item_type", "stock_uom"]),
                         ("service", self.unit))  # «грн.» of the services is not a unit of measure
        self.assertEqual((service.amount, service.vat_amount, service.total), (60, 10, 60))
        party = frappe.db.get_value("Counterparty", doc.counterparty, ["edrpou", "counterparty_name", "is_supplier"],
                                    as_dict=True)
        self.assertEqual((party.edrpou, party.counterparty_name, party.is_supplier), (supplier, "ТОВ «Кріплення»", 1))
        contract = frappe.db.get_value("Counterparty Contract", doc.contract,
                                       ["contract_number", "contract_date", "contract_kind", "organization"],
                                       as_dict=True)
        self.assertEqual((contract.contract_number, str(contract.contract_date), contract.contract_kind,
                          contract.organization), ("Д-5", "2026-10-01", "with_supplier", self.buyer.name))
        self.assertEqual(frappe.db.get_value(STATE, {"medoc_card_code": "6001"}, "reference_name"), doc.name)

    def test_incoming_invoice_for_payment_without_vat_in_the_amounts(self):
        supplier = _edrpou()
        party = make_counterparty(edrpou=supplier, is_supplier=1).name
        contract = make_counterparty_contract(counterparty=party, organization=self.buyer.name,
                                              contract_kind="with_supplier").name
        item = make_item(item_name="Папір А4 " + frappe.generate_hash(length=6), stock_uom=self.unit)
        main = {"NUM": "РАХ-15", "DOCDATE": "2026-11-21", "FIRM_NAME": "ТОВ «Папір»", "FIRM_EDRPOU": int(supplier),
                "SIDE_EDRPOU_K": self.buyer.edrpou, "DOCSUM": 240, "SUMPDV": 40}
        tab1 = [{"TAB1_A1": 1, "TAB1_NOMENKLATURA_NAME": item.item_name, "TAB1_A3": 4, "TAB1_A5": 50,
                 "TAB1_A6": 200, "TAB1_NOMENKLATURA_CHARCODEUMEASURE": "шт"}]
        row = self._row(7001, CharCode="1С82РАХ0", Doc_type=10103, Doc_num="РАХ-15", Partner_EDRPOU=supplier,
                        Partner_IPN="")
        (result,) = self._import([{"card_code": "7001", "row": row,
                                   "data": {"char_code": "1С82РАХ0", "main": main, "tables": {"TAB1": tab1}}}],
                                 parties=0, items=0)
        self.assertTrue(result["ok"], result["message"])
        doc = frappe.get_doc("Supplier Invoice for Payment", result["name"])
        self.assertEqual((doc.docstatus, doc.counterparty, doc.contract), (0, party, contract))
        self.assertEqual((doc.supplier_number, str(doc.supplier_date)), ("РАХ-15", "2026-11-21"))
        self.assertEqual((doc.amount_includes_vat, doc.document_amount, doc.vat_amount), (0, 240, 40))
        (line,) = doc.inventory
        self.assertEqual((line.item, line.qty, line.price, line.amount, line.vat_amount, line.total),
                         (item.name, 4, 50, 200, 40, 240))
        self.assertEqual(frappe.db.get_value("VAT Rate", line.vat_rate, "rate"), 20)
        self.assertTrue(doc.due_date)

    # ------------------------------------------------------------ the registry

    def test_the_list_keeps_the_incoming_documents_of_the_organization(self):
        party = make_counterparty(edrpou=_edrpou(), is_supplier=1)
        # a leading zero of ЄДРПОУ may be lost in M.E.Doc (a number): the row then has the number
        partner = int(party.edrpou) if party.edrpou.startswith("0") else party.edrpou
        rows = [
            self._row(1, CharCode="J1201016", Doc_type=10100, Doc_num="17", Vatsum=20),
            self._row(2, CharCode="J1201016", Doc_type=10100, Doc_move=1),  # outgoing
            self._row(3, CharCode="1С82ВН", Doc_type=10105, Firm_EDRPOU=_edrpou()),  # of another firm
            self._row(4, CharCode="1С83АЗ", Doc_type=10104),  # акт звірки
            self._row(5, Doc_type=10109),  # договір
            self._row(6, Doc_type=10105, Doc_move=2, Partner_EDRPOU=partner, Partner_IPN=""),
            self._row(7, CharCode="1C82АВР", Doc_type=10104, Doc_move=None, Sender=self.org.edrpou),
            self._row(8, CharCode="1С82РАХ", Doc_type=10103, Doc_move=None, Sender=self.buyer.edrpou),
            self._row(9, CharCode="J1201216", Doc_type=10101, Docsum="1 200,50"),
            self._row(10, CharCode="VS_VN1", Doc_type=10105),
        ]
        listed = {r["card_code"]: r for r in medoc_incoming.incoming_list(self.buyer.name, rows)["rows"]}
        self.assertEqual(sorted(listed, key=int), ["1", "4", "5", "6", "7", "9", "10"])
        self.assertEqual((listed["1"]["kind"], listed["1"]["importable"], listed["1"]["target_doctype"]),
                         ("ПН", True, "Incoming Tax Invoice"))
        self.assertEqual((listed["1"]["number"], listed["1"]["date"], listed["1"]["vat"]), ("17", self.day, 20))
        self.assertEqual(listed["1"]["edrpou"], self.org.edrpou)
        self.assertIsNone(listed["1"]["imported"])
        self.assertEqual(listed["1"]["row"]["CardCode"], 1)
        self.assertEqual((listed["4"]["kind"], listed["4"]["importable"]), ("Інший", False))
        self.assertIn("Акт звірки", listed["4"]["reason"])
        self.assertEqual((listed["5"]["kind"], listed["5"]["importable"]), ("Інший", False))
        self.assertEqual((listed["6"]["kind"], listed["6"]["target_doctype"]), ("Накладна", "Purchase Receipt"))
        self.assertEqual((listed["6"]["party"], listed["6"]["counterparty"], listed["6"]["edrpou"]),
                         (party.counterparty_name, party.name, party.edrpou))
        self.assertEqual((listed["7"]["kind"], listed["7"]["char_code"]), ("Акт", "1С82АВР"))
        self.assertEqual((listed["9"]["kind"], listed["9"]["total"]), ("РК", 1200.5))
        self.assertEqual((listed["10"]["kind"], listed["10"]["importable"]), ("Накладна", False))
        # a row that is not of the organization cannot be imported by hand either
        (result,) = self._import([{"card_code": 2, "row": rows[1], "data": {}}])
        self.assertFalse(result["ok"])
        self.assertIn("не вхідний документ", result["message"])
