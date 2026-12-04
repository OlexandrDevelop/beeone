# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE
"""ROZ-307: manufacturer's JSON + the approved prepare/accept contract."""

import copy
import json
from unittest.mock import patch

import frappe
from frappe.beeone.providers.fiscal import FiscalError
from frappe.utils.password import get_decrypted_password

from beeone_app.retail import enums, fiscalization
from beeone_app.retail.fiscal.mg_helpmicro import (
    PAPER,
    ClientTask,
    MGDevice,
    checksum,
    parse_result,
    read_record,
    receipt_json,
)
from beeone_app.retail.fiscal.registry import resolve_device
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.retail import (
    make_fiscal_device_setting,
    make_pos_receipt,
    make_pos_register,
    make_pos_shift,
)

TAX = [
    {"Id": 3, "Prc": 20, "Extra": 0},
    {"Id": 4, "Prc": 7, "Extra": 0},
    {"Id": 5, "Prc": 0, "Extra": 0},
]
PAY = [
    {"id": 1, "Name": "Готівка", "Param": 35},
    {"id": 4, "Name": "Картка", "Param": 17},
]


def payload():
    return {
        "id": "uid-307",
        "document_number": "ЧК-307",
        "cashier": "Касир",
        "goods": [
            {
                "code": "123",
                "barcode": "4820000000001",
                "name": "Товар",
                "quantity": 1250,
                "price": 1000,
                "discount": 50,
                "vat_group": "А",
            }
        ],
        "payments": {"cash": 1200, "card": 0},
        "total": 1200,
        "Tax": copy.deepcopy(TAX),
        "Pay": copy.deepcopy(PAY),
    }


