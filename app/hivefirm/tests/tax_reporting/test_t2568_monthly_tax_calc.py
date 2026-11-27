# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Tests for T-2568: monthly tax calculation for legal entities and quarterly F05 for FOP."""

import datetime

import frappe

from hivefirm.tax_reporting import xml_export
from hivefirm.tax_reporting.blanks import values
from hivefirm.tax_reporting.blanks.forms import tax_calc_pit as blank
from hivefirm.tax_reporting.data import report_kinds
from hivefirm.tax_reporting.report.unified_tax_calculation import unified_tax_calculation as utc
from hivefirm.tests.base import HiveFirmTestCase
from hivefirm.tests.factories.company import make_organization, make_responsible_person
from hivefirm.tests.factories.payroll import make_employee, make_individual, make_tax_id
from hivefirm.tests.factories.tax_reporting import make_reporting_setting

KATOTTG = "UA80000000000875983"
FILL = datetime.date(2026, 11, 20)


def _accrual(organization, employee, pay_period, amount, pit, levy, ssc):
    kind_acc = frappe.db.get_value("Earning Deduction Kind", {"calc_method": "fixed_amount"}, "name")
    if not kind_acc:
        kind_acc = frappe.get_doc({
            "doctype": "Earning Deduction Kind", "code": "acc_t2568", "title": "Оклад",
            "kind_type": "accrual", "calc_method": "fixed_amount", "is_active": 1,
        }).insert(ignore_permissions=True).name
    kinds = {}
    for method, kind_type in (("pit", "deduction"), ("military_levy", "deduction"), ("ssc", "contribution")):
        k = frappe.db.get_value("Earning Deduction Kind", {"calc_method": method}, "name")
        if not k:
            k = frappe.get_doc({
                "doctype": "Earning Deduction Kind", "code": f"{method}_t2568",
                "title": method, "kind_type": kind_type, "calc_method": method, "is_active": 1,
            }).insert(ignore_permissions=True).name
        kinds[method] = k

    doc = frappe.get_doc({
        "doctype": "Payroll Accrual",
        "organization": organization,
        "posting_date": pay_period,
        "pay_period": pay_period,
        "accruals": [{"employee": employee, "earning_kind": kind_acc, "amount": amount}],
        "deductions": [
            {"employee": employee, "earning_kind": kinds["pit"], "base_amount": amount, "amount": pit},
            {"employee": employee, "earning_kind": kinds["military_levy"], "base_amount": amount, "amount": levy},
        ],
        "contributions": [
            {"employee": employee, "earning_kind": kinds["ssc"], "base_amount": amount, "amount": ssc},
        ],
    }).insert(ignore_permissions=True)
    doc.submit()
    return doc


