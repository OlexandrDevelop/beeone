# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The client of the signing service (integrations/sign_service.py) against the running service `beeone-sign`.

The test keys of jkurwa (services/sign/test/fixtures, self-signed certificates valid 2017–2023, so the signing time is
given in the past): the key-info, the signature unwrapped by the provider `dstu_server`, the transport container for ДПС
opened by the key of the recipient. Skipped when the service is not running or the token is not configured.
"""

import base64
import os
import unittest

import frappe

from beeone_app.tax_reporting.integrations import sign_service
from beeone_app.tests.base import HiveFirmTestCase

TIME = 1540236305


def _fixtures():
    return os.path.join(frappe.get_app_path("beeone_app"), "..", "services", "sign", "test", "fixtures")


def _read(name):
    with open(os.path.join(_fixtures(), name), "rb") as handle:
        return handle.read()


class TestSignService(HiveFirmTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not frappe.conf.get("beeone_sign_token") or not os.path.isdir(_fixtures()):
            raise unittest.SkipTest("the signing service is not configured")
        if not sign_service.DstuServerSignature().status():
            raise unittest.SkipTest("the signing service is not running")

    def test_the_provider_is_registered(self):
        from frappe.beeone.providers import get_signature_provider

        self.assertIsInstance(get_signature_provider("dstu_server"), sign_service.DstuServerSignature)

    def test_key_info_and_a_signature_opened_by_the_provider(self):
        key = sign_service.KepKey(_read("PRIV1.cer"), "", [_read("SELF_SIGNED1.cer")])
        certificates = sign_service.key_info(key)
        self.assertEqual(len(certificates), 1)
        self.assertTrue(certificates[0]["has_key"])
        payload = {**sign_service._key_payload(key), "data": base64.b64encode(b"<DECLAR/>").decode(), "time": TIME}
        signed = base64.b64decode(sign_service.call("/sign", payload)["signed"])
        data, signer = sign_service.DstuServerSignature().verify(signed)
        self.assertEqual(data, b"<DECLAR/>")
        self.assertTrue(signer.get("issuer"))

    def test_a_wrong_password_is_a_signature_error_without_the_password(self):
        from frappe.beeone.providers.signature import SignatureError

        key = sign_service.KepKey(_read("STORE_A040.dat"), "very-secret-wrong")
        with self.assertRaises(SignatureError) as caught:
            sign_service.key_info(key)
        self.assertNotIn("very-secret-wrong", str(caught.exception))

    def test_the_transport_container_is_opened_by_the_recipient(self):
        sender = sign_service.KepKey(_read("PRIV1.cer"), "", [_read("SELF_SIGNED1.cer"), _read("SELF_SIGNED_ENC_40A0.cer")])
        sender.data = [_read("PRIV1.cer"), _read("Key40A0.cer")]
        payload = {
            "key": [base64.b64encode(k).decode() for k in sender.data], "password": "",
            "certs": [base64.b64encode(c).decode() for c in sender.certs], "data": base64.b64encode(b"<DECLAR/>").decode(),
            "filename": "report.xml", "edrpou": "12345678", "time": TIME,
            "recipient_cert": base64.b64encode(_read("SELF_SIGNED_ENC_6929.cer")).decode(),
        }
        container = base64.b64decode(sign_service.call("/envelope", payload)["container"])
        recipient = sign_service.KepKey(_read("Key6929.cer"), "", [_read("SELF_SIGNED_ENC_6929.cer"), _read("SELF_SIGNED_ENC_40A0.cer")])
        opened = sign_service.unwrap(container, recipient)
        self.assertEqual(opened["content"], b"<DECLAR/>")
        self.assertTrue(any(step.get("transport") for step in opened["steps"]))
