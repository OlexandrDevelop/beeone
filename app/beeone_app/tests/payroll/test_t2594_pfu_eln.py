"""T-2594: the import of electronic sick leaves (ЕЛН) of the PFU portal and the data of «Заява-розрахунок» for the portal.

Source of truth: docs/зарплата/лікарняний.md, «Імпорт ЕЛН з порталу ПФУ» and «Дані заяви-розрахунку для порталу ПФУ».
"""

import json

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.payroll import pfu_eln
from beeone_app.tests.base import BeeOneTestCase

EARNINGS = [
    {"month": "2026-01-01", "earnings": 15500, "days": 31, "is_manual": 1},
    {"month": "2026-02-01", "earnings": 14000, "days": 28, "is_manual": 1},
]


def export_xml(*records):
    """export.xml of the portal: one element per ЕЛН with the WIC_* / NP_* children."""
    rows = "".join("<ROW>" + "".join(f"<{k}>{v}</{k}>" for k, v in r.items()) + "</ROW>" for r in records)
    return f'<?xml version="1.0" encoding="UTF-8"?><ROWDATA>{rows}</ROWDATA>'.encode()


class TestPfuEln(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import get_setting
        from beeone_app.tests.factories.company import make_currency, make_organization
        from beeone_app.tests.factories.finance import make_business_line
        from beeone_app.tests.factories.payroll import make_employee, make_employee_history

        self.addCleanup(clear_settings_cache)
        self.organization = make_organization().name
        values = {"accounting_start_date": "2026-01-01", "default_organization": self.organization, "use_payroll": 1}
        if not get_setting("accounting_currency"):
            values["accounting_currency"] = make_currency("UAH").name
        if not get_setting("default_business_line"):
            values["default_business_line"] = make_business_line().name
        for fieldname, value in values.items():
            frappe.db.set_single_value("BeeOne Settings", fieldname, value)
        clear_settings_cache()
        self.employee = make_employee(organization=self.organization, hire_date="2026-01-01").name
        make_employee_history(employee=self.employee, period="2026-01-01", is_working=1, employment_type="main")
        individual = frappe.db.get_value("Employee", self.employee, "individual")
        self.tax_id = frappe.db.get_value("Individual", individual, "tax_id")

    def _record(self, number="1234567-12345678-1", **values):
        record = {"WIC_NUM": number, "WIC_CASE_NUM": "777", "WIC_DT_BEGIN": "2026-03-02", "WIC_DT_END": "2026-03-11",
                  "WIC_STATUS": "P", "WIC_CD": "1", "WIC_CD_Name": "Захворювання", "NP_SURNAME": "Іваненко",
                  "NP_NAME": "Петро", "NP_PATRONYMIC": "Олексійович", "NP_NUMIDENT": self.tax_id,
                  "HOSPITAL_NAME": "КНП «Міська лікарня № 1»"}
        record.update(values)
        return record

    def test_export_xml_creates_a_filled_draft_sick_leave(self):
        result = pfu_eln.import_records(self.organization, pfu_eln.parse(export_xml(self._record())))
        self.assertEqual(result["skipped"], [])
        self.assertEqual([r["certificate"] for r in result["created"]], ["1234567-12345678-1"])
        doc = frappe.get_doc("Sick Leave", result["created"][0]["name"])
        self.assertEqual(
            (doc.docstatus, doc.organization, doc.employee, doc.sick_kind, doc.certificate_number, str(doc.date_from),
             str(doc.date_to), doc.days, doc.medical_facility),
            (0, self.organization, self.employee, "illness", "1234567-12345678-1", "2026-03-02", "2026-03-11", 10,
             "КНП «Міська лікарня № 1»"))
        self.assertIn("777", doc.comment)
        self.assertEqual((doc.employer_days, doc.fund_days), (5, 5))

    def test_import_is_idempotent_and_reports_the_skipped(self):
        records = [
            self._record(),
            self._record("2222222-22222222-2", WIC_CD_Name="Догляд за хворою дитиною"),
            self._record("3333333-33333333-3", NP_NUMIDENT="0000000000"),
            self._record("4444444-44444444-4", WIC_DT_END=""),
        ]
        first = pfu_eln.import_records(self.organization, records)
        self.assertEqual(len(first["created"]), 1)
        self.assertEqual([r["certificate"] for r in first["skipped"]],
                         ["2222222-22222222-2", "3333333-33333333-3", "4444444-44444444-4"])
        self.assertTrue(all(r["reason"] for r in first["skipped"]))
        again = pfu_eln.import_records(self.organization, records[:1])
        self.assertEqual(again["created"], [])
        self.assertEqual(again["skipped"][0]["reason"], "ЕЛН уже є в BeeOne")
        self.assertEqual(frappe.db.count("Sick Leave", {"certificate_number": "1234567-12345678-1"}), 1)

    def test_json_data_of_the_portal_and_the_kinds(self):
        content = json.dumps([self._record(WIC_DT_BEGIN="02.03.2026", WIC_DT_END="11.03.2026",
                                           WIC_CD_Name="Вагітність та пологи")], ensure_ascii=False)
        result = pfu_eln.import_records(self.organization, pfu_eln.parse(content))
        doc = frappe.get_doc("Sick Leave", result["created"][0]["name"])
        self.assertEqual((doc.sick_kind, str(doc.date_from), doc.employer_days), ("maternity", "2026-03-02", 0))
        self.assertEqual(pfu_eln.sick_kind("Травма, не пов'язана з виробництвом"), "injury")
        self.assertEqual(pfu_eln.sick_kind("Нещасний випадок на виробництві"), "work_injury")
        self.assertEqual(pfu_eln.sick_kind("Професійне захворювання"), "work_injury")
        self.assertIsNone(pfu_eln.sick_kind("Карантин"))

    def test_bad_files_are_refused(self):
        for content in (b"not a file", b'<!DOCTYPE x [<!ENTITY a "b">]><ROWDATA/>', b"<ROWDATA></ROWDATA>", b"[]"):
            with self.assertRaises(frappe.ValidationError):
                pfu_eln.parse(content)

    def test_import_from_an_uploaded_private_file(self):
        file = frappe.get_doc({"doctype": "File", "file_name": "export.xml", "is_private": 1,
                               "content": export_xml(self._record())}).insert(ignore_permissions=True)
        result = pfu_eln.import_eln(self.organization, file.file_url)
        self.assertEqual(len(result["created"]), 1)

    def _posted(self):
        result = pfu_eln.import_records(self.organization, [self._record()])
        doc = frappe.get_doc("Sick Leave", result["created"][0]["name"])
        doc.update({"insurance_years": 10, "insurance_manual": 1, "recent_insurance_months": 12,
                    "recent_service_confirmed": 1})
        doc.set("earnings", EARNINGS)
        doc.save(ignore_permissions=True)
        doc.submit()
        return doc

    def test_imported_sick_leave_posts_and_gives_the_claim_data(self):
        doc = self._posted()
        self.assertEqual(frappe.db.get_value("Sick Leave", doc.name, "pfu_status"), "to_file")
        file = pfu_eln.claim_data(json.dumps([doc.name]))
        self.assertTrue(file["filename"].endswith(".json"))
        data = json.loads(file["content"])
        self.assertEqual(data["format"], "beeone-pfu-claim/1")
        claim = data["claims"][0]
        self.assertEqual(
            {k: claim[k] for k in ("document", "certificate_number", "tax_id", "last_name", "sick_kind", "date_from",
                                   "date_to", "days", "period_from", "period_to", "total_earnings", "total_days",
                                   "average_daily", "fund_days", "fund_amount", "medical_facility")},
            {"document": doc.name, "certificate_number": "1234567-12345678-1", "tax_id": self.tax_id,
             "last_name": "Іваненко", "sick_kind": "illness", "date_from": "2026-03-02", "date_to": "2026-03-11",
             "days": 10, "period_from": "2026-01-01", "period_to": "2026-02-28", "total_earnings": 29500,
             "total_days": 59, "average_daily": 500, "fund_days": 5, "fund_amount": 2500,
             "medical_facility": "КНП «Міська лікарня № 1»"})
        self.assertIn("insurer_edrpou", claim)

    def test_claim_data_needs_a_posted_sick_leave_with_fund_days(self):
        draft = pfu_eln.import_records(self.organization, [self._record()])["created"][0]["name"]
        with self.assertRaises(frappe.ValidationError):
            pfu_eln.claim_data([draft])
        employer_only = pfu_eln.import_records(
            self.organization, [self._record("5555555-55555555-5", WIC_DT_BEGIN="2026-03-16", WIC_DT_END="2026-03-20")])
        doc = frappe.get_doc("Sick Leave", employer_only["created"][0]["name"])
        doc.update({"insurance_years": 10, "insurance_manual": 1, "recent_insurance_months": 12,
                    "recent_service_confirmed": 1})
        doc.set("earnings", EARNINGS)
        doc.save(ignore_permissions=True)
        doc.submit()
        with self.assertRaises(frappe.ValidationError):
            pfu_eln.claim_data([doc.name])

    def test_the_facility_column_is_in_the_database(self):
        self.assertTrue(frappe.db.has_column("Sick Leave", "medical_facility"))


class TestSickContinuation(TestPfuEln):
    """T-3032 AC1: a continuation pays no employer days and takes the average of the primary sheet
    (ЗУ № 1105-XIV ст. 22; Порядок № 1266)."""

    def test_continuation_by_the_primary_number_pays_the_fund_only(self):
        primary = self._posted()  # 02.03–11.03: 5 employer days × 500 = 2 500, 5 fund days × 500 = 2 500
        self.assertEqual((primary.employer_days, primary.employer_amount, primary.fund_amount), (5, 2500, 2500))
        result = pfu_eln.import_records(self.organization, [
            self._record("1234567-12345678-2", WIC_DT_BEGIN="2026-03-12", WIC_DT_END="2026-03-21",
                         WIC_PREV_NUM="1234567-12345678-1")])
        self.assertEqual(result["skipped"], [])
        doc = frappe.get_doc("Sick Leave", result["created"][0]["name"])
        self.assertEqual(doc.continuation_of, primary.name)
        # 10 fund days × 500 (the average of the primary sheet), nothing for the employer (949 stays 2 500)
        self.assertEqual((doc.employer_days, doc.employer_amount, doc.fund_days, doc.fund_amount, doc.average_daily),
                         (0, 0, 10, 5000, 500))
        self.assertEqual((str(doc.period_from), str(doc.period_to), doc.total_earnings, doc.total_days),
                         ("2026-01-01", "2026-02-28", 29500, 59))
        self.assertEqual({r.earning_kind for r in doc.distribution}, {"sick_pay_fund"})

    def test_continuation_in_the_same_file_and_the_missing_primary(self):
        result = pfu_eln.import_records(self.organization, [
            self._record("N-2", WIC_DT_BEGIN="2026-03-12", WIC_DT_END="2026-03-21", WIC_PREV_NUM="N-1"),
            self._record("N-1"),
            self._record("N-4", WIC_DT_BEGIN="2026-05-12", WIC_DT_END="2026-05-21", WIC_PREV_NUM="NOPE")])
        self.assertEqual([r["certificate"] for r in result["created"]], ["N-1", "N-2"])
        self.assertEqual([r["certificate"] for r in result["skipped"]], ["N-4"])
        second = frappe.get_doc("Sick Leave", result["created"][1]["name"])
        self.assertEqual((second.employer_days, second.fund_days), (0, 10))

    def test_short_primary_leaves_the_rest_of_the_five_days(self):
        # a primary of 3 days: the employer pays 3, the continuation the remaining 2 of the first five
        result = pfu_eln.import_records(self.organization, [
            self._record("S-1", WIC_DT_END="2026-03-04"),
            self._record("S-2", WIC_DT_BEGIN="2026-03-05", WIC_DT_END="2026-03-10", WIC_PREV_NUM="S-1")])
        first, second = (frappe.get_doc("Sick Leave", r["name"]) for r in result["created"])
        self.assertEqual((first.employer_days, first.fund_days), (3, 0))
        self.assertEqual((second.employer_days, second.fund_days), (2, 4))

    def test_dotted_dates_in_one_file_and_posting_needs_the_posted_primary(self):
        # primary 20.03.2026 listed after its continuation 01.04.2026, both dates in DD.MM.YYYY
        result = pfu_eln.import_records(self.organization, [
            self._record("D-2", WIC_DT_BEGIN="01.04.2026", WIC_DT_END="10.04.2026", WIC_PREV_NUM="D-1"),
            self._record("D-1", WIC_DT_BEGIN="20.03.2026", WIC_DT_END="31.03.2026")])
        self.assertEqual(result["skipped"], [])
        first, second = (frappe.get_doc("Sick Leave", r["name"]) for r in result["created"])
        self.assertEqual((first.certificate_number, second.certificate_number), ("D-1", "D-2"))
        self.assertEqual((second.employer_days, second.fund_days), (0, 10))
        for doc in (first, second):
            doc.update({"insurance_years": 10, "insurance_manual": 1, "recent_insurance_months": 12,
                        "recent_service_confirmed": 1})
            doc.set("earnings", EARNINGS)
        second.save(ignore_permissions=True)
        with self.assertRaises(frappe.ValidationError):
            second.submit()  # the primary is still a draft
        first.save(ignore_permissions=True)
        first.submit()
        second.reload()
        second.submit()
        self.assertEqual((second.docstatus, second.employer_days, second.fund_days, second.average_daily),
                         (1, 0, 10, first.average_daily))
