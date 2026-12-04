# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Electronic filing to ДПС (tax_reporting/e_filing.py, integrations/dps_cabinet.py, integrations/sign_service.py).

The signing service and the Electronic Cabinet are replaced by fakes: the XML of the invoice is signed and encrypted
with the key of the submission setting, sent once, the journal keeps the XML, the container and the id of ДПС; the
final receipt registers the invoice in ЄРПН with its number; a refusal of ДПС is kept in the journal and the invoice.
The answers of the cabinet are parsed as in https://cabinet.tax.gov.ua/help/api.html (ReturnReport, ReturnKvt).
"""

import base64
from unittest.mock import patch

import frappe

from beeone_app.tax_reporting import e_filing
from beeone_app.tax_reporting.integrations import dps_cabinet, sign_service
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.tax_reporting import make_reporting_setting
from beeone_app.tests.factories.vat import make_tax_invoice

XML = '<?xml version="1.0" encoding="windows-1251"?><DECLAR><DECLARBODY><HNUM>17</HNUM></DECLARBODY></DECLAR>'.encode(
    "cp1251"
)
CERT = {
    "subject": "ТОВ Тест", "edrpou": None, "drfo": None, "issuer": "АЦСК Тест", "valid_from": "2026-01-01T00:00:00Z",
    "valid_to": "2027-12-31T00:00:00Z", "usage": ["sign"], "has_key": True,
}
REGISTERED = (
    "Податкову накладну № 17 зареєстровано в Єдиному реєстрі податкових накладних. "
    "Реєстраційний номер 9123456789, дата 27.11.2026 10:15:00"
)


class _Fakes:
    """The signing service and the cabinet; `sent` keeps what was sent."""

    def __init__(self, code):
        self.code = code
        self.sent = []

    def key_info(self, key):
        return [{**CERT, "edrpou": self.code}]

    def envelope(self, key, data, file_name, edrpou, recipient):
        assert data == XML and edrpou == self.code and recipient == b"DPS-CERT"
        return b"CONTAINER:" + data

    def unwrap(self, content, key=None):
        return {"content": content.split(b":", 1)[1], "steps": [{"signed": True, "signer": {"subject": "ДПС"}}], "error": None}

    def post(self, url, payload, timeout=60):
        self.sent.append((url, payload))
        if url.endswith("/report"):
            return [{"id": 555, "status": "OK", "message": "", "kvt1Base64": base64.b64encode(
                "SIGNED:Документ прийнято на обробку".encode()).decode(), "kvt1Fname": "K1.KVT"}]
        return {"status": "OK", "kvtList": [{"numKvt": 2, "finalKvt": 1, "status": 1, "kvtFname": "K2.KVT",
                                             "kvtBase64": base64.b64encode(f"SIGNED:{REGISTERED}".encode()).decode()}]}


class TestEFiling(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_accounting_policy, make_organization

        organization = make_organization(vat_number="1" + frappe.generate_hash(length=11).translate(
            str.maketrans("abcdef", "234567"))[:11]).name
        make_accounting_policy(organization=organization, vat_payer=1, vat_return_periodicity="month")
        self.invoice = make_tax_invoice(summary=True, organization=organization)
        frappe.db.set_value("Tax Invoice", self.invoice.name, "docstatus", 1, update_modified=False)
        self.code = "3" + frappe.generate_hash(length=7).translate(str.maketrans("abcdef", "123456"))[:7]
        frappe.db.set_value("Organization", self.invoice.organization, "edrpou", self.code)
        self.setting = make_reporting_setting(organization=self.invoice.organization, provider="dstu_server",
                                              dps_certificate="RFBTLUNFUlQ=")
        self.fakes = _Fakes(self.code)
        self.patches = [
            patch.object(sign_service, "kep_key", lambda setting: sign_service.KepKey(b"KEY", "pw")),
            patch.object(sign_service, "key_info", self.fakes.key_info),
            patch.object(sign_service, "envelope", self.fakes.envelope),
            patch.object(sign_service, "unwrap", self.fakes.unwrap),
            patch.object(dps_cabinet, "_post", self.fakes.post),
            patch.object(e_filing, "source_xml", lambda doctype, name: ("2600" + self.code + "J1201016.xml", XML)),
        ]
        for item in self.patches:
            item.start()
        # e_filing commits the journal so that it survives a refusal or a timeout of the cabinet: here it must not, or the
        # organization, the invoice and the journal stay for the next test files; the rollback of tearDown undoes them
        commit = patch.object(frappe.db, "commit")
        self.commit = commit.start()
        self.addCleanup(commit.stop)

    def tearDown(self):
        for item in self.patches:
            item.stop()
        super().tearDown()

    def test_the_invoice_is_sent_once_and_registered_by_the_final_receipt(self):
        journal = e_filing.submit("Tax Invoice", self.invoice.name)
        entry = frappe.get_doc("Signed Document", journal)
        self.assertEqual((entry.status, entry.dps_id, entry.provider), ("sent", "555", "dstu_server"))
        self.assertIn("<HNUM>17</HNUM>", entry.xml_content)
        self.assertEqual(base64.b64decode(entry.signature), b"CONTAINER:" + XML)
        self.assertEqual([(r.number, r.result) for r in entry.receipts], [(1, "accepted")])
        self.assertEqual(frappe.db.get_value("Tax Invoice", self.invoice.name, "erpn_status"), "sent")
        # the report went as the API wants it: a list of {contentBase64, fname}
        url, payload = self.fakes.sent[0]
        self.assertTrue(url.endswith("/cabinet/public/api/exchange/report"))
        self.assertEqual(base64.b64decode(payload[0]["contentBase64"]), b"CONTAINER:" + XML)

        status = e_filing.refresh(journal)
        self.assertEqual(status, "accepted", frappe.get_doc("Signed Document", journal).as_dict())
        self.assertEqual(self.fakes.sent[-1][1], {"encryptedId": "555"})
        invoice = frappe.db.get_value("Tax Invoice", self.invoice.name, ["erpn_status", "erpn_reg_number"], as_dict=True)
        self.assertEqual((invoice.erpn_status, invoice.erpn_reg_number), ("registered", "9123456789"))
        # a repeated refresh changes nothing
        self.assertEqual(e_filing.refresh(journal), "accepted")
        self.assertEqual(len(frappe.get_doc("Signed Document", journal).receipts), 2)

    def test_a_refusal_of_dps_is_kept_in_the_journal_and_the_invoice(self):
        refusal = lambda url, payload, timeout=60: [{"status": "ERROR_XSD", "message": "HNUM: недопустиме значення"}]
        with patch.object(dps_cabinet, "_post", refusal):
            with self.assertRaises(dps_cabinet.CabinetError) as caught:
                e_filing.submit("Tax Invoice", self.invoice.name)
        self.assertIn("XSD", str(caught.exception))
        journal = frappe.get_all("Signed Document", {"source_document": self.invoice.name}, ["status", "comment"])[0]
        self.assertEqual(journal.status, "rejected")
        self.assertIn("HNUM", journal.comment)
        self.assertEqual(frappe.db.get_value("Tax Invoice", self.invoice.name, "erpn_status"), "rejected")
        # the journal and the refusal are committed before the error goes up
        self.assertEqual(self.commit.call_count, 2)

    def test_a_setting_without_the_server_key_is_refused(self):
        frappe.db.set_value("Reporting Setting", self.setting.name, "provider", "iit_eusign")
        with self.assertRaises(frappe.ValidationError):
            e_filing.submit("Tax Invoice", self.invoice.name)

    def test_the_registration_is_read_from_the_text_of_the_receipt(self):
        self.assertEqual(e_filing.registration(REGISTERED), ("9123456789", "2026-11-27 10:15:00"))
        self.assertEqual(e_filing.registration("Документ прийнято"), (None, None))

    def test_the_signing_certificate_of_the_organization_is_taken(self):
        other = {**CERT, "edrpou": "11111111"}
        own = {**CERT, "edrpou": self.code, "subject": "Директор"}
        stamp_only = {**CERT, "edrpou": self.code, "usage": ["encrypt"]}
        self.assertEqual(e_filing.signing_certificate([other, stamp_only, own], self.code)["subject"], "Директор")
