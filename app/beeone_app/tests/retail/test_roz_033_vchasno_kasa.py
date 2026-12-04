# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Provider Vchasno.Kasa over its Cloud API (ROZ-033) and «Підключити Вчасно.Касу» in one step.

Single source of truth: docs/роздріб/фіскальні-пристрої.md (Вчасно.Каса). The answers below copy the examples
of https://wiki-kasa.vchasno.ua/uk/cloud/CloudAPI; no network: the transport is a stub.
"""

from unittest.mock import patch

import frappe
from frappe.beeone.providers.fiscal import FiscalError, FiscalOffline

from beeone_app.retail.fiscal import vchasno
from beeone_app.retail.fiscal.http import HttpResponse, TransportDown
from beeone_app.retail.fiscal.vchasno import VchasnoDevice
from beeone_app.retail.fiscal.vchasno_connect import connect_register
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.retail import make_pos_register

TOKEN = "vk-token-secret"


def envelope(task, info=None, res=0, res_action=0, errortxt="", **extra):
    return {"task": task, "type": 1, "ver": 6, "device": "99997955555555", "res": res, "res_action": res_action,
            "errortxt": errortxt, "warnings": [], "info": info or {}, "error_extra": None, **extra}


class Stub:
    """Answers in turn; every request is kept."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.sent = []

    def request(self, method, url, headers=None, json=None, data=None, timeout=15):
        self.sent.append({"method": method, "url": url, "headers": headers, "json": json, "timeout": timeout})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, HttpResponse):
            return answer
        return HttpResponse(status=200, json=answer)


def status_info(fisid="99997955555555", edrpou="55555555", is_fis=0, shift=0):
    return {"edrpou": edrpou, "fisid": fisid, "isFis": is_fis, "shift_status": shift, "shift_dt": "",
            "shift_id": "6b72e68d", "online_status": 0, "sign_status": -1, "safe": 0}


RECEIPT = {
    "id": "uid-1",
    "goods": [
        {"code": "00001", "name": "Продукт 1", "quantity": 2000, "price": 5500, "discount": 1000, "vat_group": "Б"},
        {"code": "00002", "name": "Продукт 2", "quantity": 1500, "price": 8999, "discount": 0, "vat_group": "А"},
    ],
    "payments": {"cash": 15000, "card": 8499},
    "total": 23499,
}


class TestVchasnoDevice(HiveFirmTestCase):
    def device(self, *answers):
        stub = Stub(*answers)
        return VchasnoDevice({"license_key": TOKEN}, stub), stub

    def test_sale_goes_in_hryvnias_with_the_tax_codes_card_type_and_the_receipt_id_as_tag(self):
        info = {"doccode": "TEST_7B_WSDzzmo9H7w", "dt": "20241114121430", "qr": "https://kasa.vchasno.ua/c/TEST_7B", "isoffline": False}
        device, stub = self.device(envelope(1, info))
        out = device.sell(RECEIPT)
        self.assertEqual(out, {"fiscal_code": "TEST_7B_WSDzzmo9H7w", "fiscal_datetime": "2024-11-14T12:14:30", "qr": "https://kasa.vchasno.ua/c/TEST_7B"})
        sent = stub.sent[0]
        self.assertEqual(sent["url"], "https://kasa.vchasno.ua/api/v3/fiscal/execute")
        self.assertEqual(sent["headers"]["Authorization"], TOKEN)
        self.assertEqual(sent["timeout"], 25)
        self.assertEqual(sent["json"]["tag"], "uid-1")
        body = sent["json"]["fiscal"]
        self.assertEqual(body["task"], 1)
        self.assertEqual(body["receipt"]["sum"], 234.99)
        self.assertEqual(
            body["receipt"]["rows"],
            [
                {"code": "00001", "name": "Продукт 1", "cnt": 2.0, "price": 55.0, "disc": 10.0, "taxgrp": 4},
                {"code": "00002", "name": "Продукт 2", "cnt": 1.5, "price": 89.99, "disc": 0.0, "taxgrp": 1},
            ],
        )
        self.assertEqual(body["receipt"]["pays"], [{"type": 0, "sum": 150.0}, {"type": 2, "sum": 84.99}])

    def test_return_names_the_original_receipt(self):
        device, stub = self.device(envelope(2, {"doccode": "TEST_R", "dt": "20241114121430"}))
        device.refund({**RECEIPT, "id": "uid-2", "related_id": "TEST_7B"})
        body = stub.sent[0]["json"]["fiscal"]
        self.assertEqual((body["task"], body["receipt"]["purchase_receipt_fisn"]), (2, "TEST_7B"))

    def test_business_error_of_http_200_is_a_clear_message_without_the_token(self):
        device, _ = self.device(envelope(1, res=1019, res_action=3, errortxt=f"key {TOKEN} not registered"))
        with self.assertRaises(FiscalError) as caught:
            device.sell(RECEIPT)
        self.assertIn("Сховище ключів", str(caught.exception))
        self.assertNotIn(TOKEN, str(caught.exception))

    def test_validation_error_shows_the_detail(self):
        answer = envelope(1, res=1001, res_action=3, errortxt="sum mismatch")
        answer["error_extra"] = {"sum": 10050, "rows_sum": 10000}
        device, _ = self.device(answer)
        with self.assertRaises(FiscalError) as caught:
            device.sell(RECEIPT)
        self.assertIn("sum mismatch", str(caught.exception))
        self.assertIn("rows_sum", str(caught.exception))

    def test_a_collision_is_retried_with_the_same_tag(self):
        device, stub = self.device(envelope(1, res=2005, res_action=2), envelope(1, {"doccode": "TEST_OK", "dt": "20241114121430"}))
        with patch.object(vchasno.time, "sleep"):
            self.assertEqual(device.sell(RECEIPT)["fiscal_code"], "TEST_OK")
        self.assertEqual([s["json"]["tag"] for s in stub.sent], ["uid-1", "uid-1"])

    def test_no_connection_is_offline_for_a_receipt_and_offline_allowed_too(self):
        device, _ = self.device(TransportDown("timeout"))
        with self.assertRaises(FiscalOffline):
            device.sell(RECEIPT)
        device, _ = self.device(envelope(1, res=2001, res_action=3, offline_allowed=True))
        with self.assertRaises(FiscalOffline):
            device.sell(RECEIPT)

    def test_wrong_token_tells_where_to_take_a_new_one(self):
        device, _ = self.device(HttpResponse(status=401, json={"detail": "bad"}))
        with self.assertRaises(FiscalError) as caught:
            device.status()
        self.assertIn("Налаштування каси", str(caught.exception))

    def test_x_and_z_reports_in_kopecks(self):
        info = {
            "doccode": "TEST_Z1",
            "receipt": {"count_p": 7, "count_m": 1},
            "pays": [{"type": 0, "sum_p": 350, "sum_m": 10.5}, {"type": 2, "sum_p": 99.99, "sum_m": 0}],
            "money": [{"type": 0, "sum_p": 500.5, "sum_m": 572.62}],
        }
        expected = {"sell_cash": 35000, "sell_card": 9999, "return_cash": 1050, "return_card": 0,
                    "service_in": 50050, "service_out": 57262, "receipts_count": 7, "returns_count": 1}
        device, stub = self.device(envelope(10, info), envelope(11, info))
        self.assertEqual(device.x_report(), expected)
        self.assertEqual(device.close_shift(), {**expected, "z_report_no": "TEST_Z1"})
        self.assertEqual([s["json"]["fiscal"]["task"] for s in stub.sent], [10, 11])

    def test_service_in_and_out_and_open_shift(self):
        device, stub = self.device(
            envelope(0, {"shift_id": "s1", "dt": "20240131100530"}),
            envelope(3, {"doccode": "TEST_IN"}),
            envelope(4, {"doccode": "TEST_OUT"}),
        )
        self.assertEqual(device.open_shift(), {"shift_id": "s1", "opened_at": "2024-01-31T10:05:30"})
        self.assertEqual(device.service_in(50050), {"fiscal_code": "TEST_IN"})
        self.assertEqual(device.service_out(-1000), {"fiscal_code": "TEST_OUT"})
        self.assertEqual(stub.sent[1]["json"]["fiscal"]["cash"], {"type": 0, "sum": 500.5})
        self.assertEqual(stub.sent[2]["json"]["fiscal"]["cash"], {"type": 0, "sum": 10.0})

    def test_status_and_ping(self):
        device, _ = self.device(envelope(18, status_info(shift=1)))
        out = device.ping()
        self.assertEqual((out["fiscal_number"], out["tax_id"], out["test"], out["shift_open"]), ("99997955555555", "55555555", True, True))

    def test_the_old_api_address_still_works(self):
        device = VchasnoDevice({"license_key": TOKEN, "api_url": "https://kasa.vchasno.ua/api/v3"}, Stub())
        self.assertEqual(device._url(), "https://kasa.vchasno.ua/api/v3/fiscal/execute")


