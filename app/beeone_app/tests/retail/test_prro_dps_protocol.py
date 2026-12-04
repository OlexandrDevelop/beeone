# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Provider PRRO of the DPS (ROZ-035) over the official API of the fiscal server.

Single source of truth: docs/роздріб/фіскальні-пристрої.md (ПРРО ДПС); the protocol is «Опис АРІ фіскального сервера
контролюючого органу» (v.08.08.2025), the documents are validated with its schemas (beeone_app/retail/fiscal/xsd).
No network: the transport is a stub, the signature is the platform emulator (the server signs the tickets with it too).
"""

import json
import os
from unittest.mock import patch

import frappe
from frappe.beeone.providers.fiscal import Z_KEYS, FiscalError, FiscalOffline
from frappe.beeone.providers.signature import ProviderKey, SignatureEmulator
from lxml import etree

from beeone_app.retail.fiscal import dps, dps_xml
from beeone_app.retail.fiscal.dps import CACHE_PREFIX, DpsDevice
from beeone_app.retail.fiscal.hosts import ALLOWED_HOSTS
from beeone_app.retail.fiscal.http import HttpResponse, HttpTransport, TransportDown
from beeone_app.tests.base import HiveFirmTestCase

XSD_DIR = os.path.join(os.path.dirname(dps_xml.__file__), "xsd")
FISCAL_NUMBER = "4000000001"
KEY = ProviderKey(b"cashier-key", "key-password")
SERVER_KEY = ProviderKey(b"dps-fiscal-server")


def schema(name):
    return etree.XMLSchema(etree.parse(os.path.join(XSD_DIR, name)))


def state(next_local=10, shift=0, name="Касир Тест", **extra):
    """The answer to TransactionsRegistrarState with the tax object (the fields of the API)."""
    return {
        "UID": "x", "ShiftState": shift, "ShiftId": 77 if shift else None, "ZRepPresent": False, "Testing": False,
        "Name": name if shift else None, "FirstLocalNum": 0, "NextLocalNum": next_local, "OfflineSupported": True,
        "TaxObject": {
            "Entity": 1, "TaxObjGuid": "g", "TaxObjId": 2, "SingleTax": False, "Name": "Магазин «Сонечко»",
            "Address": "УКРАЇНА, м. Київ, вул. Сонячна, 27", "Tin": "12345678", "Ipn": "123456789012",
            "OrgName": "ТОВ «Тестова організація»", "ChiefCashier": False,
            "TransactionsRegistrars": [{"NumFiscal": int(FISCAL_NUMBER), "NumLocal": 3, "Name": "Каса 3", "Closed": False}],
        },
        **extra,
    }


def ticket(local=10, fiscal="123456789", error=None, text=None, when=("26112026", "101530"), **extra):
    """A TICKET of the server (ticket01.xsd) signed with the server key."""
    parts = [f"<UID>u</UID><ORDERDATE>{when[0]}</ORDERDATE><ORDERTIME>{when[1]}</ORDERTIME><ORDERNUM>{local}</ORDERNUM>"]
    if fiscal:
        parts.append(f"<ORDERTAXNUM>{fiscal}</ORDERTAXNUM>")
    for tag, value in extra.items():
        parts.append(f"<{tag.upper()}>{value}</{tag.upper()}>")
    if error:
        parts.append(f"<ERRORCODE>{error}</ERRORCODE><ERRORTEXT>{text}</ERRORTEXT>")
    parts.append("<VER>1</VER>")
    xml = ('<?xml version="1.0" encoding="windows-1251"?><TICKET>' + "".join(parts) + "</TICKET>").encode("cp1251")
    schema("ticket01.xsd").assertValid(etree.fromstring(xml))
    response = HttpResponse(status=200, text="")
    response.content = SignatureEmulator().sign(SERVER_KEY, xml)
    return response


def totals(shift=1, z_present=False):
    return {
        "UID": "x", "ShiftState": shift, "ZRepPresent": z_present, "ZRepFiscalNum": "999" if z_present else None,
        "Totals": {
            "Real": {"Sum": 234.99, "OrdersCount": 2, "PayForm": [
                {"PayFormCode": 0, "PayFormName": "ГОТІВКА", "Sum": 150.0},
                {"PayFormCode": 1, "PayFormName": "КАРТКА", "Sum": 84.99},
            ], "Tax": [{"Type": 0, "Name": "ПДВ", "Letter": "А", "Prc": 20.0, "Sign": False, "Turnover": 234.99, "SourceSum": 234.99, "Sum": 39.17}]},
            "Ret": {"Sum": 10.0, "OrdersCount": 1, "PayForm": [{"PayFormCode": 0, "PayFormName": "ГОТІВКА", "Sum": 10.0}]},
            "ServiceInput": 500.0, "ServiceOutput": 120.5,
        },
    }


class Stub:
    """Answers in turn; every request is kept with the signed body opened."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.sent = []

    def request(self, method, url, headers=None, json=None, data=None, timeout=15):
        signed, _signer = SignatureEmulator().verify(data)
        self.sent.append({"method": method, "url": url, "headers": headers, "data": signed, "raw": data})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, HttpResponse):
            return answer
        return HttpResponse(status=200, json=answer)

    def documents(self):
        return [s["data"] for s in self.sent if s["url"].endswith("/doc")]

    def commands(self):
        return [json.loads(s["data"]) for s in self.sent if s["url"].endswith("/cmd")]


