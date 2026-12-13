# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""PRRO DPS: offline session of the Order of the DPS (T-2852).

Single source of truth: docs/роздріб/фіскальні-пристрої.md (ПРРО ДПС, «Офлайн-сесія»). No network: the transport is a
stub, the signature is the platform emulator; the packages of `/pck` are opened and their documents validated with
check01.xsd.
"""

import os
from datetime import datetime, timedelta
from unittest.mock import patch

import frappe
from frappe.beeone.providers.fiscal import FiscalError, FiscalOffline
from frappe.beeone.providers.signature import SignatureEmulator
from frappe.utils import now_datetime
from lxml import etree

from beeone_app.retail import fiscalization
from beeone_app.retail.fiscal import dps, dps_offline, dps_xml
from beeone_app.retail.fiscal.dps import CACHE_PREFIX, DpsDevice
from beeone_app.retail.fiscal.dps_offline import OfflineStore
from beeone_app.retail.fiscal.http import HttpResponse, TransportDown
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.retail import make_fiscal_device_setting, make_pos_register, make_pos_receipt, make_pos_shift
from beeone_app.tests.retail.test_prro_dps_protocol import FISCAL_NUMBER, KEY, RECEIPT, Stub, state, ticket

XSD = etree.XMLSchema(etree.parse(os.path.join(os.path.dirname(dps_xml.__file__), "xsd", "check01.xsd")))
SESSION, SEED = 8256, 179625192271939
SECOND = {**RECEIPT, "id": "7A9619FF-8B86-D011-B42D-00CF4FC964FF", "created_at": "2026-11-26T10:20:00"}


def unpack(body):
    """A package of `/pck`: the signature of the sender, then `<4-byte size><signed document>`."""
    data, _signer = SignatureEmulator().verify(body)
    documents = []
    while data:
        size = int.from_bytes(data[:4], "big")
        documents.append(data[4:4 + size])
        data = data[4 + size:]
    return documents


def opened(signed):
    xml, _signer = SignatureEmulator().verify(signed)
    return etree.fromstring(xml), xml


def text(root, name):
    return root.findtext(f"CHECKHEAD/{name}")


class TestDpsOffline(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.cache().delete_keys(CACHE_PREFIX)
        patcher = patch.object(dps, "load_kep_key", return_value=KEY)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.setting = make_fiscal_device_setting().name

    def device(self, *answers, allow_offline=1, limit=None):
        stub = Stub(*answers)
        config = {
            "fiscal_number": FISCAL_NUMBER, "test_mode": 0, "kep_setting": "KEP-1", "setting": self.setting,
            "allow_offline": allow_offline, "offline_limit_hours": limit,
        }
        return DpsDevice(config, stub, signature=SignatureEmulator()), stub

    def opened_shift(self, *answers, **options):
        """A device with the shift open: the answer to 102 gives the session and the secret number."""
        device, stub = self.device(
            state(), ticket(local=10, fiscal="5001", offlinesessionid=SESSION, offlineseed=SEED), state(shift=1, next_local=11), *answers, **options
        )
        device.open_shift()
        return device, stub

    # --- the algorithms --------------------------------------------------------------------------------------------

    def test_control_number_is_the_one_of_the_example_of_the_api_description(self):
        prev = "cdd68bb111f8993f3603f0179341571b35b73a07d5acee9b28fbfb714698e1b3"
        moment = datetime(2020, 8, 20, 14, 23, 38)
        self.assertEqual(dps_offline.control_number(SEED, moment, 10, 4000002411, 10, None, prev), 4758)
        self.assertEqual(dps_offline.fiscal_number_of(82563, 25, 6127), "82563.25.6127")

    def test_a_zero_control_number_becomes_one(self):
        with patch.object(dps_offline.zlib, "crc32", return_value=0):
            self.assertEqual(dps_offline.control_number(1, datetime(2026, 1, 1), 1, 1, 1), 1)

    def test_packages_hold_at_most_100_documents_and_190_kb(self):
        self.assertEqual([len(p) for p in dps_offline.split_packages([b"x"] * 250)], [100, 100, 50])
        self.assertEqual([len(p) for p in dps_offline.split_packages([b"x" * 100_000] * 3)], [1, 1, 1])
        self.assertEqual(len(dps_offline.pack([b"ab", b"c"])), 4 + 2 + 4 + 1)

    # --- AC1: the offline document ---------------------------------------------------------------------------------

    def test_a_receipt_without_the_server_gets_the_offline_fiscal_number_and_is_an_offline_check(self):
        device, _stub = self.opened_shift(TransportDown("down"))
        result = device.sell(RECEIPT)
        self.assertEqual(result["fiscal_mode"], "offline")
        session, number, control = result["fiscal_code"].split(".")
        self.assertEqual((session, number), (str(SESSION), "1"))
        self.assertTrue(1 <= int(control) <= 9999)
        self.assertIn(result["fiscal_code"], result["qr"])
        (signed,) = OfflineStore(self.setting).signed_documents(SESSION)
        root, xml = opened(signed)
        XSD.assertValid(etree.fromstring(xml))
        self.assertEqual(text(root, "OFFLINE"), "true")
        self.assertEqual(text(root, "ORDERTAXNUM"), result["fiscal_code"])
        self.assertEqual(text(root, "UID"), RECEIPT["id"])
        self.assertIsNone(root.find("CHECKHEAD/PREVDOCHASH"))  # the first document of the session
        # the lost online attempt took the local number 11: 102 reuses it, the offline check goes after it
        self.assertEqual(text(root, "ORDERNUM"), "12")
        # the control number is the one of the documents values
        expected = dps_offline.control_number(
            SEED, datetime(2026, 11, 26, 10, 15, 30), 12, FISCAL_NUMBER, 3, "244.99", None
        )
        self.assertEqual(int(control), expected)

    def test_the_second_offline_document_chains_the_hash_of_the_first(self):
        device, _stub = self.opened_shift(TransportDown("down"), TransportDown("down"))
        first = device.sell(RECEIPT)
        second = device.sell(SECOND)
        self.assertEqual(second["fiscal_code"].split(".")[:2], [str(SESSION), "2"])
        first_signed, second_signed = OfflineStore(self.setting).signed_documents(SESSION)
        root, _xml = opened(second_signed)
        self.assertEqual(text(root, "PREVDOCHASH"), dps_offline.document_hash(first_signed))
        self.assertEqual(text(root, "ORDERNUM"), "13")
        self.assertNotEqual(first["fiscal_code"], second["fiscal_code"])

    def test_a_sale_again_keeps_the_offline_document_and_waits_for_the_connection(self):
        device, _stub = self.opened_shift(TransportDown("down"), TransportDown("down"))
        first = device.sell(RECEIPT)
        with self.assertRaises(FiscalOffline):  # the session cannot be sent: the receipt stays pending, nothing is made twice
            device.sell(RECEIPT)
        self.assertEqual(OfflineStore(self.setting).find(RECEIPT["id"])["fiscal_number"], first["fiscal_code"])
        self.assertEqual(len(OfflineStore(self.setting).signed_documents(SESSION)), 1)

    def test_without_a_reserved_session_or_allow_offline_the_receipt_raises_fiscal_offline_as_before(self):
        device, _stub = self.device(TransportDown("down"))  # the shift was not opened: no reserve
        with self.assertRaises(FiscalOffline):
            device.sell(RECEIPT)
        device, _stub = self.opened_shift(TransportDown("down"), allow_offline=0)
        with self.assertRaises(FiscalOffline):
            device.sell(RECEIPT)
        self.assertIsNone(OfflineStore(self.setting).load()["session"])

    def test_a_return_is_an_offline_check_of_subtype_1(self):
        device, _stub = self.opened_shift(TransportDown("down"))
        device.refund({**RECEIPT, "related_id": "5001"})
        (signed,) = OfflineStore(self.setting).signed_documents(SESSION)
        root, _xml = opened(signed)
        self.assertEqual(text(root, "DOCSUBTYPE"), "1")
        self.assertEqual(text(root, "ORDERRETNUM"), "5001")

    # --- AC3: the limit --------------------------------------------------------------------------------------------

    def test_a_sale_over_offline_limit_hours_is_refused(self):
        device, _stub = self.opened_shift(TransportDown("down"), TransportDown("down"), limit=2)
        device.sell(RECEIPT)
        with patch.object(dps, "now_datetime", return_value=now_datetime() + timedelta(hours=3)):
            with self.assertRaisesRegex(FiscalError, "понад 2 год"):
                device.sell(SECOND)
        self.assertEqual(len(OfflineStore(self.setting).signed_documents(SESSION)), 1)

    def test_the_limit_of_the_order_applies_when_the_setting_has_none(self):
        device, _stub = self.opened_shift(TransportDown("down"), TransportDown("down"))
        device.sell(RECEIPT)
        with patch.object(dps, "now_datetime", return_value=now_datetime() + timedelta(hours=37)):
            with self.assertRaisesRegex(FiscalError, "понад 36 год"):
                device.sell(SECOND)

    # --- AC2: the package ------------------------------------------------------------------------------------------

    def send(self, *answers, **options):
        """Two offline receipts, then the connection is back: the session goes with the answers given."""
        device, stub = self.opened_shift(TransportDown("down"), TransportDown("down"), *answers, **options)
        device.sell(RECEIPT)
        device.sell(SECOND)
        return device, stub

    def test_the_session_goes_to_pck_as_102_the_documents_and_103_and_the_next_session_is_kept(self):
        device, stub = self.send({}, HttpResponse(status=200, json={"OfflineSessionId": 9000, "OfflineSeed": 555}))
        stored = OfflineStore(self.setting).signed_documents(SESSION)
        self.assertTrue(device.send_offline(offline_ok=True))
        sent = stub.sent[-1]
        self.assertTrue(sent["url"].endswith("/pck"))
        self.assertEqual(sent["headers"]["Content-Type"], "application/octet-stream")
        documents = unpack(sent["raw"])
        self.assertEqual(len(documents), 4)
        roots = [opened(d)[0] for d in documents]
        for document in documents:
            XSD.assertValid(etree.fromstring(opened(document)[1]))
        self.assertEqual([text(r, "DOCTYPE") for r in roots], ["102", "0", "0", "103"])
        self.assertEqual([text(r, "ORDERNUM") for r in roots], ["11", "12", "13", "14"])
        self.assertEqual(documents[1:3], stored)  # the stored signed blocks as they were hashed
        self.assertIsNone(roots[0].find("CHECKHEAD/REVOKELASTONLINEDOC"))
        self.assertEqual(text(roots[2], "PREVDOCHASH"), dps_offline.document_hash(documents[1]))
        self.assertIsNone(roots[1].find("CHECKHEAD/PREVDOCHASH"))
        after = OfflineStore(self.setting).load()
        self.assertIsNone(after["session"])
        self.assertEqual(after["reserve"], {"id": "9000", "seed": "555"})
        # the receipts keep their offline numbers and ask nothing
        self.assertEqual(device.sell(RECEIPT)["fiscal_code"].split(".")[:2], [str(SESSION), "1"])
        self.assertEqual(len(stub.sent), 7)  # open shift (3), the lost attempt, the second sale (a command), the check of 11, /pck: no more

    def test_102_revokes_the_last_online_document_when_the_server_has_registered_it(self):
        device, stub = self.send({"NumFiscal": 777, "DocClass": "Check"}, HttpResponse(status=200, text="OK"))
        device.send_offline(offline_ok=True)
        roots = [opened(d)[0] for d in unpack(stub.sent[-1]["raw"])]
        self.assertEqual(text(roots[0], "REVOKELASTONLINEDOC"), "true")
        self.assertEqual(stub.commands()[-1]["NumLocal"], 11)

    def test_a_package_without_connection_stays_and_goes_on_from_the_unconfirmed_one(self):
        with patch.object(dps_offline, "MAX_DOCUMENTS", 2):
            device, stub = self.send({}, HttpResponse(status=200, text="OK"), TransportDown("down"))
            with self.assertRaises(FiscalOffline):
                device.send_offline(offline_ok=True)
            self.assertEqual(OfflineStore(self.setting).load()["session"]["sent"], 2)
            stub.answers += [HttpResponse(status=200, json={"OfflineSessionId": 9001, "OfflineSeed": 556})]
            self.assertTrue(device.send_offline(offline_ok=True))
        last = [text(opened(d)[0], "DOCTYPE") for d in unpack(stub.sent[-1]["raw"])]
        self.assertEqual(last, ["0", "103"])
        self.assertEqual(OfflineStore(self.setting).load()["reserve"]["id"], "9001")

    def test_the_next_online_receipt_sends_the_session_first(self):
        third = {**RECEIPT, "id": "8B9619FF-8B86-D011-B42D-00CF4FC964FF"}
        device, stub = self.send(
            {}, HttpResponse(status=200, json={"OfflineSessionId": 9000, "OfflineSeed": 555}),
            state(next_local=15), ticket(local=15, fiscal="5100"),
        )
        result = device.sell(third)
        self.assertEqual(result["fiscal_code"], "5100")
        self.assertNotIn("fiscal_mode", result)
        urls = [s["url"].rsplit("/", 1)[1] for s in stub.sent[4:]]
        self.assertEqual(urls, ["cmd", "cmd", "pck", "cmd", "doc"])

    def test_closing_the_shift_without_the_server_does_not_skip_the_session(self):
        device, _stub = self.send(TransportDown("down"))
        with self.assertRaises(FiscalError):
            device.close_shift()
        self.assertIsNotNone(OfflineStore(self.setting).load()["session"])

    # --- wiring: the receipt and its print -------------------------------------------------------------------------

    def test_the_offline_answer_makes_the_receipt_offline_pending_and_the_print_marks_it(self):
        from beeone_app.tests.factories.company import make_user

        frappe.set_user("Administrator")
        frappe.db.set_single_value("BeeOne Settings", {"use_retail": 1, "use_multi_currency": 1})
        from beeone_app.company.settings import clear_settings_cache

        clear_settings_cache()
        cashier = make_user(roles=["Касир"]).name
        register = make_pos_register(allow_negative_stock=1, cashiers=[{"user": cashier, "can_close_shift": 1}])
        setting = make_fiscal_device_setting(organization=register.organization)
        frappe.db.set_value("Fiscal Device Setting", setting.name, {"allow_offline": 1, "offline_limit_hours": 36})
        frappe.db.set_value("POS Register", register.name, "fiscal_device", setting.name)
        shift = make_pos_shift(pos_register=register.name, cashier=register.cashiers[0].user)
        doc = make_pos_receipt(shift=shift.name, vat_taxation="not_taxable")

        class Device:
            name = "dps_prro"

            def sell(self, receipt):
                return {"fiscal_code": "8256.1.4758", "fiscal_datetime": now_datetime().isoformat(), "qr": None, "fiscal_mode": "offline"}

        with patch.object(fiscalization, "resolve_device", return_value=Device()):
            result = fiscalization.fiscalize(doc.name)
        self.assertEqual((result["receipt_status"], result["fiscal_mode"], result["fiscal_code"]), ("offline_pending", "offline", "8256.1.4758"))
        html = frappe.get_print("POS Receipt", doc.name, "pos_receipt_fiscal")
        self.assertIn("8256.1.4758", html)
        self.assertIn("ОФЛАЙН", html)
