# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2896: «Звіти» режиму ФОП — декларація ЄП у 3 кроки, ключ КЕП, подання, квитанції, лист «Декларацію прийнято».

Sources: docs/фоп/режим-фоп.md §6.6; ПКУ п. 293.3, п. 295.3, п. 296.3. The signing service and the cabinet are replaced by
fakes; `e_filing.sign_and_send` is mocked (the admission by ДПС on a real КЕП is checked by the owner by hand).
"""

import base64
from datetime import date
from unittest.mock import patch

import frappe
from frappe.utils import now_datetime
from frappe.utils.password import get_decrypted_password

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tax_reporting import e_filing, fop_declaration, fop_reminders, xml_export
from beeone_app.tax_reporting.data import report_kinds
from beeone_app.tax_reporting.data.reporting_matrix import ensure_tax_rows
from beeone_app.tax_reporting.integrations import dps_cabinet, sign_service
from beeone_app.tax_reporting.xml_forms import ep_fop
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_economic_activity, make_organization, make_user
from beeone_app.tests.factories.tax_reporting import make_reporting_setting, make_tax_book_entry, make_tax_parameter
from beeone_app.tests.reports.dataset import make_report_policy

VALUES = {"min_wage": 8647, "living_wage": 3328, "ssc_rate": 22, "military_levy_ep12_share": 10,
          "military_levy_ep3_rate": 1, "ep1_rate": 10, "ep2_rate": 20, "ep3_rate_no_vat": 5, "ep3_rate_vat": 3,
          "ep1_income_limit": 1444000, "ep2_income_limit": 7211000, "ep3_income_limit": 10091000}
XML = "<?xml version=\"1.0\"?><DECLAR><DECLARBODY><HNUM>1</HNUM></DECLARBODY></DECLAR>"
PASSWORD = "Sup3r-Secret-pw"
RECEIPT = "Декларацію прийнято. Реєстраційний номер 9123456789, дата 09.02.2027 10:15:00"


def kved():
    section = next((s for s in "UTSRQPONMLKJIHGFEDCBA" if not frappe.db.exists("Economic Activity", s)), None)
    section = make_economic_activity(code=section, title="Секція", is_group=1) if section else \
        frappe.get_doc("Economic Activity", "U")
    for n in range(10, 100):
        group, code = f"{n}.9", f"{n}.99"
        if not frappe.db.exists("Economic Activity", group) and not frappe.db.exists("Economic Activity", code):
            break
    make_economic_activity(code=group, title="Група", is_group=1, parent_kved=section.name)
    return make_economic_activity(code=code, title="Неспеціалізована оптова торгівля", parent_kved=group)


class TestFopDeclaration(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        for name, value in VALUES.items():
            if not frappe.db.exists("Tax Parameter", {"parameter": name, "valid_from": "2026-01-01",
                                                      "organization": ["is", "not set"]}):
                make_tax_parameter(parameter=name, value=value, valid_from="2026-01-01")
        report_kinds.ensure_predefined()
        ensure_tax_rows()
        self.org = make_organization(
            legal_entity_kind="individual_entrepreneur", main_kved=kved().name,
            legal_address="Україна, 03062, місто Київ, вул. Тестова, 1, кв. 2").name
        self.code = frappe.db.get_value("Organization", self.org, "rnokpp")
        make_report_policy(organization=self.org, tax_system="simplified_3", vat_payer=0, single_tax_rate=5,
                           ssc_self_payer=1, ssc_base_kind="minimum", valid_from="2026-01-01")
        make_tax_book_entry(organization=self.org, entry_date="2026-11-10", amount=148000)
        make_tax_book_entry(organization=self.org, entry_date="2026-12-10", amount=100000)
        # the journal and the key are committed by the code (they must survive a refusal): here they must not be
        commit = patch.object(frappe.db, "commit")
        commit.start()
        self.addCleanup(commit.stop)

    def prepare(self):
        return fop_declaration.prepare(self.org, 2026, 4)

    def key_fakes(self, certificates=None, error=None):
        cert = {"subject": "Тестовий Підприємець", "edrpou": None, "drfo": self.code, "issuer": "АЦСК Тест",
                "valid_from": "2026-01-01T00:00:00Z", "valid_to": "2030-12-31T00:00:00Z", "usage": ["sign"],
                "has_key": True}

        def key_info(key):
            if error:
                raise error
            return certificates or [cert]

        return patch.object(sign_service, "key_info", key_info)

    def save_key(self, password=PASSWORD):
        content = base64.b64encode(b"KEY-FILE").decode()
        return fop_declaration.save_key(self.org, "Key-6.dat", content, password, "2657", "ГУ ДПС у м. Києві")

    # ------------------------------------------------------------------ AC1: prepare

    def test_third_group_fourth_quarter_is_prepared_once(self):
        name = self.prepare()
        doc = frappe.get_doc("Regulated Report", name)
        self.assertEqual(("ep_fop", "quarter", 4, 2026), (
            frappe.db.get_value("Report Kind", doc.report_kind, "code"), doc.periodicity, doc.period_number, doc.year))
        self.assertIn(doc.status, ("filled", "checked"))
        rows = ep_fop.groups_of(doc)[3]
        self.assertEqual((12400, 248000), (rows["8"], rows["6"]))
        months = ep_fop.ssc_months(doc, True)
        self.assertEqual([10, 11, 12], sorted(months))  # the appendix of the ESV: 3 months
        numbers = fop_declaration.numbers(name)
        self.assertEqual((248000, 12400, 2480, 3), (numbers["income"], numbers["single_tax"], numbers["military_levy"],
                                                    numbers["esv_months"]))
        self.assertAlmostEqual(round(8647 * 22 / 100, 2) * 3, numbers["esv"], places=2)
        self.assertTrue(all(line["how"] for line in numbers["lines"]))
        self.assertEqual(name, self.prepare())  # again: the same report, no duplicates
        self.assertEqual(1, frappe.db.count("Regulated Report", {"organization": self.org}))
        self.assertEqual(1, frappe.db.count("SSC Self Calculation", {"organization": self.org, "year": 2026, "quarter": 4}))

    def test_groups_one_and_two_ensure_all_quarters(self):
        org = make_organization(legal_entity_kind="individual_entrepreneur", main_kved=kved().name,
                                legal_address="Україна, 03062, місто Київ, вул. Тестова, 1, кв. 2").name
        make_report_policy(organization=org, tax_system="simplified_2", vat_payer=0, ssc_self_payer=1,
                           ssc_base_kind="minimum", valid_from="2026-01-01")
        name = fop_declaration.prepare(org, 2026, 4)
        self.assertEqual(("year", 1), tuple(frappe.db.get_value("Regulated Report", name, ["periodicity", "period_number"])))
        quarters = frappe.get_all("SSC Self Calculation", {"organization": org, "year": 2026}, pluck="quarter")
        self.assertEqual([1, 2, 3, 4], sorted(quarters))
        self.assertEqual(name, fop_declaration.prepare(org, 2026, 4))

    # ------------------------------------------------------------------ AC2: the key

    def test_no_key_asks_to_load_it(self):
        status = fop_declaration.key_status(self.org)
        self.assertEqual(0, status["has_key"])
        self.assertIn("Завантажте файл ключа", status["message"])
        with self.assertRaises(frappe.ValidationError) as caught:
            fop_declaration.send(self.prepare())
        self.assertIn("Завантажте файл ключа", str(caught.exception))

    def test_wrong_password_gives_a_message_without_the_password(self):
        error = sign_service.SignatureError(f"Невірний пароль {PASSWORD}")
        with self.key_fakes(error=error):
            result = self.save_key()
        self.assertFalse(result["ok"])
        self.assertIn("пароль", result["message"])
        self.assertNotIn(PASSWORD, result["message"])
        self.assertEqual(0, fop_declaration.key_status(self.org)["verified"])

    def test_the_key_and_the_password_are_stored_encrypted_and_verified(self):
        with self.key_fakes():
            result = self.save_key()
        self.assertTrue(result["ok"], result)
        setting = frappe.get_doc("Reporting Setting", {"organization": self.org})
        self.assertEqual(("dstu_server", "Key-6.dat"), (setting.provider, setting.key_file_name))
        self.assertNotEqual(PASSWORD, frappe.db.get_value("Reporting Setting", setting.name, "key_password"))
        self.assertEqual(PASSWORD, get_decrypted_password("Reporting Setting", setting.name, "key_password"))
        self.assertEqual(b"KEY-FILE", base64.b64decode(get_decrypted_password("Reporting Setting", setting.name, "key_data")))
        self.assertEqual(sign_service.kep_key(setting).data, b"KEY-FILE")
        status = fop_declaration.key_status(self.org)
        self.assertEqual((1, 1, "Тестовий Підприємець"), (status["has_key"], status["verified"], status["holder"]))

    def test_a_first_key_needs_the_tax_office_code(self):
        result = fop_declaration.save_key(self.org, "Key-6.dat", base64.b64encode(b"K").decode(), PASSWORD, "2657")
        self.assertEqual((False, 1), (result["ok"], result["needs_office_code"]))

    # ------------------------------------------------------------------ AC3: send, receipts, the letter

    def fake_sign_and_send(self, doctype, name):
        """What the real one leaves: a journal entry «sent» and the report «sent»."""
        journal = frappe.get_doc({
            "doctype": "Signed Document", "signed_at": now_datetime(), "organization": self.org,
            "source_doctype": doctype, "source_document": name, "report_kind": frappe.db.get_value(
                doctype, name, "report_kind"), "status": "sent", "file_name": "F0103309.xml", "xml_content": XML,
            "xml_hash": "0" * 64, "signature": "AA==", "sign_level": "cades_t", "provider": "dstu_server",
            "signer": "Тестовий Підприємець", "signer_code": self.code, "issuer": "АЦСК Тест", "dps_id": "777",
        })
        journal.flags.ignore_permissions = True
        journal.insert()
        e_filing._set_source_state(doctype, name, "sent", journal=journal.name)
        return {"journal": journal.name, "status": "sent"}

    def final_receipt(self):
        def post(url, payload, timeout=60):
            return {"status": "OK", "kvtList": [{"numKvt": 2, "finalKvt": 1, "status": 1, "kvtFname": "K2.KVT",
                                                 "kvtBase64": base64.b64encode(f"SIGNED:{RECEIPT}".encode()).decode()}]}

        def unwrap(content, key=None):
            return {"content": content.split(b":", 1)[1], "steps": [{"signed": True, "signer": {"subject": "ДПС"}}],
                    "error": None}

        return (patch.object(dps_cabinet, "_post", post), patch.object(sign_service, "unwrap", unwrap),
                patch.object(sign_service, "kep_key", lambda setting: sign_service.KepKey(b"KEY", "pw")))

    def test_sent_then_accepted_by_receipt_two_with_one_letter(self):
        name = self.prepare()
        with self.key_fakes():
            self.assertTrue(self.save_key()["ok"])
        with patch.object(e_filing, "sign_and_send", self.fake_sign_and_send) as mocked:
            sent = fop_declaration.send(name)
        self.assertEqual(("sent", "sent"), (sent["status"], sent["state"]))
        self.assertEqual(1, frappe.db.get_value("Regulated Report", name, "docstatus"))
        del mocked
        patches = self.final_receipt()
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        done = fop_declaration.refresh(name)
        self.assertEqual(("accepted", "accepted"), (done["status"], done["state"]))
        journal = frappe.get_all("Signed Document", {"source_document": name}, ["status", "dps_reg_number"])
        self.assertEqual([("accepted", "9123456789")], [(j.status, j.dps_reg_number) for j in journal])
        self.assertEqual("Прийнята (квитанція №2)", fop_declaration.LABELS["accepted"])

        user = make_user(roles=["Керівник"])
        self.addCleanup(lambda: frappe.db.delete("Notification Log", {"for_user": user.name}))
        real = fop_reminders.organizations
        with patch.object(fop_reminders, "recipients", lambda: {user.name: user.email}), \
                patch.object(fop_reminders, "organizations", lambda today: [o for o in real(today) if o == self.org]), \
                patch("frappe.sendmail") as mail:
            frappe.db.set_single_value("BeeOne Settings", "use_fop_mode", 1)
            clear_settings_cache()
            self.addCleanup(clear_settings_cache)
            self.assertEqual(1, fop_declaration.notify_accepted())
            self.assertEqual(0, fop_declaration.notify_accepted())  # the same day again
            self.assertEqual(0, fop_declaration.notify_accepted(frappe.utils.add_days(frappe.utils.nowdate(), 1)))
            self.assertEqual(1, mail.call_count)
            self.assertEqual("Декларацію прийнято", mail.call_args.kwargs["subject"])
            self.assertIn("4 кв. 2026", mail.call_args.kwargs["message"])

    def test_notify_accepted_is_scheduled(self):
        from beeone_app.tax_reporting import platform

        self.assertIn("beeone_app.tax_reporting.fop_declaration.notify_accepted",
                      [job["method"] for job in platform.SCHEDULED_JOBS])

    # ------------------------------------------------------------------ AC4: the XML

    def test_xml_is_f0103309_and_passes_the_xsd(self):
        make_reporting_setting(organization=self.org, tax_office_code="2657", tax_office_name="ГУ ДПС у м. Києві")
        name = self.prepare()
        files = xml_export.report_files(name)  # `build` validates every file by the XSD of ДПС
        self.assertEqual(2, len(files))  # the declaration and the appendix 1 of the ESV
        (main_name, main), (_appendix_name, appendix) = files
        self.assertIn("F0103309", main_name)
        _name, xsd, head, body = (main_name, *xml_export.parse(main))
        self.assertEqual(("F0103309.xsd", "5", "12400.00"), (xsd, head["PERIOD_TYPE"], body["R014G3"]))
        self.assertEqual("F0133109.xsd", xml_export.parse(appendix)[0])

    # ------------------------------------------------------------------ AC5: the states of the list

    def test_states_by_status_and_period_end(self):
        end = date(2026, 12, 31)
        before, after = date(2026, 12, 20), date(2027, 1, 5)
        table = [
            ("not_created", before, "early"), ("draft", before, "early"),
            ("not_created", after, "ready"), ("draft", after, "ready"), ("filled", after, "ready"),
            ("checked", after, "ready"), ("signed", after, "signed"), ("sent", after, "sent"),
            ("accepted", after, "accepted"), ("rejected", after, "rejected"),
        ]
        for status, today, expected in table:
            self.assertEqual(expected, fop_declaration.state_of(status, end, today), (status, today))
        self.assertEqual(
            ["Ще рано", "Готова до перевірки", "Підписана", "Надіслана", "Прийнята (квитанція №2)", "Відхилена"],
            [fop_declaration.LABELS[s] for s in ("early", "ready", "signed", "sent", "accepted", "rejected")])

    def test_the_list_follows_the_calendar_and_shows_the_reason_of_a_refusal(self):
        rows = fop_declaration.reports(self.org, 2026, today="2027-01-05")
        (fourth,) = [r for r in rows if r["period_label"] == "2026/4" and r["wizard"]]
        self.assertEqual(("not_created", "ready", "Готова до перевірки"), (fourth["status"], fourth["state"], fourth["state_label"]))
        self.assertEqual("2027-02-09", fourth["deadline"])
        (first,) = [r for r in rows if r["period_label"] == "2026/1" and r["wizard"]]
        self.assertEqual("2026-05-11", first["deadline"])  # 40 days after the quarter: 10 May is a Sunday
        early = fop_declaration.reports(self.org, 2026, today="2026-12-20")
        self.assertEqual("early", [r for r in early if r["period_label"] == "2026/4" and r["wizard"]][0]["state"])

        name = self.prepare()
        frappe.db.set_value("Regulated Report", name, "status", "rejected", update_modified=False)
        journal = frappe.get_doc({
            "doctype": "Signed Document", "signed_at": now_datetime(), "organization": self.org,
            "source_doctype": "Regulated Report", "source_document": name, "status": "rejected",
            "file_name": "F0103309.xml", "xml_content": XML, "xml_hash": "0" * 64, "signature": "AA==",
            "sign_level": "cades_t", "provider": "dstu_server", "signer": "Тестовий", "signer_code": self.code,
            "issuer": "АЦСК Тест", "comment": "HNUM: недопустиме значення"})
        journal.flags.ignore_permissions = True
        journal.insert()
        rows = fop_declaration.reports(self.org, 2026, today="2027-01-05")
        (fourth,) = [r for r in rows if r["period_label"] == "2026/4" and r["wizard"]]
        self.assertEqual(("rejected", "Відхилена (HNUM: недопустиме значення)"), (fourth["state"], fourth["state_label"]))
