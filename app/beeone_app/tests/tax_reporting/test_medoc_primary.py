# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Медове стикування» of the primary documents (docs/звітність/медове-стикування.md, «Первинні документи»;
tax_reporting/medoc_primary.py).

An organization paying VAT with its main account and head, a customer with ЄДРПОУ, ІПН and a contract. The payload of
a posted shipment, act, invoice for payment, act of reconciliation and the returns is the blank of M.E.Doc chosen as
«Медова стиковка» 6.58 does (VAT payer, «Сума включає ПДВ», 0 %), the header with our and the buyer's requisites and
totals, TAB1 (numbered, collapsed for a shipment, the services as «П»), the second pass of the discount; the page lists
the posted documents of the period with the states of M.E.Doc.
"""

import secrets
from unittest.mock import patch

import frappe

from beeone_app.tax_reporting import medoc_docking, medoc_primary
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import (
    make_accounting_policy,
    make_bank_account,
    make_currency,
    make_edrpou,
    make_organization,
    make_responsible_person,
)
from beeone_app.tests.factories.counterparties import make_contact_person, make_counterparty, make_counterparty_contract
from beeone_app.tests.factories.products import make_item, make_uom, make_vat_rate
from beeone_app.tests.factories.purchases import make_supplier_return
from beeone_app.tests.factories.sales import (
    make_customer_return,
    make_invoice_for_payment,
    make_sales_shipment,
    make_service_act,
)

SHIPMENT, ACT, INVOICE = "Sales Shipment", "Service Act", "Sales Invoice for Payment"
RECONCILIATION = "Reconciliation Act"
DAY = "2026-06-15"


def _digits(count):
    return "".join(secrets.choice("0123456789") for _ in range(count))


def _row(item, qty, price, discount=0, rate=None, **extra):
    """A row with «Сума включає ПДВ» at 20 %: amount = qty × price − discount, VAT inside the amount."""
    amount = round(qty * price - discount, 2)
    vat = round(amount * 20 / 120, 2) if rate else 0
    return {"item": item.name, "qty": qty, "uom_doctype": "UOM", "uom": item.stock_uom, "conversion_factor": 1,
            "price": price, "discount_amount": discount, "amount": amount, "vat_rate": rate or item.vat_rate,
            "vat_amount": vat, "total": amount, **extra}


class TestMedocPrimary(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.ipn = "4" + _digits(11)
        self.org = make_organization(vat_number=self.ipn, phone="+380441234567")
        make_accounting_policy(organization=self.org.name, vat_payer=1, vat_return_periodicity="month")
        self.currency = make_currency("UAH").name
        from beeone_app.company.settings import clear_settings_cache

        for field, value in {"accounting_currency": self.currency, "default_organization": self.org.name,
                             "use_fixed_assets": 1, "accounting_start_date": "2026-01-01"}.items():
            frappe.db.set_single_value("BeeOne Settings", field, value)
        clear_settings_cache()
        self.account = make_bank_account(owner=self.org.name, currency=self.currency)
        frappe.db.set_value("Organization", self.org.name, "main_bank_account", self.account.name)
        make_responsible_person(organization=self.org.name, responsible_kind="head",
                                person_name="Коваль Олена Петрівна", position_name="Директор")
        self.buyer_ipn = "3" + _digits(11)
        self.buyer_edrpou = make_edrpou(secrets.randbelow(3_000_000))
        self.party = make_counterparty(edrpou=self.buyer_edrpou, itn=self.buyer_ipn, full_name="ТОВ «Покупець»",
                                       branch_code="0007")
        # read-only on the form (filled from the contact information)
        frappe.db.set_value("Counterparty", self.party.name, {"legal_address": "м. Львів, вул. Зелена, 5",
                                                              "main_phone": "+380322000000"})
        self.contract = make_counterparty_contract(organization=self.org.name, counterparty=self.party.name,
                                                   settlement_currency=self.currency, contract_number="Д-15",
                                                   contract_date="2026-03-15")
        self.rate = make_vat_rate().name  # 20 %, taxable
        code = next(c for c in (_digits(3) for _ in range(50)) if not frappe.db.exists("UOM", {"code": c}))
        self.unit = make_uom(code=code, symbol="шт" + _digits(3))
        self.goods = make_item(item_name="Цвях будівельний", stock_uom=self.unit.name, vat_rate=self.rate,
                               sku="ЦВ-100")
        self.screw = make_item(item_name="Шуруп", stock_uom=self.unit.name, vat_rate=self.rate)
        self.service = make_item(item_name="Доставка", item_type="service", vat_rate=self.rate)

    # ------------------------------------------------------------------ helpers

    def _common(self):
        return {"organization": self.org.name, "counterparty": self.party.name, "contract": self.contract.name,
                "currency": self.currency, "posting_date": DAY, "amount_includes_vat": 1}

    def _post(self, doc):
        frappe.db.set_value(doc.doctype, doc.name, "docstatus", 1, update_modified=False)
        doc.docstatus = 1
        return doc

    def _shipment(self, **values):
        rows = [_row(self.goods, 2, 60, discount=12, rate=self.rate, stock_owner="own"),
                _row(self.goods, 1, 60, rate=self.rate, stock_owner="own"),
                _row(self.screw, 1, 120, rate=self.rate, stock_owner="own", content="Шуруп 4×40, коробка")]
        return self._post(make_sales_shipment(rows=rows, **{**self._common(), **values}))

    @staticmethod
    def _steps(payload):
        steps = payload["steps"]
        return steps[0]["rows"][0], steps[1]["rows"], (steps[2]["rows"][0] if len(steps) > 2 else None)

    # ------------------------------------------------------------------ Видаткова накладна

    def test_shipment_payload(self):
        doc = self._shipment()
        p = medoc_primary.payload_of(SHIPMENT, doc.name)
        self.assertEqual(p["blank"], "1С82ВН")
        self.assertEqual((p["kind"], p["period"], p["period_type"], p["date"]), ("primary", "2026-06-01", 0, DAY))
        self.assertEqual(p["id"], medoc_docking.medoc_id(SHIPMENT, doc.name))
        self.assertEqual(p["edrpou"], self.org.edrpou)
        self.assertEqual([s["dataset"] for s in p["steps"]], ["", "TAB1", ""])
        header, table, second = self._steps(p)
        self.assertEqual(header["DOCDATE"], {"date": DAY})
        self.assertEqual(header["NUM"], p["number"])
        self.assertTrue(header["NUM"])
        self.assertIn(header["NUM"], doc.name)
        self.assertEqual((header["FIRM_EDRPOU"], header["TEXT_FIRM_E_D"]), (self.org.edrpou, "код за ЄДРПОУ"))
        self.assertEqual(header["FIRM_NAME"], self.org.full_name)
        self.assertEqual(header["FIRM_INN"], self.ipn)
        self.assertEqual(header["FIRM_RS"], self.account.iban)
        self.assertEqual(header["FIRM_CBANK"], "300001")
        self.assertEqual(header["FIRM_TELEFON"], "+380441234567")
        self.assertEqual((header["SIDE_EDRPOU_K"], header["TEXT_SIDE_E_D"]), (self.buyer_edrpou, "код за ЄДРПОУ"))
        self.assertEqual(header["SIDE_CD_K"], "ТОВ «Покупець»")
        self.assertEqual(header["SIDE_CDINDTAXNUM_K"], self.buyer_ipn)
        self.assertEqual(header["SIDE_CDADR_K"], "м. Львів, вул. Зелена, 5")
        self.assertEqual(header["SIDE_TEL_K"], "+380322000000")
        self.assertEqual(header["SIDE_DEPT_K"], "0007")
        self.assertEqual((header["DOG_T"], header["DOG_NUM"], header["DOG_DATE"]), ("Договір:", "Д-15", "15.03.2026"))
        self.assertEqual((header["DOCSUM"], header["SUMPDV"], header["SUMWITHOUTPDV"]), (288, 48, 240))
        self.assertEqual((header["DOCSUM_TEXT"], header["SUMPDV_TEXT"]), (288, 48))
        self.assertEqual(header["KVO"], 2)
        self.assertEqual(header["TAXSYSTEM"], "Загальна система, платник ПДВ")
        self.assertEqual((header["VO_NAME"], header["VO_POSTNAME"]), ("Коваль Олена Петрівна", "Директор"))
        self.assertTrue(header["SKLAD_NAME"].startswith("Склад "))
        # no source in HiveFirm: not sent at all
        for field in ("FIRM_SRPNDS", "SIDE_OTV_FIO", "DOV_SERIA", "DOV_NOMER", "OSN_T"):
            self.assertNotIn(field, header)
        # the two rows of the same goods at the same price collapse (a shipment holds only goods in HiveFirm)
        self.assertEqual([r["TAB1_A1"] for r in table], [1, 2])
        goods, other = table
        self.assertEqual(goods["TAB1_NOMENKLATURA_NAME"], "Цвях будівельний")
        self.assertEqual(goods["TAB1_NOMENKLATURA_NUM"], "ЦВ-100")
        self.assertEqual(goods["TAB1_NOMENKLATURA_CHARCODEUMEASURE"], self.unit.symbol)
        self.assertEqual(goods["TAB1_NOMENKLATURA_NUMHBUMEASURE"], self.unit.code)
        self.assertEqual((goods["TAB1_A3"], goods["TAB1_A5"], goods["TAB1_A6"], goods["TAB1_A4"]), (3, 60, 168, 12))
        self.assertEqual((goods["TAB1_STAVKAPDV"], goods["TAB1_SUMPDV"], goods["TAB1_T"]), (20, 28, "Т"))
        self.assertEqual(other["TAB1_NOMENKLATURA_NAME"], "Шуруп 4×40, коробка")  # the content of the row
        self.assertEqual((other["TAB1_A3"], other["TAB1_A6"], other["TAB1_A4"], other["TAB1_T"]), (1, 120, 0, "Т"))
        self.assertEqual(second, {"ZNYGKA": 12})
        # the same document always has the same ExDocID
        self.assertEqual(medoc_primary.payload_of(SHIPMENT, doc.name)["id"], p["id"])

    def test_shipment_blanks(self):
        doc = self._shipment()
        blank = medoc_primary.DOCTYPES[SHIPMENT]["blank"]
        doc.amount_includes_vat = 0
        self.assertEqual(blank(doc), "1С82ВН0")
        doc.amount_includes_vat, doc.vat_taxation = 1, "not_taxable"
        self.assertEqual(blank(doc), "1С82ВНБ")
        # an organization that does not pay VAT
        other = make_organization()
        make_accounting_policy(organization=other.name, vat_payer=0)
        doc.organization, doc.vat_taxation = other.name, "taxable"
        self.assertEqual(blank(doc), "1С82ВНБ")
        # without VAT the rows carry no rate and no VAT sum
        frappe.db.set_value(SHIPMENT, doc.name, "amount_includes_vat", 0)
        header, table, _second = self._steps(medoc_primary.payload_of(SHIPMENT, doc.name))
        self.assertNotIn("TAB1_STAVKAPDV", table[0])
        self.assertNotIn("TAB1_SUMPDV", table[0])

    def test_sole_proprietor_codes(self):
        fop = make_organization(legal_entity_kind="individual_entrepreneur")
        requisites = medoc_primary.organization_of(fop.name)
        self.assertEqual((requisites.code, requisites.code_text), (fop.rnokpp, "код за ДРФО"))
        person = make_counterparty(counterparty_kind="individual", edrpou="")
        self.assertEqual(medoc_primary.counterparty_of(person.name).code_text, "код за ДРФО")

    # ------------------------------------------------------------------ Акт виконаних робіт

    def test_act_payload(self):
        make_contact_person(counterparty=self.party.name, contact_name="Мельник Іван", position="Генеральний директор",
                            contact_role="director")
        rows = [_row(self.service, 2, 300, discount=60, rate=self.rate, content="Монтаж"),
                _row(self.service, 1, 120, rate=self.rate)]
        doc = self._post(make_service_act(rows=rows, **self._common()))
        p = medoc_primary.payload_of(ACT, doc.name)
        self.assertEqual(p["blank"], "1С82АВР")
        header, table, second = self._steps(p)
        self.assertEqual(header["DOCDATE"], {"date": DAY})
        self.assertEqual(header["FIRM_EDRPOU"], self.org.edrpou)
        self.assertEqual(header["SIDE_EDRPOU_K"], self.buyer_edrpou)
        self.assertEqual((header["DOCSUM"], header["SUMPDV"], header["SUMWITHOUTPDV"]), (660, 110, 550))
        self.assertEqual(header["SO"], "Загальна система, платник ПДВ")
        self.assertEqual((header["FIRM_RUK"], header["FIRM_RUKPOS"]), ("Коваль Олена Петрівна", "Директор"))
        self.assertEqual((header["SIDE_DIR_FIO"], header["SIDE_DIR_POS"]), ("Мельник Іван", "Генеральний директор"))
        self.assertEqual((header["DOG_NUM_T"], header["DOG_NUM"], header["DOG_DATA_T"], header["DOG_DATE"]),
                         ("№", "Д-15", "від", "15.03.2026"))
        # without a customer order the processing writes the empty basis
        self.assertEqual((header["OSN_T"], header["OSN_NOMER"]), ("", ""))
        self.assertNotIn("KVO", header)
        # the rows of an act are numbered by TAB1_A (not TAB1_A1) and are not collapsed
        self.assertEqual([r["TAB1_A"] for r in table], [1, 2])
        self.assertNotIn("TAB1_A1", table[0])
        self.assertEqual(table[0]["TAB1_NOMENKLATURA_NAME"], "Монтаж")
        self.assertEqual(table[1]["TAB1_NOMENKLATURA_NAME"], "Доставка")
        self.assertEqual((table[0]["TAB1_A3"], table[0]["TAB1_A5"], table[0]["TAB1_A6"], table[0]["TAB1_A4"]),
                         (2, 300, 540, 60))
        self.assertEqual((table[0]["TAB1_STAVKAPDV"], table[0]["TAB1_SUMPDV"]), (20, 90))
        self.assertEqual(second, {"ZNYGKA": 60})

    def test_act_blanks(self):
        doc = make_service_act(rows=[_row(self.service, 1, 120, rate=self.rate)], **self._common())
        self.assertEqual(medoc_primary.act_blank(doc), "1С82АВР")
        doc.amount_includes_vat = 0
        self.assertEqual(medoc_primary.act_blank(doc), "1С82АВР0")
        doc.vat_taxation = "not_taxable"
        self.assertEqual(medoc_primary.act_blank(doc), "1С82АВРБ")
        # a row at 0 % takes 1САКТ / 1САКТ0 before the VAT settings
        with patch.object(medoc_primary, "_rate", lambda name: {"percent": 0, "zero": True}):
            self.assertEqual(medoc_primary.act_blank(doc), "1САКТ0")
            doc.amount_includes_vat = 1
            self.assertEqual(medoc_primary.act_blank(doc), "1САКТ")

    # ------------------------------------------------------------------ Рахунок на оплату

    def test_invoice_payload(self):
        doc = self._post(make_invoice_for_payment(
            bank_account=self.account.name, inventory=[_row(self.goods, 4, 25, rate=self.rate),
                                                       _row(self.service, 1, 60, rate=self.rate)],
            **self._common()))
        p = medoc_primary.payload_of(INVOICE, doc.name)
        self.assertEqual(p["blank"], "1С82РАХ")
        header, table, second = self._steps(p)
        self.assertEqual(header["NUM"], p["number"])
        self.assertEqual(header["FIRM_RS"], self.account.iban)
        self.assertEqual((header["DOG_NUM_T"], header["DOG_NUM"], header["DOG_DATA_T"]), ("№", "Д-15", "від"))
        self.assertEqual((header["DOCSUM"], header["SUMPDV"], header["KVO"]), (160, 26.67, 2))
        self.assertNotIn("VO_NAME", header)  # no responsible on the invoice
        self.assertEqual([r["TAB1_A1"] for r in table], [1, 2])
        self.assertEqual([r["TAB1_T"] for r in table], ["Т", "П"])
        # a service of the invoice has the base unit of the item, not «грн.»
        self.assertNotEqual(table[1]["TAB1_NOMENKLATURA_CHARCODEUMEASURE"], "грн.")
        self.assertEqual((table[0]["TAB1_A3"], table[0]["TAB1_A5"], table[0]["TAB1_A6"]), (4, 25, 100))
        self.assertEqual(table[0]["TAB1_STAVKAPDV"], 20)
        self.assertEqual(second, {"ZNYGKA": 0})

    # ------------------------------------------------------------------ Акт звірки

    def test_reconciliation_payload(self):
        link = {"document_type": "Counterparty Contract", "document": self.contract.name}
        doc = frappe.get_doc({
            "doctype": RECONCILIATION, "posting_date": "2026-06-30", "organization": self.org.name,
            "counterparty": self.party.name, "contract": self.contract.name, "currency": self.currency,
            "period_from": "2026-06-01", "period_to": "2026-06-30", "state": "agreed",
            "our_records": [
                {"operation_date": DAY, "description": "Видаткова накладна № 5 від 15.06.2026", "our_debit": 1000,
                 **link},
                {"operation_date": "2026-06-20", "description": "Оплата № 7", "our_credit": 400, **link}],
            "their_records": [
                {"operation_date": DAY, "description": "Прибуткова № 5", "their_credit": 1000},
                {"operation_date": "2026-06-20", "description": "Платіж № 7", "their_debit": 400}],
        }).insert(ignore_permissions=True)
        p = medoc_primary.payload_of(RECONCILIATION, doc.name)
        self.assertEqual(p["blank"], "1С82АЗ")
        header, table, second = self._steps(p)
        self.assertEqual(header["DOCDATE"], {"date": "2026-06-30"})
        self.assertEqual((header["DATA_BEG"], header["DATA_END"]), ({"date": "2026-06-01"}, {"date": "2026-06-30"}))
        self.assertEqual((header["ZA_DOGOVOROM"], header["DOG_NUM"]), ("за договором", "Д-15"))
        self.assertEqual(header["SIDE_EDRPOU_K"], self.buyer_edrpou)
        self.assertEqual((header["SNK_ORG"], header["SND_SIDE"]), (0, 0))
        self.assertEqual(len(table), 2)
        self.assertEqual(table[0]["TAB1_DOC_ORG"], "Видаткова накладна № 5 від 15.06.2026")
        self.assertEqual((table[0]["TAB1_DT_ORG"], table[0]["TAB1_KT_SIDE"]), (1000, 1000))
        self.assertEqual((table[1]["TAB1_KT_ORG"], table[1]["TAB1_DT_SIDE"]), (400, 400))
        self.assertEqual((second["OB_DT_ORG"], second["OB_KT_ORG"]), (1000, 400))
        self.assertEqual((second["OB_DT_SIDE"], second["OB_KT_SIDE"]), (400, 1000))
        self.assertEqual((second["SK_DT_ORG"], second["SK_KT_ORG"], second["DOCSUM"]), (600, 0, 600))
        self.assertEqual(second["NA_KORIST"], self.org.full_name)
        self.assertEqual((second["SK_DT_SIDE"], second["SK_KT_SIDE"]), (0, 600))
        self.assertEqual((second["SV_NA_KORIST"], second["SV_DOCSUM"]), (self.org.full_name, 600))
        self.assertNotIn("REZ_T", second)  # the balances agree

    # ------------------------------------------------------------------ Повернення

    def test_customer_return_payload(self):
        doc = self._post(make_customer_return(rows=[_row(self.goods, 2, 60, rate=self.rate)], **self._common()))
        p = medoc_primary.payload_of("Customer Return", doc.name)
        self.assertEqual(p["blank"], "101")
        self.assertEqual([s["dataset"] for s in p["steps"]], ["", "TAB1"])  # no second pass
        header, table, _second = self._steps(p)
        self.assertEqual((header["FIRM_EDRPOU"], header["SIDE_EDRPOU_K"]), (self.org.edrpou, self.buyer_edrpou))
        self.assertNotIn("TEXT_FIRM_E_D", header)
        self.assertEqual((header["DOCSUM"], header["SUMPDV"], header["KVO"]), (120, 20, 1))
        self.assertEqual(header["DOG_NUM"], "Д-15")
        self.assertEqual(table, [{"TAB1_A1": 1, "TAB1_NOMENKLATURA_NAME": "Цвях будівельний",
                                  "TAB1_NOMENKLATURA_CHARCODEUMEASURE": self.unit.symbol, "TAB1_A3": 2,
                                  "TAB1_A5": 60, "TAB1_A6": 120}])

    def test_supplier_return_payload(self):
        paint = make_item(item_name="Фарба", stock_uom=self.unit.name, vat_rate=self.rate)
        row = {"item": paint.name, "qty": 3, "uom_doctype": "UOM", "uom": self.unit.name, "conversion_factor": 1,
               "price": 10, "amount": 30, "vat_rate": self.rate, "vat_amount": 0, "total": 30}
        doc = self._post(make_supplier_return(organization=self.org.name, currency=self.currency, inventory=[row],
                                              posting_date=DAY))
        p = medoc_primary.payload_of("Supplier Return", doc.name)
        self.assertEqual(p["blank"], "102_1")  # without VAT
        header, table, _second = self._steps(p)
        self.assertEqual(header["FIRM_EDRPOU"], self.org.edrpou)
        self.assertEqual((header["DOCSUM"], header["SUMPDV"]), (30, 0))
        self.assertEqual(table[0]["TAB1_MOMENKLATURA_NAME"], "Фарба")
        self.assertEqual((table[0]["TAB1_A1"], table[0]["TAB1_A3"], table[0]["TAB1_A6"]), (1, 3, 30))
        doc.inventory[0].vat_amount = 6
        self.assertEqual(medoc_primary.supplier_return_blank(doc), "102_2")
        doc.amount_includes_vat = 1
        self.assertEqual(medoc_primary.supplier_return_blank(doc), "102")

    # ------------------------------------------------------------------ the page

    def test_documents_and_states(self):
        shipment = self._shipment()
        act = self._post(make_service_act(rows=[_row(self.service, 1, 120, rate=self.rate)], **self._common()))
        draft = make_sales_shipment(**{**self._common(), "amount_includes_vat": 0})
        marked = self._shipment()
        frappe.db.set_value(SHIPMENT, marked.name, "deletion_mark", 1)
        july = self._shipment(posting_date="2026-07-01")
        other = make_counterparty()
        other_contract = make_counterparty_contract(organization=self.org.name, counterparty=other.name,
                                                    settlement_currency=self.currency)
        foreign = self._shipment(counterparty=other.name, contract=other_contract.name)

        rows = medoc_primary.documents(self.org.name, "2026-06-01", "2026-06-30")["rows"]
        names = [r["name"] for r in rows]
        self.assertEqual(set(names), {shipment.name, act.name, foreign.name})
        for name in (draft.name, marked.name, july.name):
            self.assertNotIn(name, names)
        row = next(r for r in rows if r["name"] == shipment.name)
        self.assertEqual((row["doctype"], row["type"], row["date"]), (SHIPMENT, "Видаткова накладна", DAY))
        self.assertEqual((row["party"], row["edrpou"], row["total"]), (self.party.counterparty_name,
                                                                       self.buyer_edrpou, 288))
        self.assertEqual(row["number"], medoc_primary.print_number(shipment))
        self.assertEqual(row["medoc_id"], medoc_docking.medoc_id(SHIPMENT, shipment.name))
        self.assertEqual((row["transferred_at"], row["status"], row["send_status"]), (None, "", None))

        only_acts = medoc_primary.documents(self.org.name, "2026-06-01", "2026-06-30", kind=ACT)["rows"]
        self.assertEqual([r["name"] for r in only_acts], [act.name])
        of_party = medoc_primary.documents(self.org.name, "2026-06-01", "2026-06-30",
                                           counterparty=other.name)["rows"]
        self.assertEqual([r["name"] for r in of_party], [foreign.name])

        # the answer of the connector becomes the state of the row
        medoc_docking.save_results([{"doctype": SHIPMENT, "name": shipment.name, "ok": True,
                                     "id": row["medoc_id"], "send_status": 0, "doc_status": 2}])
        row = next(r for r in medoc_primary.documents(self.org.name, "2026-06-01", "2026-06-30")["rows"]
                   if r["name"] == shipment.name)
        self.assertTrue(row["transferred_at"])
        self.assertEqual((row["send_status"], row["doc_status"]), (0, 2))
        self.assertEqual(row["status"], "Готується, Правильний")

    def test_payloads_through_docking(self):
        posted = self._shipment()
        draft = make_sales_shipment(**self._common())
        out = medoc_docking.payloads([{"doctype": SHIPMENT, "name": posted.name},
                                      {"doctype": SHIPMENT, "name": draft.name}])
        self.assertEqual([d["name"] for d in out["docs"]], [posted.name])
        self.assertEqual(out["docs"][0]["kind"], "primary")
        self.assertEqual([e["name"] for e in out["errors"]], [draft.name])
        self.assertIn(SHIPMENT, medoc_docking.settings()["primary_kinds"])