class TestRoz307MG(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        from beeone_app.company.settings import clear_settings_cache

        frappe.db.set_single_value(
            "BeeOne Settings", {"use_retail": 1, "use_multi_currency": 1}
        )
        clear_settings_cache()

    def receipt(self, card=False):
        from beeone_app.tests.factories.company import make_user

        cashier = make_user(roles=["Касир"]).name
        register = make_pos_register(
            allow_negative_stock=1, cashiers=[{"user": cashier, "can_close_shift": 1}]
        )
        setting = make_fiscal_device_setting(
            organization=register.organization,
            provider="mg_helpmicro",
            device_operator=1,
            device_password="secret-307",
        )
        frappe.db.set_value(
            "POS Register", register.name, "fiscal_device", setting.name
        )
        shift = make_pos_shift(
            pos_register=register.name, cashier=register.cashiers[0].user
        )
        doc = make_pos_receipt(shift=shift.name, vat_taxation="not_taxable")
        frappe.db.set_value(
            "Item",
            doc.inventory[0].item,
            "item_code",
            str(int(doc.receipt_uid.replace("-", "")[:10], 16)),
        )
        if card:
            from beeone_app.tests.factories.money import make_acquiring_terminal

            doc.acquiring_contract = make_acquiring_terminal(
                organization=register.organization
            ).name
            doc.payments[0].update(
                {
                    "payment_kind": "card",
                    "rrn": "307123",
                    "auth_code": "AUTH307",
                    "card_mask": "************1234",
                }
            )
            doc.save()
        self.assertEqual(frappe.db.db_type, "postgres")
        return doc, setting

    def task(self, doc):
        return fiscalization.prepare(doc.name, TAX, PAY)["task"]

    def response(self, task, **body):
        return {
            "task_id": task["task_id"],
            "checksum": task["checksum"],
            "http_status": 200,
            "fiscal_number": task["fiscal_number"],
            "Tax": copy.deepcopy(task["Tax"]),
            "Pay": copy.deepcopy(task["Pay"]),
            "body": {
                **copy.deepcopy(task["body"]),
                "no": 307,
                "DI": 1234567,
                "datetime": 1795850000,
                **body,
            },
        }

    def test_enum_and_fields(self):
        doc, setting = self.receipt()
        self.assertIn("mg_helpmicro", enums.ids("fiscal_provider"))
        meta = frappe.get_meta("Fiscal Device Setting")
        for name in (
            "device_address",
            "device_operator",
            "device_password",
            "agent_id",
        ):
            self.assertIsNotNone(meta.get_field(name))
        self.assertEqual(meta.get_field("device_password").fieldtype, "Password")
        self.assertEqual(
            get_decrypted_password(setting.doctype, setting.name, "device_password"),
            "secret-307",
        )
        self.assertNotEqual(
            frappe.db.get_value(setting.doctype, setting.name, "device_password"),
            "secret-307",
        )
        self.assertIsInstance(resolve_device(setting.name), MGDevice)
        task = self.task(doc)
        self.assertNotIn("secret-307", json.dumps(task))

    def test_operator_range(self):
        for value in (0, 100):
            with self.assertRaisesRegex(
                frappe.ValidationError, "Номер оператора апарата має бути від 1 до 99"
            ):
                make_fiscal_device_setting(
                    provider="mg_helpmicro", device_operator=value
                )

    def test_sale_json(self):
        rows = receipt_json(payload())["F"]
        self.assertEqual(
            rows,
            [
                {"C": {"cm": "HiveFirm: ЧК-307"}},
                {"C": {"cm": "Касир: Касир"}},
                {
                    "S": {
                        "code": 4820000000001,
                        "name": "Товар",
                        "qty": 1.25,
                        "price": 10.0,
                        "tax": 3,
                    }
                },
                {"D": {"sum": -0.5}},
                {"P": {"sum": 12.0}},
            ],
        )

    def test_manufacturer_tape_parser(self):
        task = {
            "body": receipt_json(payload()),
            "total": 1200,
            "Tax": TAX,
            "Pay": PAY,
            "task_id": "task-307",
            "checksum": "sha-307",
            "fiscal_number": "12345",
        }
        response = self.response(task, Pending=1)
        response["body"]["F"][2]["S"]["sum"] = 12.5
        response["body"]["F"][3]["D"] = {"sum": -0.5, "tax": 3}
        response["body"]["F"][-1]["P"]["no"] = 1
        self.assertEqual(parse_result(task, response)["warning"], PAPER)

    def test_prepare_http_context_never_reads_credentials_or_calls_transport(self):
        from werkzeug.test import EnvironBuilder
        from werkzeug.wrappers import Request

        doc, _ = self.receipt()
        previous = getattr(frappe.local, "request", None)
        try:
            frappe.local.request = Request(EnvironBuilder(method="POST").get_environ())
            with (
                patch(
                    "beeone_app.retail.fiscal.registry.get_secret",
                    side_effect=AssertionError("No server credentials for MG"),
                ),
                patch(
                    "beeone_app.retail.fiscal.http.HttpTransport.request",
                    side_effect=AssertionError("No server HTTP for MG"),
                ),
            ):
                self.assertEqual(self.task(doc)["type"], "client_task")
        finally:
            frappe.local.request = previous
        self.assertEqual(doc.reload().docstatus, 0)

    def test_foreign_cashier_and_guest_cannot_accept(self):
        from beeone_app.tests.factories.company import make_user

        doc, _ = self.receipt()
        task = self.task(doc)
        foreign = make_user(roles=["Касир"]).name
        for user in (foreign, "Guest"):
            frappe.set_user(user)
            try:
                with self.assertRaises(frappe.PermissionError):
                    fiscalization.accept(doc.name, self.response(task))
            finally:
                frappe.set_user("Administrator")
        self.assertEqual(doc.reload().docstatus, 0)

    def test_forged_task_attachment_is_rejected(self):
        doc, _ = self.receipt()
        task = self.task(doc)
        filename = fiscalization._mg_file(doc, "task")
        frappe.db.delete(
            "File",
            {
                "attached_to_doctype": doc.doctype,
                "attached_to_name": doc.name,
                "file_name": filename,
            },
        )
        task["total"] = 1
        forged = frappe.get_doc(
            {
                "doctype": "File",
                "file_name": filename,
                "is_private": 1,
                "attached_to_doctype": doc.doctype,
                "attached_to_name": doc.name,
                "content": json.dumps({"value": task, "signature": "forged"}),
            }
        ).insert(ignore_permissions=True)
        # File gives a colliding on-disk filename a suffix. Simulate an attacker
        # replacing the logical task record, retaining the forged file content.
        frappe.db.set_value("File", forged.name, "file_name", filename)
        self.assertEqual(
            frappe.db.count(
                "File",
                {
                    "attached_to_doctype": doc.doctype,
                    "attached_to_name": doc.name,
                    "file_name": filename,
                },
            ),
            1,
        )
        with self.assertRaises(FiscalError):
            fiscalization.accept(doc.name, self.response(task))
        self.assertEqual(doc.reload().docstatus, 0)

    def test_card_payment_json(self):
        data = payload()
        data["payment_rows"] = [
            {
                "payment_kind": "card",
                "amount_minor": 1200,
                "rrn": "307",
                "auth_code": "AUTH",
                "card_mask": "**** 1234",
            }
        ]
        self.assertEqual(
            receipt_json(data)["F"][-1],
            {"P": {"sum": 12, "no": 4, "rrn": "307", "card": "**** 1234"}},
        )
        data["Pay"][1]["Name"] = "Безготівкова"
        self.assertEqual(receipt_json(data)["F"][-1]["P"]["no"], 4)
        data["Pay"] = []
        with self.assertRaisesRegex(FiscalError, "Картка"):
            receipt_json(data)

    def test_return_json(self):
        task = MGDevice({}, None).refund(payload())
        self.assertIsInstance(task, ClientTask)
        self.assertNotIsInstance(task, dict)
        self.assertEqual(task.body, {"R": receipt_json(payload())["F"]})

    def test_cash_io_json(self):
        device = MGDevice({}, None)
        self.assertEqual(
            device.service_in(12345).body, {"IO": [{"IO": {"sum": 123.45}}]}
        )
        self.assertEqual(
            device.service_out(12345).body, {"IO": [{"IO": {"sum": -123.45}}]}
        )
        self.assertEqual(device.copy_receipt().body, {"L": []})
        self.assertEqual(device.x_report().path, "/cgi/proc/printreport?1")
        self.assertEqual(device.close_shift().path, "/cgi/proc/printreport?0")
        self.assertEqual(device.open_shift().path, "/cgi/state")

    def test_rounding_and_code(self):
        data = payload()
        data["goods"][0].update(
            barcode="12345678901234", quantity=1234.56, price=1234.56
        )
        row = receipt_json(data)["F"][2]["S"]
        self.assertEqual((row["qty"], row["price"], row["code"]), (1.235, 12.35, 123))
        data["goods"][0]["code"] = "BAD"
        with self.assertRaisesRegex(FiscalError, "13"):
            receipt_json(data)

    def test_tax_mapping_missing(self):
        data = payload()
        data["Tax"] = []
        with self.assertRaisesRegex(
            FiscalError, "Ставку ПДВ 20 не запрограмовано в апараті"
        ):
            receipt_json(data)
        data["goods"][0]["vat_group"] = "Г"
        self.assertEqual(receipt_json(data)["F"][2]["S"]["tax"], 0)
        data["goods"][0]["vat_group"] = "В"
        with self.assertRaises(FiscalError):
            receipt_json(data)

    def test_prepare_does_not_submit_and_is_durable(self):
        doc, _ = self.receipt(card=True)
        task = self.task(doc)
        self.assertEqual(doc.reload().docstatus, 0)
        self.assertEqual(doc.receipt_status, "awaiting_payment")
        self.assertFalse(doc.fiscal_code)
        self.assertEqual(self.task(doc), task)
        self.assertEqual(fiscalization.fiscalize(doc.name)["task"], task)
        stored = read_record(doc, fiscalization._mg_file(doc, "task"))
        self.assertEqual(stored, task)
        self.assertEqual(task["payment_rows"][0]["auth_code"], "AUTH307")
        self.assertEqual(task["body"]["F"][-1]["P"]["rrn"], "307123")
        self.assertFalse(
            frappe.db.exists(
                "Stock", {"registrar_type": doc.doctype, "registrar": doc.name}
            )
        )

    def test_result_pending(self):
        doc, _ = self.receipt()
        task = self.task(doc)
        result = fiscalization.accept(doc.name, self.response(task, pending=1))
        self.assertEqual(result["receipt_status"], "fiscalized")
        self.assertEqual(result["fiscal_code"], "1234567")
        self.assertEqual(result["provider_message"], PAPER)
        self.assertEqual(doc.reload().docstatus, 1)
        saved = read_record(doc, fiscalization._mg_file(doc, "result"))
        self.assertEqual(saved["response"]["Tax"], TAX)
        self.assertEqual(saved["response"]["Pay"], PAY)
        self.assertEqual(saved["response"]["body"]["no"], 307)

    def test_error_translation(self):
        doc, _ = self.receipt()
        task = self.task(doc)
        response = self.response(task, err={"e": "x25"})
        result = fiscalization.accept(doc.name, response)
        self.assertEqual(result["receipt_status"], "fiscal_error")
        self.assertIn("Немає паперу", result["provider_message"])
        self.assertEqual(doc.reload().docstatus, 0)
        logs = frappe.get_all(
            "POS Event Log",
            filters={"document": doc.name, "event": "fiscal.error"},
            fields=["data"],
        )
        self.assertEqual(len(logs), 1)
        self.assertIn("x25", str(logs[0].data))
        for error, expected in (("Крышка открыта", "кришку"), ("xD3", "24 години")):
            with self.assertRaisesRegex(FiscalError, expected):
                parse_result(task, self.response(task, err=error))

    def test_accept_rejects_invalid_response(self):
        doc, _ = self.receipt()
        task = self.task(doc)
        good = self.response(task)
        bad = []
        for key, value in (
            ("checksum", "bad"),
            ("task_id", "other"),
            ("http_status", 500),
            ("fiscal_number", "other"),
            ("Tax", []),
            ("Pay", []),
        ):
            bad.append({**copy.deepcopy(good), key: value})
        for key, value in (
            ("DI", None),
            ("no", 0),
            ("datetime", "bad"),
            ("pending", 2),
            ("F", []),
        ):
            altered = copy.deepcopy(good)
            altered["body"][key] = value
            bad.append(altered)
        for key, value in (("cm", "other receipt"),):
            altered = copy.deepcopy(good)
            altered["body"]["F"][0]["C"][key] = value
            bad.append(altered)
        altered = copy.deepcopy(good)
        altered["body"]["F"][-1]["P"]["sum"] = 99
        bad.append(altered)
        altered = copy.deepcopy(good)
        altered["body"]["F"][2]["S"]["sum"] = 99
        bad.append(altered)
        for response in bad:
            with self.subTest(response=response):
                self.assertEqual(
                    fiscalization.accept(doc.name, response)["receipt_status"],
                    "fiscal_error",
                )
                self.assertEqual(doc.reload().docstatus, 0)
                self.assertFalse(doc.fiscal_code)
        self.assertFalse(read_record(doc, fiscalization._mg_file(doc, "result")))

    def test_accept_is_idempotent_and_conflicting_replay_rejected(self):
        doc, _ = self.receipt(card=True)
        task = self.task(doc)
        response = self.response(task)
        first = fiscalization.accept(doc.name, response)
        movements = frappe.get_all(
            "Stock",
            filters={"registrar_type": doc.doctype, "registrar": doc.name},
            fields=["*"],
        )
        self.assertTrue(movements)
        with patch.object(
            frappe.cache(),
            "get_value",
            side_effect=AssertionError("accept must not need cache"),
        ):
            # Read persisted result directly; document permission internals may use cache.
            self.assertEqual(
                read_record(doc, fiscalization._mg_file(doc, "result"))[
                    "response_checksum"
                ],
                checksum(response),
            )
        self.assertEqual(fiscalization.accept(doc.name, json.dumps(response)), first)
        self.assertEqual(
            frappe.get_all(
                "Stock",
                filters={"registrar_type": doc.doctype, "registrar": doc.name},
                fields=["*"],
            ),
            movements,
        )
        response["body"]["DI"] = 999
        with self.assertRaises(frappe.ValidationError):
            fiscalization.accept(doc.name, response)

    def test_modified_document_and_foreign_task_rejected(self):
        doc, _ = self.receipt()
        task = self.task(doc)
        doc.reload()
        doc.payments[0].rrn = "changed-307"
        doc.save()
        with self.assertRaisesRegex(frappe.ValidationError, "змінено"):
            fiscalization.accept(doc.name, self.response(task))
        other, _ = self.receipt()
        with self.assertRaises(frappe.ValidationError):
            fiscalization.accept(other.name, self.response(task))

    def test_ordinary_provider_still_fiscalizes(self):
        doc, _ = self.receipt()
        device = make_fiscal_device_setting(organization=doc.organization)
        frappe.db.set_value(
            "POS Register", doc.pos_register, "fiscal_device", device.name
        )
        resolve_device(device.name).open_shift()
        result = fiscalization.fiscalize(doc.name)
        self.assertEqual(result["receipt_status"], "fiscalized")
        self.assertEqual(doc.reload().docstatus, 1)
