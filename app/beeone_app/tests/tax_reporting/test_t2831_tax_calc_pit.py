# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Tests for T-2831: Д1 columns 9 / 12–15 / 18 / 21, the removal of a row by a correction, F05 v10 of FOP, the report of
any month, the official XSD v11 and the monthly periodicity in the docs."""

import datetime
import hashlib
import json
import pathlib
from unittest import mock

import frappe

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.blanks.forms import tax_calc_pit as blank
from beeone_app.tax_reporting.data import report_kinds
from beeone_app.tax_reporting.report.unified_tax_calculation import appendix_4df
from beeone_app.tax_reporting.report.unified_tax_calculation import unified_tax_calculation as utc
from beeone_app.tax_reporting.xml_forms import tax_calc_pit as xml
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization, make_responsible_person
from beeone_app.tests.factories.payroll import make_employee, make_employee_history, make_individual, make_tax_id
from beeone_app.tests.factories.tax_reporting import make_reporting_setting

KATOTTG = "UA80000000000875983"
FILL = datetime.date(2026, 11, 20)
APP = pathlib.Path(__file__).resolve().parents[2]
# the official files of СКЗ 1.34.9.0 (tax.gov.ua/data/files/719211.zip), see xsd/README.md
OFFICIAL_V11 = {
    "J0500111.xsd": "df02ee1e3d1a696036e3008322073d1ae43119596edd5105d48fc54d6c56d846",
    "J0510111.xsd": "567d002432ea80527f62c488861a7bfc6901fbd177e01f080fb0b83bbd3f3aec",
    "J0510411.xsd": "fd4c7305bfd1fe1e5f5848f84be17a9bbb93d677c2f287b44133f30b28adcf27",
    "F0500111.xsd": "37677889d04b25b57b872ec94f379121acdd0909d9e1fb94837e881aee6193e3",
    "F0510111.xsd": "480a2342d9a759471404766e8d2cc9a706b7e7bb34cc5fe610d50c7e36180c66",
    "F0510411.xsd": "a610ba788cd461ff2f47336dbd919496cc0451bc07470080ddfb3ab83091c16d",
}


def _accrual(organization, employee, pay_period, amount, **analytics):
    from beeone_app.company.settings import clear_settings_cache
    from beeone_app.payroll.accrual_calc import recalc_deductions
    from beeone_app.tests.factories.company import make_beeone_settings
    from beeone_app.tests.factories.payroll import add_accrual_row, make_earning_deduction_kind

    make_beeone_settings(use_payroll=1, accounting_start_date="2025-01-01")
    clear_settings_cache()
    kind = make_earning_deduction_kind()
    doc = frappe.get_doc({"doctype": "Payroll Accrual", "organization": organization,
                          "posting_date": pay_period, "pay_period": pay_period})
    add_accrual_row(doc, employee, kind.name, amount, **analytics)
    recalc_deductions(doc)
    doc.insert(ignore_permissions=True)
    doc.submit()
    return doc


class TestT2831TaxCalcPit(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        report_kinds.ensure_predefined()

    def _setup_org(self, legal_entity_kind="legal_entity"):
        org = make_organization(
            legal_entity_kind=legal_entity_kind,
            legal_address=f"Україна, 03062, м. Київ, вул. Тестова, 1, {KATOTTG}",
        ).name
        make_reporting_setting(organization=org, tax_office_code="2657", tax_office_name="ГУ ДПС у м. Києві")
        boss = make_individual(last_name="Чорнобай", first_name="Владислав", middle_name="Іванович",
                               tax_id=make_tax_id(), documents=[])
        head = make_employee(organization=org, individual=boss.name, hire_date="2025-01-01")
        make_employee_history(employee=head.name, period="2025-01-01")
        make_responsible_person(organization=org, employee=head.name, person_name="Владислав ЧОРНОБАЙ",
                                valid_from="2020-01-01")
        worker_ind = make_individual(last_name="Павлюк", first_name="Яна", middle_name="Михайлівна",
                                     gender="female", tax_id=make_tax_id(gender="female"), documents=[])
        worker = make_employee(organization=org, individual=worker_ind.name, hire_date="2025-01-01")
        make_employee_history(employee=worker.name, period="2025-01-01")
        return org, worker.name, worker_ind

    def _report(self, org, kind, month, **values):
        first = datetime.date(2026, month, 1)
        last = (datetime.date(2026, month + 1, 1) if month < 12 else datetime.date(2027, 1, 1)) - datetime.timedelta(days=1)
        data = {"doctype": "Regulated Report", "organization": org, "report_kind": kind, "periodicity": "month",
                "year": 2026, "period_number": month, "period_from": first, "period_to": last,
                "report_type": "original", "posting_date": last}
        data.update(values)
        return frappe.get_doc(data).insert()

    @staticmethod
    def _body(files, xsd):
        for name, data in files:
            parsed = xml_export.parse(data)
            if parsed[0] == xsd:
                return parsed[2]
        raise AssertionError(f"{xsd} is not in the package")

    # ------------------------------------------------------------------ the report of any month

    def test_the_report_works_for_every_month(self):
        for month in range(1, 13):
            start, end = appendix_4df.period_bounds(2026, month)
            self.assertEqual((start.month, start.day), (month, 1))
            self.assertEqual((end + datetime.timedelta(days=1)).day, 1)
            self.assertEqual((end + datetime.timedelta(days=1)).month, month % 12 + 1)
        self.assertEqual(appendix_4df.period_bounds(2026, 2, "quarter"), appendix_4df.quarter_bounds(2026, 2))
        org, _emp, _ind = self._setup_org()
        for month in (5, 8, 12):
            result = utc.execute({"organization": org, "report_kind": "ssc_report", "year": 2026, "period_number": month})
            self.assertTrue(result)
        with self.assertRaises(frappe.ValidationError):
            appendix_4df.period_bounds(2026, 13)

    def test_include_dismissed_filter(self):
        org, _emp, _ind = self._setup_org()
        rows = [{"tin": "1", "full_name": "A", "dismissal_date": datetime.date(2026, 8, 5)},
                {"tin": "2", "full_name": "B", "dismissal_date": None}]
        for include, expected in ((1, 2), (0, 1)):
            with mock.patch.object(utc, "salary_rows", return_value=[dict(r) for r in rows]), \
                    mock.patch.object(appendix_4df, "dividend_rows", return_value=[]):
                data = utc.execute({"organization": org, "report_kind": "tax_calc_pit", "year": 2026,
                                    "period_number": 8, "include_dismissed": include})[1]
            self.assertEqual(len([r for r in data if isinstance(r, dict) and r.get("tin")]), expected)

    # ------------------------------------------------------------------ Д1: 9, 12–15, 18, 21

    def test_min_wage_difference_has_ktn_13_and_column_18(self):
        org, emp, _ind = self._setup_org()
        _accrual(org, emp, "2026-08-31", 5000)
        rows = utc.salary_rows(org, datetime.date(2026, 8, 1), datetime.date(2026, 8, 31), "ssc_report")
        diff = [r for r in rows if r.get("accrual_type") == 13]
        self.assertEqual(len(diff), 1, rows)
        self.assertGreater(diff[0]["min_wage_diff"], 0)
        ordinary = [r for r in rows if not r.get("accrual_type")][0]
        self.assertEqual(ordinary["accrued"], 5000)
        self.assertEqual(ordinary["ssc_base"] + diff[0]["ssc_base"], round(5000 + diff[0]["min_wage_diff"], 2))

        report = self._report(org, "ssc_report", 8)
        report.fill_all()
        files = xml_export.report_files(report, FILL)
        d1 = self._body(files, "J0510111.xsd")
        g9 = d1["T1RXXXXG9"]
        self.assertEqual(sorted(int(v) for v in g9.values()), [13])
        row = next(iter(g9))
        self.assertEqual(float(d1["T1RXXXXG18"][row]), diff[0]["min_wage_diff"])
        self.assertEqual(float(d1["R01G18"]), diff[0]["min_wage_diff"])
        self.assertEqual(float(d1["R01G17"]), round(5000 + diff[0]["min_wage_diff"], 2))

    def test_the_pay_of_a_past_period_has_ktn_1_and_its_month(self):
        org, emp, _ind = self._setup_org()
        _accrual(org, emp, "2026-08-31", 12000, date_from="2026-06-01", date_to="2026-06-30")
        rows = utc.salary_rows(org, datetime.date(2026, 8, 1), datetime.date(2026, 8, 31), "ssc_report")
        past = [r for r in rows if r.get("accrual_type") == 1]
        self.assertEqual(len(past), 1, rows)
        self.assertEqual(past[0]["accrual_month"], "2026-06")
        self.assertEqual(past[0]["earning_type"], "2026-08")

        report = self._report(org, "ssc_report", 8)
        report.fill_all()
        d1 = self._body(xml_export.report_files(report, FILL), "J0510111.xsd")
        row = next(iter(d1["T1RXXXXG9"]))
        self.assertEqual(int(d1["T1RXXXXG9"][row]), 1)
        self.assertEqual((int(d1["T1RXXXXG101"][row]), int(d1["T1RXXXXG102"][row])), (6, 2026))

    def test_the_days_columns(self):
        org, emp, ind = self._setup_org()
        rows = [{"tin": ind.tax_id, "full_name": "Павлюк Яна Михайлівна", "ssc_category": "1", "earning_type": "2026-08",
                 "employment_type": "main", "accrued": 9000.0, "ssc_base": 9000.0, "ssc_accrued": 1980.0,
                 "days_employed": 31, "days_unpaid": 4},
                {"tin": ind.tax_id, "full_name": "Павлюк Яна Михайлівна", "ssc_category": "29", "earning_type": "2026-08",
                 "employment_type": "main", "accrued": 1000.0, "ssc_base": 1000.0, "ssc_accrued": 220.0,
                 "days_disability": 5},
                {"tin": ind.tax_id, "full_name": "Павлюк Яна Михайлівна", "ssc_category": "42", "earning_type": "2026-08",
                 "employment_type": "main", "accrued": 2000.0, "ssc_base": 2000.0, "ssc_accrued": 440.0,
                 "days_maternity": 12}]
        doc = frappe.get_doc({"doctype": "Regulated Report", "organization": org, "report_kind": "ssc_report",
                              "report_type": "original", "periodicity": "month"})
        d1 = xml.appendix_1(doc, datetime.date(2026, 8, 1), rows, {})
        by_category = {int(c): n for n, c in d1["T1RXXXXG8"].items()}
        self.assertEqual(d1["T1RXXXXG14"], {by_category[1]: 31})
        self.assertEqual(d1["T1RXXXXG13"], {by_category[1]: 4})
        self.assertEqual(d1["T1RXXXXG12"], {by_category[29]: 5})
        self.assertEqual(d1["T1RXXXXG15"], {by_category[42]: 12})
        self.assertEqual(set(d1["T1RXXXXG21"].values()), {1})

        # the generator puts the days of the posted absences into the rows of the person
        sick = frappe._dict(date_from="2026-08-03", date_to="2026-08-07", sick_kind="illness")
        maternity = frappe._dict(date_from="2026-08-10", date_to="2026-08-14", sick_kind="maternity")
        unpaid = frappe._dict(date_from="2026-08-17", date_to="2026-08-18", vacation_kind="unpaid")
        generated = [{"ssc_category": "1"}, {"ssc_category": "29"}, {"ssc_category": "42"}]

        def posted(doctype, *_args):
            return {"Sick Leave": [sick, maternity], "Vacation": [unpaid]}.get(doctype, [])

        with mock.patch("beeone_app.payroll.absences._posted", side_effect=posted):
            utc._put_days(generated, emp, "2026-08", {"tin": ind.tax_id}, org)
        self.assertEqual(generated[0]["days_employed"], 31)
        self.assertEqual(generated[0]["days_unpaid"], 2)
        self.assertEqual(generated[1]["days_disability"], 5)
        self.assertEqual(generated[2]["days_maternity"], 5)

    def test_column_21_is_the_main_place_of_work(self):
        org, _emp, ind = self._setup_org()
        base = {"tin": ind.tax_id, "full_name": "Павлюк Яна", "earning_type": "2026-08", "ssc_base": 100.0,
                "ssc_accrued": 22.0, "accrued": 100.0, "days_employed": 31}
        doc = frappe.get_doc({"doctype": "Regulated Report", "organization": org, "report_kind": "ssc_report",
                              "report_type": "original", "periodicity": "month"})
        values = {}
        for kind in ("main", "part_time", "civil_contract"):
            d1 = xml.appendix_1(doc, datetime.date(2026, 8, 1), [{**base, "employment_type": kind}], {})
            values[kind] = d1["T1RXXXXG21"][1]
        self.assertEqual(values, {"main": 1, "part_time": 0, "civil_contract": 0})

    # ------------------------------------------------------------------ the correction removes a row

    def test_a_correction_removes_a_row_of_the_original(self):
        org, emp, _ind = self._setup_org()
        _accrual(org, emp, "2026-08-31", 12000)
        original = self._report(org, "tax_calc_pit", 8)
        original.fill_all()
        wrong = {"tin": make_tax_id(), "full_name": "Хибний Рядок", "income_code": "101", "accrued": 100.0,
                 "paid": 100.0, "pit_accrued": 18.0, "pit_withheld": 18.0, "military_levy_accrued": 5.0,
                 "military_levy_withheld": 5.0}
        original.append("appendix_rows", {"appendix_code": "4ДФ", "line_no": 99, "data": json.dumps(wrong)})
        original.save()
        correcting = self._report(org, "tax_calc_pit", 8, report_type="correcting", original_report=original.name,
                                  correction_number=1)
        correcting.fill_all()
        # the wrong row is not in the corrected data any more
        stored = [json.loads(r.data) for r in correcting.appendix_rows if r.appendix_code == "4ДФ"]
        self.assertNotIn(wrong["tin"], {r["tin"] for r in stored})

        d4 = self._body(xml_export.report_files(correcting, FILL), "J0510411.xsd")
        flags = {n: int(v) for n, v in d4["T1RXXXXG09"].items()}
        removed = [n for n, tin in d4["T1RXXXXG02"].items() if tin == wrong["tin"]]
        self.assertEqual(len(removed), 1)
        self.assertEqual(flags[removed[0]], 1)
        self.assertTrue(all(v == 0 for n, v in flags.items() if n != removed[0]))
        # the removed row is not in the totals
        self.assertNotIn(wrong["accrued"], [float(d4["R01G03A"])])
        self.assertEqual(float(d4["R01G03A"]), sum(float(v) for n, v in d4["T1RXXXXG03A"].items() if n != removed[0]))

    def test_a_row_marked_by_the_user_is_removed(self):
        org, _emp, ind = self._setup_org()
        doc = frappe._dict(report_type="correcting", report_kind="tax_calc_pit")
        self.assertEqual(xml._row_flag(doc, {"row_flag": 1}), 1)
        self.assertEqual(xml._row_flag(doc, {}), 0)
        self.assertIsNone(xml._row_flag(frappe._dict(report_type="original"), {"row_flag": 1}))

    # ------------------------------------------------------------------ FOP

    def test_fop_files_the_monthly_v10_before_july_2026(self):
        org, emp, _ind = self._setup_org("individual_entrepreneur")
        _accrual(org, emp, "2026-05-31", 12000)
        report = frappe.get_doc({
            "doctype": "Regulated Report", "organization": org, "report_kind": "tax_calc_pit", "periodicity": "quarter",
            "year": 2026, "period_number": 2, "period_from": "2026-04-01", "period_to": "2026-06-30",
            "report_type": "original", "posting_date": "2026-07-10"}).insert()
        report.fill_all()
        packages = xml_export.report_packages(report, FILL)
        self.assertEqual(len(packages), 1)  # the month with data only
        names = [xml_export.parse(data)[0] for _n, data in packages[0]]
        self.assertEqual(names[0], "F0500110.xsd")
        self.assertIn("F0510110.xsd", names)
        self.assertIn("F0510410.xsd", names)
        head = xml_export.parse(packages[0][0][1])[1]
        self.assertEqual(str(head["PERIOD_TYPE"]), "1")
        self.assertEqual(str(head["PERIOD_MONTH"]), "5")

    # ------------------------------------------------------------------ the XSD and the docs

    def test_xsd_v11_are_the_official_files(self):
        for name, digest in OFFICIAL_V11.items():
            data = (APP / "tax_reporting" / "xsd" / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest, name)
        readme = (APP / "tax_reporting" / "xsd" / "README.md").read_text(encoding="utf-8")
        self.assertIn("719211.zip", readme)
        self.assertNotIn("compare with the next СКЗ before production", readme)

    def test_the_docs_describe_the_monthly_periodicity(self):
        text = (APP.parent / "docs" / "звітність" / "звіт-пдфо-вз-есв.md").read_text(encoding="utf-8")
        self.assertNotIn("подається щоквартально за чинною формою", text)
        self.assertNotIn("за кожен місяць кварталу. Рішення: подається разом з розрахунком щоквартально", text)
        self.assertNotIn("Розрахунок (разом із Додатком 1 (Д1)) — 40 календарних днів після закінчення кварталу", text)
        self.assertIn("**щомісяця**", text)
        self.assertIn("20 календарних днів", text)

    def test_the_blank_shows_the_new_columns(self):
        org, emp, _ind = self._setup_org()
        _accrual(org, emp, "2026-08-31", 5000)
        report = self._report(org, "ssc_report", 8)
        report.fill_all()
        html = blank.d1_page(report, {}, blank.ssc_rows(report))
        self.assertIn(">13<", html)