class TestT2568MonthlyTaxCalc(HiveFirmTestCase):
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
        make_responsible_person(organization=org, employee=head.name, person_name="Владислав ЧОРНОБАЙ",
                                valid_from="2020-01-01")
        worker_ind = make_individual(last_name="Павлюк", first_name="Яна", middle_name="Михайлівна",
                                     gender="female", tax_id=make_tax_id(gender="female"), documents=[])
        worker = make_employee(organization=org, individual=worker_ind.name, hire_date="2025-01-01")
        return org, worker.name, worker_ind

    def test_the_kinds_are_monthly(self):
        for code in ("tax_calc_pit", "ssc_report"):
            self.assertEqual(report_kinds.BY_CODE[code]["periodicity"], "month")
            self.assertEqual(report_kinds.BY_CODE[code]["deadline_days"], 20)

    def test_superseded_periodicity(self):
        frappe.db.set_value("Report Kind", "tax_calc_pit", {"periodicity": "quarter", "deadline_days": 40},
                            update_modified=False)
        frappe.db.set_value("Report Kind", "ssc_report", {"periodicity": "quarter", "deadline_days": 40},
                            update_modified=False)
        changes = report_kinds.ensure_predefined()
        self.assertGreaterEqual(changes, 2)
        for code in ("tax_calc_pit", "ssc_report"):
            doc = frappe.get_doc("Report Kind", code)
            self.assertEqual(doc.periodicity, "month")
            self.assertEqual(doc.deadline_days, 20)

    def test_the_generator_counts_the_month(self):
        org, emp, _ind = self._setup_org()
        _accrual(org, emp, "2026-08-31", 10000, 1800, 500, 2200)
        _accrual(org, emp, "2026-09-30", 15000, 2700, 750, 3300)

        res = utc.execute({
            "organization": org, "report_kind": "tax_calc_pit",
            "date_from": "2026-08-01", "date_to": "2026-08-31",
        })
        rows = [r for r in res[1] if isinstance(r, dict) and r.get("income_code") == "101"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["accrued"], 10000)
        self.assertEqual(rows[0]["pit_accrued"], 1800)

    def test_a_month_of_v11(self):
        org, emp, _ind = self._setup_org()
        _accrual(org, emp, "2026-08-31", 12000, 2160, 600, 2640)

        doc = frappe.get_doc({
            "doctype": "Regulated Report", "organization": org, "report_kind": "tax_calc_pit",
            "periodicity": "month", "year": 2026, "period_number": 8,
            "period_from": "2026-08-01", "period_to": "2026-08-31", "report_type": "original",
            "posting_date": "2026-09-05",
        }).insert()
        doc.fill_all()
        files = xml_export.report_files(doc, FILL)
        xsds = [xml_export.parse(data)[0] for _n, data in files]
        self.assertEqual(xsds, ["J0500111.xsd", "J0510111.xsd", "J0510411.xsd"])

        html = values.printable(doc)
        self.assertIn("серпень 2026", html)
        self.assertIn("ПОДАТКОВИЙ РОЗРАХУНОК", html)

    def test_fop_quarter(self):
        org, emp, _ind = self._setup_org("individual_entrepreneur")
        rnokpp = frappe.db.get_value("Organization", org, "rnokpp")
        _accrual(org, emp, "2026-07-31", 10000, 1800, 500, 2200)
        _accrual(org, emp, "2026-08-31", 11000, 1980, 550, 2420)
        _accrual(org, emp, "2026-09-30", 12000, 2160, 600, 2640)

        doc = frappe.get_doc({
            "doctype": "Regulated Report", "organization": org, "report_kind": "tax_calc_pit",
            "year": 2026, "period_number": 3,
            "period_from": "2026-07-01", "period_to": "2026-09-30", "report_type": "original",
            "posting_date": "2026-10-15",
        }).insert()
        doc.fill_all()
        self.assertEqual(doc.periodicity, "quarter")

        files = xml_export.report_files(doc, FILL)
        xsds = [xml_export.parse(data)[0] for _n, data in files]
        self.assertEqual(xsds[0], "F0500111.xsd")
        self.assertEqual(xsds.count("F0510111.xsd"), 3)
        self.assertEqual(xsds.count("F0510411.xsd"), 3)

        _xsd, head, body = xml_export.parse(files[0][1])
        self.assertEqual(head["C_DOC"], "F05")
        self.assertEqual(body["HTIN"], rnokpp)
        self.assertEqual(body["HZKV"], "3")
        self.assertEqual(body["R0101G3"], "10000.00")
        self.assertEqual(body["R0101G4"], "11000.00")
        self.assertEqual(body["R0101G5"], "12000.00")
        self.assertEqual((body["R061G3"], body["R064G3"]), ("3", "3"))

    def test_fop_periodicity(self):
        org = make_organization(legal_entity_kind="individual_entrepreneur").name
        self.assertEqual(report_kinds.periodicity_for("tax_calc_pit", org), ("quarter", 40))
        self.assertEqual(report_kinds.periodicity_for("ssc_report", org), ("quarter", 40))
        legal_org = make_organization(legal_entity_kind="legal_entity").name
        self.assertEqual(report_kinds.periodicity_for("tax_calc_pit", legal_org), ("month", 20))
