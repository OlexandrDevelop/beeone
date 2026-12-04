"""T-2585 source contracts: docs/звітність/звіт-пдфо-вз-есв.md and payroll А7.

Official SKZ 1.34.9.0 schemas, stored income/tax conservation, dated disability,
one selected SSC kind, and additive schema sync on populated PostgreSQL.
"""

import datetime
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import frappe

from beeone_app.payroll.accrual_calc import recalc_deductions
from beeone_app.payroll.calc.ssc import calc_ssc
from beeone_app.payroll.insurance import disabled_on
from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.report.unified_tax_calculation import unified_tax_calculation as utc
from beeone_app.tax_reporting.xml_forms import tax_calc_pit as xml
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization, make_responsible_person, make_beeone_settings
from beeone_app.tests.factories.payroll import (
    make_employee, make_employee_history, make_individual, make_tax_id,
    make_earning_deduction_kind, add_accrual_row, make_planned_earnings, make_payroll_register_row,
)
from beeone_app.tests.factories.tax_reporting import make_reporting_setting

FILL = datetime.date(2026, 11, 20)


class TestT2585TaxContract(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache

        make_beeone_settings(accounting_start_date="2025-01-01", use_payroll=1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        self.org = make_organization(legal_address="Україна, 03062, Київ, UA80000000000875983").name
        make_reporting_setting(organization=self.org, tax_office_code="2657", tax_office_name="ГУ ДПС у м. Києві")
        self.person = make_individual(tax_id=make_tax_id(), documents=[])
        self.worker = make_employee(organization=self.org, individual=self.person.name)
        make_employee_history(employee=self.worker.name, period="2025-01-01", employment_type="main")
        make_responsible_person(organization=self.org, employee=self.worker.name, person_name="Петро ІВАНЕНКО",
                                valid_from="2020-01-01")
        self.wage = make_earning_deduction_kind()

    def disability(self, start="2026-08-01", end="2026-08-31", received="2026-07-31"):
        self.person.append("disability_periods", {"valid_from": start, "valid_to": end,
                                                 "received_on": received, "evidence": "Витяг № 2585"})
        self.person.save(ignore_permissions=True)

    def payroll(self, items=None, employee=None):
        employee = employee or self.worker.name
        doc = frappe.get_doc({"doctype": "Payroll Accrual", "organization": self.org,
                              "pay_period": "2026-08-01", "posting_date": "2026-08-31"})
        for kind, amount in items or [(self.wage.name, 10000)]:
            add_accrual_row(doc, employee, kind, amount)
        return doc

    def report(self, kind="ssc_report", rows=None):
        return frappe._dict(name=None, doctype="Regulated Report", organization=self.org,
                            report_kind=kind, periodicity="month", year=2026, period_number=8,
                            period_from="2026-08-01", period_to="2026-08-31", report_type="original",
                            flags=frappe._dict(), rows=[], appendix_rows=[frappe._dict(
                                appendix_code="ЄСВ" if kind == "ssc_report" else "4ДФ", data=json.dumps(r))
                                for r in (rows or [])])

    def service(self, **values):
        data = dict(date_from="2026-08-03", date_to="2026-08-21", basis_code="ЗПЗ013А1",
                    days=15, norm_days=21, order_number="2585", order_date="2025-01-02", season="")
        data.update(values)
        self.worker.append("special_service", data)
        self.worker.save(ignore_permissions=True)
        return self.worker.special_service[-1]

    def moves(self):
        return [dict(document="2585-H", posting_date="2026-08-02", effective_date="2026-08-03",
                     employee=self.worker.name, employment_type="main", individual=self.person.name,
                     operation="hire", position=None),
                dict(document="2585-D", posting_date="2026-08-21", effective_date="2026-08-21",
                     employee=self.worker.name, employment_type="main", individual=self.person.name,
                     operation="dismissal", position=None, dismissal_reason="ст. 38 КЗпП")]

    def test_official_schema_bytes(self):
        expected = {
            "J0510511.xsd": "8e624643d369d75d44d7b64c95a0771a0e2cd40be0c3d36e4744937bf7e18400",
            "J0510611.xsd": "a37449eda57ca8a69d5740f521e820b7e652e7268323c321f61fb0595fab48f3",
            "F0510511.xsd": "3ef12724f1cc90edf020531aa0dcb3ee4c64606f6e374b0b335a8778fb085553",
            "F0510611.xsd": "512d87e79324486f2240d5c61f57d8300e05428ae54bb5565376772646d4f6ef",
        }
        folder = Path(frappe.get_app_path("beeone_app", "tax_reporting", "xsd"))
        for name, digest in expected.items():
            self.assertEqual(hashlib.sha256((folder / name).read_bytes()).hexdigest(), digest)

    def test_v11_hire_dismissal_and_qualifying_service_validate(self):
        self.service()
        with patch.object(xml, "labour_moves", return_value=self.moves()):
            files = xml_export.report_files(self.report(), FILL)
        parsed = {xml_export.parse(data)[0]: (name, *xml_export.parse(data)[1:]) for name, data in files}
        self.assertEqual(set(parsed), {"J0500111.xsd", "J0510511.xsd", "J0510611.xsd"})
        main_name, main_head, main = parsed["J0500111.xsd"]
        self.assertEqual((main["R065G3"], main["R066G3"]), ("1", "1"))
        d5 = parsed["J0510511.xsd"][2]
        self.assertEqual(d5["T1RXXXXG101D"], {1: "03082026"})
        self.assertEqual(d5["T1RXXXXG102D"], {2: "21082026"})
        d6 = parsed["J0510611.xsd"][2]
        self.assertEqual(d6["T1RXXXXG7S"], {1: "ЗПЗ013А1"})
        self.assertEqual((d6["T1RXXXXG9"][1], d6["T1RXXXXG10"][1], d6["T1RXXXXG11"][1],
                          d6["T1RXXXXG131"][1]), ("3", "21", "15", "21"))
        self.assertEqual({r["FILENAME"] for r in main_head["LINKED_DOCS"]["DOC"]}, {n for n, _d in files[1:]})
        for _name, head, _body in list(parsed.values())[1:]:
            self.assertEqual(head["LINKED_DOCS"]["DOC"][0]["FILENAME"], main_name)

    def test_hire_alone_does_not_invent_special_service(self):
        with patch.object(xml, "labour_moves", return_value=self.moves()):
            files = xml_export.report_files(self.report(), FILL)
        self.assertEqual([xml_export.parse(d)[0] for _n, d in files], ["J0500111.xsd", "J0510511.xsd"])

    def test_fop_quarter_d5_d6_validate(self):
        frappe.db.set_value("Organization", self.org, {"legal_entity_kind": "individual_entrepreneur",
                                                     "rnokpp": self.person.tax_id})
        self.service(days=0, hours=120, minutes=15, norm_days=0, norm_hours=168, norm_minutes=0)
        doc = self.report()
        doc.update(periodicity="quarter", period_from="2026-07-01", period_to="2026-09-30", period_number=3)
        with patch.object(xml, "labour_moves", side_effect=lambda org, month: self.moves() if month.month == 8 else []):
            files = xml_export.report_files(doc, FILL)
        bodies = {xml_export.parse(d)[0]: xml_export.parse(d)[2] for _n, d in files}
        self.assertEqual(set(bodies), {"F0500111.xsd", "F0510511.xsd", "F0510611.xsd"})
        self.assertEqual(bodies["F0510611.xsd"]["HNM"], "2")
        self.assertEqual(bodies["F0510611.xsd"]["T1RXXXXG121"], {1: "120"})
        self.assertEqual(bodies["F0500111.xsd"]["R064G3"], "1")
        self.assertEqual(bodies["F0500111.xsd"]["R063G3"], "1")

    def test_income_codes_and_tax_conservation_from_posted_payroll(self):
        other = make_earning_deduction_kind(income_code="127")
        exempt = make_earning_deduction_kind(income_code="126", is_taxable=0, in_ssc_base=0)
        doc = self.payroll([(self.wage.name, 6000), (other.name, 4000), (exempt.name, 1000)])
        recalc_deductions(doc)
        doc.insert(ignore_permissions=True)
        doc.submit()
        rows = utc.salary_rows(self.org, "2026-08-01", "2026-08-31", "tax_calc_pit")
        by_code = {r["income_code"]: r for r in rows}
        self.assertEqual(set(by_code), {"101", "127", "126"})
        self.assertEqual((by_code["101"]["accrued"], by_code["127"]["accrued"], by_code["126"]["accrued"]),
                         (6000, 4000, 1000))
        self.assertEqual((by_code["101"]["pit_accrued"], by_code["127"]["pit_accrued"],
                          by_code["126"]["pit_accrued"]), (1080, 720, 0))
        self.assertEqual(sum(r["military_levy_accrued"] for r in rows), 500)
        with patch.object(utc, "paid_net", return_value={self.worker.name: 8700}):
            paid_rows = utc.salary_rows(self.org, "2026-08-01", "2026-08-31", "tax_calc_pit")
        self.assertEqual(sum(r["paid"] for r in paid_rows), 11000)
        self.assertEqual(sum(r["pit_withheld"] for r in paid_rows), 1800)
        self.assertEqual(sum(r["military_levy_withheld"] for r in paid_rows), 500)
        files = xml_export.report_files(self.report("tax_calc_pit", rows), FILL)
        body = next(xml_export.parse(d)[2] for _n, d in files if xml_export.parse(d)[0] == "J0510411.xsd")
        self.assertEqual(set(body["T1RXXXXG05"].values()), {"101", "127", "126"})
        self.assertEqual(body["R01G03A"], "11000.00")

    def test_civil_102_and_category_26_follow_history(self):
        make_employee_history(employee=self.worker.name, period="2026-08-01", employment_type="civil_contract")
        self.disability()
        doc = self.payroll()
        recalc_deductions(doc)
        doc.insert(ignore_permissions=True)
        doc.submit()
        pit = utc.salary_rows(self.org, "2026-08-01", "2026-08-31", "tax_calc_pit")
        ssc = utc.salary_rows(self.org, "2026-08-01", "2026-08-31", "ssc_report")
        self.assertEqual([r["income_code"] for r in pit], ["102"])
        self.assertEqual([(r["ssc_category"], r["ssc_accrued"]) for r in ssc], [("26", 2200)])
        files = xml_export.report_files(self.report("tax_calc_pit", pit), FILL)
        d4 = next(xml_export.parse(d)[2] for _n, d in files if xml_export.parse(d)[0] == "J0510411.xsd")
        self.assertEqual(d4["T1RXXXXG05"], {1: "102"})

    def test_maternity_income_128_has_no_pit_or_levy(self):
        doc = self.payroll([("maternity_pay", 10000)])
        recalc_deductions(doc)
        doc.insert(ignore_permissions=True)
        doc.submit()
        rows = utc.salary_rows(self.org, "2026-08-01", "2026-08-31", "tax_calc_pit")
        self.assertEqual([(r["income_code"], r["accrued"], r["pit_accrued"], r["military_levy_accrued"])
                          for r in rows], [("128", 10000, 0, 0)])
        files = xml_export.report_files(self.report("tax_calc_pit", rows), FILL)
        d4 = next(xml_export.parse(d)[2] for _n, d in files if xml_export.parse(d)[0] == "J0510411.xsd")
        self.assertEqual(d4["T1RXXXXG05"], {1: "128"})

    def test_disabled_automatic_tariff_no_minimum_and_xml_category(self):
        self.disability()
        doc = self.payroll([(self.wage.name, 5000)])
        recalc_deductions(doc)
        doc.insert(ignore_permissions=True)
        doc.submit()
        self.assertEqual([(r.earning_kind, Decimal(str(r.rate_percent)), Decimal(str(r.amount))) for r in doc.contributions],
                         [("ssc", Decimal("8.41"), Decimal("420.50"))])
        ssc = utc.salary_rows(self.org, "2026-08-01", "2026-08-31", "ssc_report")
        self.assertEqual([(r["ssc_category"], r["ssc_base"], r["ssc_accrued"]) for r in ssc], [("2", 5000, 420.5)])
        files = xml_export.report_files(self.report(rows=ssc), FILL)
        parsed = {xml_export.parse(d)[0]: xml_export.parse(d)[2] for _n, d in files}
        self.assertEqual(parsed["J0510111.xsd"]["T1RXXXXG8"], {1: "2"})
        self.assertEqual((parsed["J0500111.xsd"]["R01022G3"], parsed["J0500111.xsd"]["R01032G3"]),
                         ("5000.00", "420.50"))

    def test_disability_dates_receipt_and_transition_are_not_ignored(self):
        self.disability(start="2026-07-01", received="2026-08-10")
        self.assertFalse(disabled_on(self.worker.name, "2026-08-09"))
        self.assertTrue(disabled_on(self.worker.name, "2026-08-10"))
        self.assertTrue(disabled_on(self.worker.name, "2026-08-31"))
        self.assertFalse(disabled_on(self.worker.name, "2026-09-01"))
        with self.assertRaises(frappe.ValidationError):
            calc_ssc(self.payroll(), self.worker.name)
        doc = self.payroll()
        doc.pay_period = "2026-09-01"
        self.assertEqual(calc_ssc(doc, self.worker.name)["rate_percent"], Decimal(22))

    def test_preferential_plan_replaces_standard_and_is_cumulative(self):
        self.disability()
        kind = make_earning_deduction_kind(earning_class="employer_contribution", calc_method="ssc", is_taxable=0,
            in_ssc_base=0, rates=[dict(valid_from="2026-01-01", rate_percent=8.41, min_base=8647, max_base=129705)])
        doc = self.payroll()
        recalc_deductions(doc)
        self.assertEqual([(r.earning_kind, float(r.amount)) for r in doc.contributions], [("ssc", 841)])
        with self.assertRaises(frappe.ValidationError):
            make_planned_earnings(employee=self.worker.name, earning_kind="ssc", period="2026-08-01")
        make_planned_earnings(employee=self.worker.name, earning_kind=kind.name, period="2026-08-01")
        doc = self.payroll()
        recalc_deductions(doc)
        recalc_deductions(doc)
        self.assertEqual([(r.earning_kind, float(r.amount)) for r in doc.contributions], [(kind.name, 841)])
        make_payroll_register_row(organization=self.org, employee=self.worker.name, earning_kind=self.wage.name,
                                 pay_period="2026-08-01", date="2026-08-15", amount=5000)
        make_payroll_register_row(organization=self.org, employee=self.worker.name, earning_kind=kind.name,
                                 pay_period="2026-08-01", date="2026-08-15", record_kind="employer_contribution",
                                 base_amount=5000, amount=420.5)
        values = calc_ssc(self.payroll(), self.worker.name, kind.name)
        self.assertEqual(values["amount"], Decimal("841.00"))
        self.assertEqual(values["base_amount"], Decimal("10000"))

    def test_sick_maternity_and_part_time_categories(self):
        self.assertEqual(utc.income_code(frappe._dict(kind_code="sick_pay"), "main"), "101")
        self.assertEqual(utc.income_code(frappe._dict(kind_code="maternity_pay"), "main"), "128")
        for employment, disabled, kind, expected in (
            ("part_time", False, None, "1"), ("part_time", True, None, "2"),
            ("main", False, "sick_pay", "29"), ("main", True, "sick_pay", "36"),
            ("main", False, "maternity_pay", "42"), ("main", True, "maternity_pay", "43")):
            self.assertEqual(utc.ssc_category(employment, disabled, kind), expected)

    def test_disabled_salary_and_sick_pay_do_not_duplicate_income_in_xml(self):
        self.disability()
        self.service()
        doc = self.payroll([(self.wage.name, 7000), ("sick_pay", 3000)])
        recalc_deductions(doc)
        doc.insert(ignore_permissions=True)
        doc.submit()
        rows = utc.salary_rows(self.org, "2026-08-01", "2026-08-31", "ssc_report")
        self.assertEqual({r["ssc_category"]: r["ssc_accrued"] for r in rows}, {"2": 588.7, "36": 252.3})
        files = xml_export.report_files(self.report(rows=rows), FILL)
        bodies = {xml_export.parse(d)[0]: xml_export.parse(d)[2] for _n, d in files}
        self.assertEqual(bodies["J0510111.xsd"]["R01G16"], "10000.00")
        self.assertEqual(set(bodies["J0510111.xsd"]["T1RXXXXG23"].values()), {"1"})
        self.assertEqual(bodies["J0500111.xsd"]["R0101G3"], "10000.00")
        pit = utc.salary_rows(self.org, "2026-08-01", "2026-08-31", "tax_calc_pit")
        self.assertEqual([(r["income_code"], r["accrued"]) for r in pit], [("101", 10000)])

    def test_part_time_is_a_flag_and_maximum_base_still_applies(self):
        make_employee_history(employee=self.worker.name, period="2026-08-01", employment_type="part_time")
        self.disability()
        values = calc_ssc(self.payroll([(self.wage.name, 200000)]), self.worker.name)
        self.assertEqual((values["base_amount"], values["amount"]), (Decimal("172940"), Decimal("14544.25")))
        doc = self.payroll([(self.wage.name, 5000)])
        recalc_deductions(doc)
        doc.insert(ignore_permissions=True)
        doc.submit()
        rows = utc.salary_rows(self.org, "2026-08-01", "2026-08-31", "ssc_report")
        files = xml_export.report_files(self.report(rows=rows), FILL)
        d1 = next(xml_export.parse(d)[2] for _n, d in files if xml_export.parse(d)[0] == "J0510111.xsd")
        self.assertEqual((d1["T1RXXXXG8"][1], d1["T1RXXXXG21"][1], d1["T1RXXXXG22"][1]), ("2", "0", "1"))

    def test_disabled_hired_midmonth_uses_only_employment_days(self):
        employee = make_employee(organization=self.org, individual=self.person.name, employment_type="part_time")
        make_employee_history(employee=employee.name, period="2026-08-10", employment_type="part_time")
        self.disability(start="2026-08-10", received="2026-08-10")
        values = calc_ssc(self.payroll(employee=employee.name), employee.name)
        self.assertEqual((values["rate_percent"], values["amount"]), (Decimal("8.41"), Decimal("841.00")))

    def test_real_hr_orders_generate_d5_and_d6_without_payroll(self):
        from beeone_app.tests.factories.company import make_business_unit
        from beeone_app.tests.factories.payroll import make_position, make_work_schedule

        self.person = make_individual(tax_id=make_tax_id(), documents=[])
        self.worker = make_employee(organization=self.org, individual=self.person.name)
        hire = frappe.get_doc({"doctype": "Hire Transfer Dismissal", "organization": self.org,
            "operation_kind": "hire", "posting_date": "2026-08-03", "employees": [{
                "employee": self.worker.name, "effective_date": "2026-08-03", "employment_type": "main",
                "department": make_business_unit(unit_type="department").name,
                "position": make_position().name, "work_schedule": make_work_schedule().name}]})
        hire.insert(ignore_permissions=True)
        hire.submit()
        dismissal = frappe.get_doc({"doctype": "Hire Transfer Dismissal", "organization": self.org,
            "operation_kind": "dismissal", "posting_date": "2026-08-21", "employees": [{
                "employee": self.worker.name, "effective_date": "2026-08-21", "dismissal_reason": "ст. 38 КЗпП"}]})
        dismissal.insert(ignore_permissions=True)
        dismissal.submit()
        self.worker.reload()
        self.service()
        files = xml_export.report_files(self.report(), FILL)
        bodies = {xml_export.parse(d)[0]: xml_export.parse(d)[2] for _n, d in files}
        self.assertEqual(set(bodies), {"J0500111.xsd", "J0510511.xsd", "J0510611.xsd"})
        self.assertEqual(bodies["J0510511.xsd"]["T1RXXXXG101D"], {1: "03082026"})
        self.assertEqual(bodies["J0510511.xsd"]["T1RXXXXG102D"], {2: "21082026"})
        self.assertNotIn("T1RXXXXG17", bodies["J0510611.xsd"])

    def test_schema_sync_preserves_populated_data_conflicting_codes_and_references(self):
        self.assertEqual(frappe.db.db_type, "postgres")
        self.disability()
        self.service()
        frappe.db.set_value("Earning Deduction Kind", self.wage.name, "income_code", "127")
        doc = self.payroll()
        doc.insert(ignore_permissions=True)
        names = [r.name for r in doc.accruals]
        for _ in range(2):
            for slug in ("individual_disability_period", "employee_special_service", "individual", "employee",
                         "earning_deduction_kind"):
                frappe.reload_doc("payroll", "doctype", slug, force=True)
        self.assertEqual(frappe.db.get_value("Employee", self.worker.name, "individual"), self.person.name)
        self.assertEqual(frappe.db.get_value("Earning Deduction Kind", self.wage.name, "income_code"), "127")
        self.assertEqual(frappe.get_doc("Individual", self.person.name).disability_periods[0].evidence, "Витяг № 2585")
        self.assertEqual(frappe.get_doc("Employee", self.worker.name).special_service[0].basis_code, "ЗПЗ013А1")
        self.assertEqual(frappe.db.get_value("Payroll Accrual Item", names[0], "earning_kind"), self.wage.name)
        self.assertEqual(frappe.db.get_value("Payroll Accrual Item", names[0], "employee"), self.worker.name)

    def test_invalid_periods_and_codes_are_rejected(self):
        self.disability()
        self.person.append("disability_periods", dict(valid_from="2026-08-15", received_on="2026-08-15", evidence="x"))
        with self.assertRaises(frappe.ValidationError):
            self.person.save(ignore_permissions=True)
        with self.assertRaises(frappe.ValidationError):
            make_earning_deduction_kind(income_code="10x")
        with self.assertRaises(frappe.ValidationError):
            self.service(date_to="2026-09-02")