class TestConnectVchasno(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.org = make_organization()
        self.fisid = "4" + make_tag(9, "0123456789")

    def connect(self, **kwargs):
        stub = Stub(envelope(18, status_info(fisid=self.fisid, edrpou=self.org.edrpou)))
        return connect_register(kwargs.pop("token", TOKEN), transport=stub, **kwargs), stub

    def test_only_the_token_creates_the_device_of_the_organization_found_by_its_code(self):
        out, stub = self.connect()
        self.assertEqual(stub.sent[0]["json"], {"fiscal": {"task": 18}})
        doc = frappe.get_doc("Fiscal Device Setting", out["name"])
        self.assertEqual((doc.provider, doc.fiscal_number, doc.organization, doc.test_mode, doc.connection_state),
                         ("vchasno_kasa", self.fisid, self.org.name, 1, "online"))
        self.assertIn("тестова", doc.title)
        self.assertEqual(doc.get_password("license_key"), TOKEN)
        self.assertIn("тестова", out["message"])

    def test_a_second_connect_replaces_the_token_of_the_same_register(self):
        first, _ = self.connect()
        second, _ = self.connect(token="new-token")
        self.assertEqual(first["name"], second["name"])
        self.assertEqual(frappe.get_doc("Fiscal Device Setting", second["name"]).get_password("license_key"), "new-token")

    def test_the_only_register_without_a_device_gets_it(self):
        from beeone_app.company.settings import clear_settings_cache

        frappe.db.set_single_value("BeeOne Settings", {"use_retail": 1, "use_multi_currency": 1})
        clear_settings_cache()
        register = make_pos_register(organization=self.org.name)
        frappe.db.set_value("POS Register", register.name, "fiscal_device", None)
        out, _ = self.connect()
        self.assertEqual(out["pos_register"], register.name)
        self.assertEqual(frappe.db.get_value("POS Register", register.name, "fiscal_device"), out["name"])

    def test_an_organization_with_another_code_is_refused(self):
        other = make_organization()
        with self.assertRaises(frappe.ValidationError) as caught:
            self.connect(organization=other.name)
        self.assertIn(self.org.edrpou, str(caught.exception))

    def test_empty_or_wrong_token(self):
        with self.assertRaises(frappe.ValidationError):
            connect_register("", transport=Stub())
        with self.assertRaises(frappe.ValidationError) as caught:
            connect_register(TOKEN, transport=Stub(HttpResponse(status=401, json={})))
        self.assertIn("Налаштування каси", str(caught.exception))