class LevelSignature(SignatureEmulator):
    """The emulator that remembers the requested CAdES level."""

    def __init__(self):
        self.levels = []

    def sign(self, key, data, level=None):
        self.levels.append(level)
        return super().sign(key, data, level)


RECEIPT = {
    "id": "6F9619FF-8B86-D011-B42D-00CF4FC964FF",
    "goods": [
        {"code": "00001", "name": "Хліб «Київський» ʼ", "quantity": 2000, "price": 5500, "discount": 1000, "vat_group": "А"},
        {"code": "00002", "name": "Молоко", "quantity": 1500, "price": 8999, "discount": 0, "vat_group": "Б"},
        {"code": "00003", "name": "Послуга", "quantity": 1000, "price": 1000, "discount": 0, "vat_group": "Г"},
    ],
    "payments": {"cash": 15000, "card": 9499},
    "total": 24499,
    "created_at": "2026-11-26T10:15:30",
}


def head(xml: bytes, name):
    return etree.fromstring(xml).findtext(f"CHECKHEAD/{name}") or etree.fromstring(xml).findtext(f"ZREPHEAD/{name}")


class TestDpsProtocol(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.cache().delete_keys(CACHE_PREFIX)
        self.real_load_kep_key = dps.load_kep_key
        patcher = patch.object(dps, "load_kep_key", return_value=KEY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def device(self, *answers, test_mode=0, signature=None):
        stub = Stub(*answers)
        config = {"fiscal_number": FISCAL_NUMBER, "test_mode": test_mode, "kep_setting": "KEP-1"}
        return DpsDevice(config, stub, signature=signature or SignatureEmulator()), stub

    # --- documents -------------------------------------------------------------------------------------------------

    def test_sale_check_is_a_signed_cp1251_check01_document_with_the_seller_of_the_tax_object(self):
        signature = LevelSignature()
        device, stub = self.device(state(next_local=10, shift=1), ticket(local=10, fiscal="123456789"), signature=signature)
        out = device.sell(RECEIPT)

        self.assertEqual(out["fiscal_code"], "123456789")
        self.assertEqual(out["fiscal_datetime"], "2026-11-26T10:15:30")
        self.assertIn("id=123456789", out["qr"])
        self.assertIn(f"fn={FISCAL_NUMBER}", out["qr"])
        state_cmd = stub.commands()[0]
        self.assertEqual(state_cmd["Command"], "TransactionsRegistrarState")
        self.assertEqual(state_cmd["NumFiscal"], int(FISCAL_NUMBER))
        self.assertTrue(state_cmd["IncludeTaxObject"])
        sent = stub.sent[-1]
        self.assertEqual(sent["url"], "https://fs.tax.gov.ua:8643/fs/doc")
        self.assertEqual(sent["headers"]["Content-Type"], "application/octet-stream")
        self.assertEqual(stub.sent[0]["url"], "https://fs.tax.gov.ua:8643/fs/cmd")
        self.assertEqual(set(signature.levels), {"CAdES-T"})

        xml = sent["data"]
        self.assertTrue(xml.startswith(b"<?xml version='1.0' encoding='windows-1251'?>"))
        self.assertIn("Хліб".encode("cp1251"), xml)
        self.assertIn(b"&#700;", xml)  # the Ukrainian apostrophe has no place in windows-1251
        schema("check01.xsd").assertValid(etree.fromstring(xml))
        root = etree.fromstring(xml)
        self.assertEqual(head(xml, "DOCTYPE"), "0")
        self.assertEqual(head(xml, "DOCSUBTYPE"), "0")
        self.assertEqual(head(xml, "UID"), RECEIPT["id"])
        self.assertEqual(head(xml, "TIN"), "12345678")
        self.assertEqual(head(xml, "ORGNM"), "ТОВ «Тестова організація»")
        self.assertEqual(head(xml, "POINTNM"), "Магазин «Сонечко»")
        self.assertEqual(head(xml, "ORDERDATE"), "26112026")
        self.assertEqual(head(xml, "ORDERTIME"), "101530")
        self.assertEqual(head(xml, "ORDERNUM"), "10")
        self.assertEqual(head(xml, "CASHDESKNUM"), "3")
        self.assertEqual(head(xml, "CASHREGISTERNUM"), FISCAL_NUMBER)
        self.assertEqual(head(xml, "CASHIER"), "Касир Тест")
        self.assertIsNone(head(xml, "TESTING"))
        self.assertEqual(root.findtext("CHECKTOTAL/SUM"), "244.99")
        self.assertEqual(root.findtext("CHECKTOTAL/DISCOUNTSUM"), "10.00")
        pays = [(r.findtext("PAYFORMCD"), r.findtext("SUM")) for r in root.findall("CHECKPAY/ROW")]
        self.assertEqual(pays, [("0", "150.00"), ("1", "94.99")])
        taxes = [(r.findtext("LETTER"), r.findtext("PRC"), r.findtext("TURNOVER"), r.findtext("SOURCESUM"), r.findtext("SUM"))
                 for r in root.findall("CHECKTAX/ROW")]
        self.assertEqual(taxes, [("А", "20.00", "110.00", "100.00", "16.67"), ("Б", "7.00", "134.99", "134.99", "8.83")])
        rows = root.findall("CHECKBODY/ROW")
        self.assertEqual([r.get("ROWNUM") for r in rows], ["1", "2", "3"])
        self.assertEqual(
            [(r.findtext("AMOUNT"), r.findtext("PRICE"), r.findtext("COST"), r.findtext("LETTERS"), r.findtext("DISCOUNTSUM")) for r in rows],
            [("2.000", "55.00", "110.00", "А", "10.00"), ("1.500", "89.99", "134.99", "Б", None), ("1.000", "10.00", "10.00", "Г", None)],
        )

    def test_return_check_has_subtype_1_and_the_fiscal_number_of_the_sale(self):
        device, stub = self.device(state(next_local=5, shift=1), ticket(local=5, fiscal="223"))
        out = device.refund({**RECEIPT, "related_id": "123456789"})
        self.assertEqual(out["fiscal_code"], "223")
        xml = stub.documents()[0]
        schema("check01.xsd").assertValid(etree.fromstring(xml))
        self.assertEqual(head(xml, "DOCSUBTYPE"), "1")
        self.assertEqual(head(xml, "ORDERRETNUM"), "123456789")

    def test_return_without_the_sale_number_is_refused_before_the_server(self):
        device, stub = self.device()
        with self.assertRaises(FiscalError):
            device.refund(dict(RECEIPT))
        self.assertEqual(stub.sent, [])

    def test_service_in_and_out_are_checks_of_subtype_2_and_4_with_the_total(self):
        device, stub = self.device(state(next_local=1, shift=1), ticket(local=1, fiscal="31"), ticket(local=2, fiscal="32"))
        self.assertEqual(device.service_in(50000), {"fiscal_code": "31"})
        self.assertEqual(device.service_out(12050), {"fiscal_code": "32"})
        first, second = stub.documents()
        for xml in (first, second):
            schema("check01.xsd").assertValid(etree.fromstring(xml))
        self.assertEqual((head(first, "DOCSUBTYPE"), etree.fromstring(first).findtext("CHECKTOTAL/SUM")), ("2", "500.00"))
        self.assertEqual((head(second, "DOCSUBTYPE"), etree.fromstring(second).findtext("CHECKTOTAL/SUM")), ("4", "120.50"))
        self.assertEqual((head(first, "ORDERNUM"), head(second, "ORDERNUM")), ("1", "2"))

    def test_open_and_close_shift_number_every_document_in_turn_and_the_z_report_is_zrep01(self):
        device, stub = self.device(
            state(next_local=20),  # before the opening
            ticket(local=20, fiscal="5001", offlinesessionid=8256, offlineseed=179625192271939),
            state(next_local=21, shift=1),  # after it: the cashier of the shift
            totals(),
            ticket(local=21, fiscal="5002"),  # Z report
            ticket(local=22, fiscal="5003"),  # closing
        )
        opened = device.open_shift()
        self.assertEqual(opened["shift_id"], "5001")
        self.assertEqual(opened["opened_at"], "2026-11-26 10:15:30")
        self.assertEqual(frappe.cache().get_value(f"{CACHE_PREFIX}:{FISCAL_NUMBER}:offline_session"), {"id": "8256", "seed": "179625192271939"})

        closed = device.close_shift()
        self.assertEqual(closed["z_report_no"], "5002")
        self.assertEqual(
            {k: closed[k] for k in Z_KEYS},
            {"sell_cash": 15000, "sell_card": 8499, "return_cash": 1000, "return_card": 0, "service_in": 50000, "service_out": 12050,
             "receipts_count": 2, "returns_count": 1},
        )
        self.assertEqual([c["Command"] for c in stub.commands()], ["TransactionsRegistrarState", "TransactionsRegistrarState", "LastShiftTotals"])
        open_doc, z_doc, close_doc = stub.documents()
        schema("check01.xsd").assertValid(etree.fromstring(open_doc))
        schema("check01.xsd").assertValid(etree.fromstring(close_doc))
        schema("zrep01.xsd").assertValid(etree.fromstring(z_doc))
        self.assertEqual(head(open_doc, "DOCTYPE"), "100")
        self.assertIsNone(head(open_doc, "DOCSUBTYPE"))
        self.assertEqual(head(close_doc, "DOCTYPE"), "101")
        self.assertEqual([head(x, "ORDERNUM") for x in (open_doc, z_doc, close_doc)], ["20", "21", "22"])
        z = etree.fromstring(z_doc)
        self.assertEqual(z.tag, "ZREP")
        self.assertEqual((z.findtext("ZREPREALIZ/SUM"), z.findtext("ZREPREALIZ/ORDERSCNT")), ("234.99", "2"))
        self.assertEqual([r.findtext("SUM") for r in z.findall("ZREPREALIZ/PAYFORMS/ROW")], ["150.00", "84.99"])
        self.assertEqual(z.findtext("ZREPREALIZ/TAXES/ROW/SUM"), "39.17")
        self.assertEqual((z.findtext("ZREPRETURN/SUM"), z.findtext("ZREPBODY/SERVICEINPUT"), z.findtext("ZREPBODY/SERVICEOUTPUT")), ("10.00", "500.00", "120.50"))
        self.assertEqual(head(close_doc, "CASHIER"), "Касир Тест")

    def test_a_z_report_registered_before_is_not_sent_again_on_closing(self):
        device, stub = self.device(totals(z_present=True), state(next_local=30, shift=1), ticket(local=30, fiscal="7003"))
        closed = device.close_shift()
        self.assertEqual(closed["z_report_no"], "999")
        self.assertEqual([head(x, "DOCTYPE") for x in stub.documents()], ["101"])

    def test_x_report_reads_the_totals_of_the_server_in_kopecks(self):
        device, stub = self.device(totals())
        report = device.x_report()
        self.assertEqual(report["sell_card"], 8499)
        self.assertEqual(report["service_out"], 12050)
        self.assertEqual(stub.commands()[0]["Command"], "LastShiftTotals")
        self.assertEqual(stub.documents(), [])

    def test_x_report_of_a_closed_shift_is_refused(self):
        device, _stub = self.device(totals(shift=0))
        with self.assertRaises(FiscalError):
            device.x_report()

    def test_test_mode_puts_testing_into_the_checks_and_the_z_report(self):
        device, stub = self.device(
            state(next_local=1), ticket(local=1, fiscal="1"), state(next_local=2, shift=1), ticket(local=2, fiscal="2"),
            totals(), ticket(local=3, fiscal="3"), ticket(local=4, fiscal="4"), test_mode=1,
        )
        device.open_shift()
        device.sell(RECEIPT)
        device.close_shift()
        documents = stub.documents()
        self.assertEqual(len(documents), 4)
        for xml in documents:
            self.assertEqual(head(xml, "TESTING"), "true")
            name = "zrep01.xsd" if etree.fromstring(xml).tag == "ZREP" else "check01.xsd"
            schema(name).assertValid(etree.fromstring(xml))

    # --- answers ---------------------------------------------------------------------------------------------------

    def test_a_ticket_with_an_error_code_raises_fiscal_error_with_its_text(self):
        device, _stub = self.device(state(shift=1), ticket(fiscal=None, error=5, text="Зміну для ПРРО наразі не відкрито"))
        with self.assertRaises(FiscalError) as caught:
            device.sell(RECEIPT)
        self.assertEqual(str(caught.exception), "Зміну для ПРРО наразі не відкрито")

    def test_a_refused_local_number_reloads_the_state_and_sends_once_more_with_the_next_number(self):
        device, stub = self.device(
            state(next_local=10, shift=1),
            ticket(local=10, fiscal=None, error=7, text="Некоректний локальний номер чека"),
            state(next_local=14, shift=1),
            ticket(local=14, fiscal="777"),
        )
        self.assertEqual(device.sell(RECEIPT)["fiscal_code"], "777")
        self.assertEqual([head(x, "ORDERNUM") for x in stub.documents()], ["10", "14"])
        self.assertEqual(device.next_local_number(), 15)

    def test_a_receipt_sent_again_after_a_lost_answer_takes_the_registered_document(self):
        device, stub = self.device(state(next_local=10, shift=1), TransportDown("timeout"))
        with self.assertRaises(FiscalOffline):
            device.sell(RECEIPT)
        stub.answers = [{"UID": "x", "NumFiscal": "4242", "DocClass": "Check", "CheckDocType": "SaleGoods", "CheckDocSubType": "CheckGoods"}]
        out = device.sell(RECEIPT)
        self.assertEqual(out["fiscal_code"], "4242")
        info = stub.commands()[-1]
        self.assertEqual((info["Command"], info["NumLocal"]), ("DocumentInfoByLocalNum", 10))
        self.assertEqual(len(stub.documents()), 1)

    def test_a_receipt_not_registered_before_is_sent_with_its_number(self):
        device, stub = self.device(state(next_local=10, shift=1), TransportDown("timeout"))
        with self.assertRaises(FiscalOffline):
            device.sell(RECEIPT)
        stub.answers = [HttpResponse(status=204), ticket(local=11, fiscal="88")]
        self.assertEqual(device.sell(RECEIPT)["fiscal_code"], "88")
        self.assertEqual(head(stub.documents()[-1], "ORDERNUM"), "11")

    def test_a_ticket_with_a_bad_signature_is_refused(self):
        bad = HttpResponse(status=200, text="")
        bad.content = b"<TICKET>not signed</TICKET>"
        device, _stub = self.device(state(shift=1), bad)
        with self.assertRaises(FiscalError) as caught:
            device.sell(RECEIPT)
        self.assertNotIsInstance(caught.exception, FiscalOffline)

    def test_an_http_error_of_the_server_gives_its_text(self):
        device, _stub = self.device(HttpResponse(status=404, text="Код помилки: 1 TransactionsRegistrarAbsent\r\nПРРО не зареєстрований"))
        with self.assertRaises(FiscalError) as caught:
            device.sell(RECEIPT)
        self.assertIn("ПРРО не зареєстрований", str(caught.exception))

    # --- no connection ---------------------------------------------------------------------------------------------

    def test_no_connection_on_a_receipt_raises_fiscal_offline(self):
        device, _stub = self.device(TransportDown("connection refused"))
        with self.assertRaises(FiscalOffline):
            device.sell(RECEIPT)
        device, _stub = self.device(state(shift=1), HttpResponse(status=503, text="Service Unavailable"))
        with self.assertRaises(FiscalOffline):
            device.sell(RECEIPT)

    def test_no_connection_on_a_shift_command_is_an_error_not_offline(self):
        device, _stub = self.device(TransportDown("connection refused"))
        with self.assertRaises(FiscalError) as caught:
            device.open_shift()
        self.assertNotIsInstance(caught.exception, FiscalOffline)

    def test_ping_reads_the_registrar_and_is_offline_without_the_server(self):
        device, stub = self.device(state())
        self.assertEqual(device.ping(), {"fiscal_number": FISCAL_NUMBER, "serial_number": "3"})
        self.assertEqual(stub.sent[0]["headers"]["Content-Type"], "application/octet-stream")
        device, _stub = self.device(TransportDown("down"))
        with self.assertRaises(FiscalOffline):
            device.ping()

    # --- wiring ----------------------------------------------------------------------------------------------------

    def test_the_real_device_signs_with_the_dstu_service_and_keeps_raw_answers(self):
        from beeone_app.tax_reporting.integrations.sign_service import DstuServerSignature

        device = DpsDevice({"fiscal_number": FISCAL_NUMBER}, HttpTransport())
        self.assertIsInstance(device.signature, DstuServerSignature)
        self.assertIsInstance(device.transport, HttpTransport)
        # the binary signed TICKET is kept as bytes
        self.assertIn("content", HttpResponse.__dataclass_fields__)
        self.assertNotIn("password", repr(device))

    def test_load_kep_key_reads_the_reporting_setting_through_the_signing_service(self):
        with patch("beeone_app.tax_reporting.integrations.sign_service.kep_key", return_value=KEY) as kep_key:
            self.assertIs(self.real_load_kep_key("KEP-1"), KEY)
        kep_key.assert_called_once_with("KEP-1")
        with self.assertRaises(FiscalError):
            self.real_load_kep_key(None)

    def test_the_fiscal_server_is_the_allowed_host(self):
        self.assertEqual(ALLOWED_HOSTS["dps_prro"], ("fs.tax.gov.ua",))
        self.assertEqual(dps.DEFAULT_URL, "https://fs.tax.gov.ua:8643/fs")

    def test_the_ticket_example_of_the_api_is_read(self):
        xml = (
            '<?xml version="1.0" encoding="windows-1251"?><TICKET><UID>F32EE0EF-F8EE-46BD-9943-881AF3F982F5</UID>'
            "<ORDERDATE>18112015</ORDERDATE><ORDERTIME>201543</ORDERTIME><ORDERNUM>12345678</ORDERNUM>"
            "<ORDERTAXNUM>101234567890123</ORDERTAXNUM><OFFLINESESSIONID>2378946</OFFLINESESSIONID>"
            "<OFFLINESEED>293573240985</OFFLINESEED><ERRORCODE>1</ERRORCODE>"
            "<ERRORTEXT>РРО з фіскальним номером 123 не зареєстрований</ERRORTEXT><VER>1</VER></TICKET>"
        ).encode("cp1251")
        parsed = dps_xml.parse_ticket(xml)
        self.assertEqual(parsed["fiscal_number"], "101234567890123")
        self.assertEqual(parsed["local_number"], 12345678)
        self.assertEqual(parsed["error_code"], 1)
        self.assertEqual(parsed["error_text"], "РРО з фіскальним номером 123 не зареєстрований")
        self.assertEqual(parsed["datetime"].isoformat(), "2015-11-18T20:15:43")
