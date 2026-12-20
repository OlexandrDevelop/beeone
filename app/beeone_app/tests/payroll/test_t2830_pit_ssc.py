# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2830 (docs/зарплата/нарахування-зарплати.md А4а, А5, А7; docs/зарплата/індексація.md; фізичні-особи.md):

- AC1 the PSP by the application of the individual: 100 / 150 / 200 % and per child, the income limit × children (169.4.1);
- AC2 the dismissal on the last day of the month keeps the minimum base of ЄСВ; a vacation without pay drops it, a sick
  leave does not;
- AC3 the minimum wage top-up is reversed when a later accrual of the month reaches the minimum (F-403 is in
  tests/ledger/test_payroll_storno.py);
- AC4 the indexation of every kind of pay for the worked time, the base month by the raises, the fixed amount (п. 5);
- AC5 the 2025 parameters (PSP 1 514 / 4 240) and the maximum base of ЄСВ = 20 minimum wages, by the patch on PostgreSQL.

2026: living wage 3 328 → PSP 1 664, income limit 4 660; minimum wage 8 647; ЄСВ 22 %.
"""

from decimal import Decimal
from unittest.mock import patch

import frappe

from beeone_app.payroll.calc import indexation as ix
from beeone_app.payroll.calc.pit import calc_pit, psp_for_month
from beeone_app.payroll.calc.ssc import calc_ssc, worked_whole_month_on_main
from beeone_app.payroll.calc.tax_params import psp_params
from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_business_unit, make_organization
from beeone_app.tests.factories.payroll import (
    add_accrual_row,
    make_employee,
    make_employee_history,
    make_individual,
    make_payroll_register_row,
    make_planned_earnings,
    make_work_schedule,
)
from beeone_app.tests.factories.tax_reporting import make_tax_parameter

MARCH = frappe.utils.getdate("2026-03-01")
GLOBAL = {"organization": ["is", "not set"]}


def _ensure(parameter, valid_from, value):
    from beeone_app.company.tax_parameters import tax_parameter

    if Decimal(str(tax_parameter(parameter, None, valid_from) or 0)) != Decimal(str(value)):
        frappe.db.delete("Tax Parameter", {"parameter": parameter, "valid_from": valid_from})
        make_tax_parameter(parameter=parameter, valid_from=valid_from, value=value)


class PayrollCase(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_beeone_settings

        make_beeone_settings(use_payroll=1, use_time_tracking=1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        ensure_predefined_kinds()
        for parameter, value in (("min_wage", 8647), ("living_wage", 3328), ("psp_share", 50),
                                 ("psp_income_multiplier", 1.4)):
            _ensure(parameter, "2026-01-01", value)
        self.org = make_organization().name
        self.department = make_business_unit(unit_type="department").name
        self.schedule = make_work_schedule().name

    def employee(self, hired="2026-01-01", individual=None, **history):
        values = {"organization": self.org, "hire_date": hired}
        if individual:
            values["individual"] = individual
        employee = make_employee(**values).name
        make_employee_history(employee=employee, period=hired, department=self.department, employment_type="main",
                              work_schedule=self.schedule, **history)
        return employee

    def doc(self, period="2026-03-01"):
        return frappe.get_doc({"doctype": "Payroll Accrual", "organization": self.org, "pay_period": period,
                               "posting_date": frappe.utils.get_last_day(period)})


class TestPSPApplication(PayrollCase):
    """AC1."""

    def person(self, *applications):
        return make_individual(psp_applications=[
            {"category": c, "children": n, "valid_from": f, "valid_to": t} for c, n, f, t in applications
        ]).name

    def psp(self, individual, base, period=MARCH):
        employee = frappe.db.get_value("Employee", {"individual": individual, "organization": self.org})
        employee = employee or self.employee(hired="2025-01-01", individual=individual)
        return psp_for_month(self.org, employee, frappe.utils.getdate(period), Decimal(base))

    def test_amounts_by_category_and_children(self):
        cases = (
            # category, children, month base → PSP
            ("base", 0, 4000, "1664.00"),
            ("base", 0, 4660, "1664.00"),  # the limit itself is in
            ("base", 0, 4670, "0"),
            ("increased", 0, 4000, "2496.00"),  # 150 % (169.1.3)
            ("maximum", 0, 4000, "3328.00"),  # 200 % (169.1.4)
            ("children", 2, 9000, "3328.00"),  # 100 % per child, the limit 4 660 × 2 = 9 320 (169.1.2, 169.4.1)
            ("children", 2, 9330, "0"),
            ("children", 3, 13980, "4992.00"),
            ("children_increased", 1, 4600, "2496.00"),  # 150 % per child (169.1.3 «а»)
            ("children_increased", 3, 13000, "7488.00"),
        )
        for category, children, base, expected in cases:
            with self.subTest(category=category, children=children, base=base):
                individual = self.person((category, children, "2026-01-01", None))
                self.assertEqual(self.psp(individual, base), Decimal(expected))

    def test_pit_of_the_month_with_the_children_psp(self):
        employee = self.employee(individual=self.person(("children", 2, "2026-01-01", None)))
        doc = self.doc()
        add_accrual_row(doc, employee, "salary", 9000, department=self.department)
        # (9 000 − 3 328) × 18 % = 1 020.96
        self.assertEqual(calc_pit(doc, employee)["amount"], Decimal("1020.96"))

    def test_application_period_and_the_flag(self):
        individual = self.person(("maximum", 0, "2026-01-01", "2026-02-28"), ("base", 0, "2026-04-01", None))
        self.assertEqual(frappe.db.get_value("Individual", individual, "social_benefit"), 1)
        self.assertEqual(self.psp(individual, 4000, frappe.utils.getdate("2026-02-01")), Decimal("3328.00"))
        self.assertEqual(self.psp(individual, 4000), Decimal(0))  # no application in March
        self.assertEqual(self.psp(individual, 4000, frappe.utils.getdate("2026-04-01")), Decimal("1664.00"))
        self.assertEqual(self.psp(make_individual().name, 4000), Decimal(0))

    def test_flag_without_application_rows_keeps_the_base_psp(self):
        individual = make_individual(social_benefit=1).name
        self.assertEqual(self.psp(individual, 4000), Decimal("1664.00"))

    def test_not_on_the_main_place_no_psp(self):
        individual = self.person(("maximum", 0, "2026-01-01", None))
        employee = make_employee(organization=self.org, individual=individual, employment_type="part_time").name
        make_employee_history(employee=employee, period="2026-01-01", employment_type="part_time")
        self.assertEqual(psp_for_month(self.org, employee, MARCH, Decimal(4000)), Decimal(0))

    def test_application_checks(self):
        for rows in (
            [("children", 1, "2026-01-01", None)],  # two children at least for 169.1.2
            [("children_increased", 0, "2026-01-01", None)],
            [("base", 0, "2026-01-01", None), ("increased", 0, "2026-03-01", None)],  # overlap
            [("base", 0, "2026-03-01", "2026-02-01")],
        ):
            with self.subTest(rows=rows), self.assertRaises(frappe.ValidationError):
                self.person(*rows)

    def test_psp_of_2025(self):
        self.assertEqual(psp_params("2025-03-31"), {"psp_amount": Decimal("1514.00"), "psp_income_limit": Decimal(4240)})
        individual = self.person(("children", 2, "2025-01-01", None))
        # 1 514 × 2; the limit 4 240 × 2 = 8 480
        self.assertEqual(self.psp(individual, 8480, frappe.utils.getdate("2025-03-01")), Decimal("3028.00"))
        self.assertEqual(self.psp(individual, 8490, frappe.utils.getdate("2025-03-01")), Decimal(0))


class TestSSCMinimumBase(PayrollCase):
    """AC2: the dismissal on the last day of the month is a working day."""

    def ssc(self, employee, amount=5000):
        doc = self.doc()
        add_accrual_row(doc, employee, "salary", amount, department=self.department)
        return calc_ssc(doc, employee)

    def test_dismissal_on_the_last_day_keeps_the_minimum_base(self):
        employee = self.employee()
        make_employee_history(employee=employee, period="2026-03-31", is_working=0, employment_type="main")
        self.assertTrue(worked_whole_month_on_main(employee, 2026, 3))
        result = self.ssc(employee)
        # 8 647 × 22 % = 1 902.34
        self.assertEqual((result["effective_base_month"], result["amount"]), (Decimal("8647.00"), Decimal("1902.34")))

    def test_dismissal_before_the_last_day_gives_the_actual_base(self):
        employee = self.employee()
        make_employee_history(employee=employee, period="2026-03-30", is_working=0, employment_type="main")
        self.assertFalse(worked_whole_month_on_main(employee, 2026, 3))
        self.assertEqual(self.ssc(employee)["amount"], Decimal("1100.00"))

    def absence(self, doctype, **values):
        doc = frappe.get_doc({"doctype": doctype, "organization": self.org, "posting_date": "2026-03-10",
                              "date_from": "2026-03-10", "date_to": "2026-03-12", "docstatus": 1, **values})
        doc.db_insert()

    def test_vacation_without_pay_drops_the_minimum_base_sick_leave_keeps_it(self):
        unpaid, sick = self.employee(), self.employee()
        self.absence("Vacation", employee=unpaid, vacation_kind="unpaid")
        self.absence("Sick Leave", employee=sick)
        self.assertFalse(worked_whole_month_on_main(unpaid, 2026, 3))
        self.assertEqual(self.ssc(unpaid)["amount"], Decimal("1100.00"))
        self.assertTrue(worked_whole_month_on_main(sick, 2026, 3))
        self.assertEqual(self.ssc(sick)["amount"], Decimal("1902.34"))

    def test_maternity_sick_leave_drops_the_minimum_base(self):
        # T-3032: the maternity benefit 8 200 of April is not the pay of the month; the base stays the actual 5 000
        # (ЗУ № 2464 ст. 8 ч. 5), not 8 647; 5 000 × 22 % = 1 100.00
        employee = self.employee()
        self.absence("Sick Leave", employee=employee, sick_kind="maternity", date_from="2026-03-10", date_to="2026-07-12")
        for month in (3, 4):
            self.assertFalse(worked_whole_month_on_main(employee, 2026, month))
        result = self.ssc(employee)
        self.assertEqual((result["effective_base_month"], result["amount"]), (Decimal("5000.00"), Decimal("1100.00")))
        # a month after the leave is whole again
        self.assertTrue(worked_whole_month_on_main(employee, 2026, 8))


class TestMinWageTopupStorno(PayrollCase):
    """AC3: posted March 6 000 salary + 2 647 top-up; a later document of March raises the pay."""

    def test_later_accrual_reverses_the_topup(self):
        from beeone_app.payroll.calc.min_wage import KIND, is_auto_storno, rebuild

        for bonus, expected in ((3000, -2647.0), (1000, -1000.0), (500, -500.0)):
            with self.subTest(bonus=bonus):
                employee = self.employee()
                for kind, amount in (("salary", 6000), (KIND, 2647)):
                    make_payroll_register_row(organization=self.org, employee=employee, earning_kind=kind, amount=amount)
                doc = self.doc()
                add_accrual_row(doc, employee, "bonus", bonus, department=self.department)
                rebuild(doc)
                row = next(r for r in doc.accruals if r.earning_kind == KIND)
                # 3 000: the month 9 000 ≥ 8 647, all 2 647 back; 1 000: 8 647 − 7 000 = 1 647 → −1 000
                self.assertEqual((row.amount, row.rate, row.is_manual), (expected, -expected, 0))
                self.assertTrue(is_auto_storno(doc, row))
                row.amount = expected - 1
                self.assertFalse(is_auto_storno(doc, row))

    def test_no_storno_without_an_earlier_topup(self):
        from beeone_app.payroll.calc.min_wage import KIND, rebuild

        employee = self.employee()
        make_payroll_register_row(organization=self.org, employee=employee, earning_kind="salary", amount=9000)
        doc = self.doc()
        add_accrual_row(doc, employee, "bonus", 500, department=self.department)
        rebuild(doc)
        self.assertNotIn(KIND, [r.earning_kind for r in doc.accruals])


CPI_2026 = {1: "1.007", 2: "1.01", 3: "1.017", 4: "1.014", 5: "1.009", 6: "0.999", 7: "1.003", 8: "1.001", 9: "1.021"}


def _cpi():
    return {frappe.utils.getdate(f"2026-{m:02d}-01"): Decimal(v) for m, v in CPI_2026.items()}


class TestIndexation(PayrollCase):
    """AC4. From the base month December 2025: January–March 103.4 % → 3.4 % from May 2026."""

    def setUp(self):
        super().setUp()
        patcher = patch.object(ix, "_cpi", _cpi)
        patcher.start()
        self.addCleanup(patcher.stop)

    def staff(self, salary, raised=None, hired="2025-12-01", kind="salary"):
        employee = self.employee(hired=hired)
        make_planned_earnings(employee=employee, earning_kind=kind, amount=salary, period=hired)
        if raised:
            make_planned_earnings(employee=employee, earning_kind=kind, amount=raised[1], period=raised[0])
        return employee

    def test_base_month_is_the_last_raise_of_the_own_rate(self):
        employee = self.staff(3000, ("2026-06-01", 3050))
        self.assertEqual(str(ix.base_month(employee, "2026-05-01")), "2025-12-01")
        self.assertEqual(str(ix.base_month(employee, "2026-07-01")), "2026-06-01")

    def test_fixed_indexation_when_the_raise_is_below_the_indexation(self):
        # June 2026 by the base December 2025: 3.4 % × 3 000 = 102.00; the raise 50 < 102 → fixed 52.00
        employee = self.staff(3000, ("2026-06-01", 3050))
        self.assertEqual(ix.fixed_amount(employee, frappe.utils.getdate("2026-06-01"), self.org), Decimal("52.00"))
        july = ix.calc_indexation(employee, "2026-07-01", self.org, 3050)
        self.assertEqual((july["percent"], july["fixed"], july["amount"]), (0.0, 52.0, 52.0))
        # half of the norm worked: half of the fixed amount
        self.assertEqual(ix.calc_indexation(employee, "2026-07-01", self.org, 1525, 88, 176)["amount"], 26.0)
        # the raise 200 ≥ 102: no fixed amount
        bigger = self.staff(3000, ("2026-06-01", 3200))
        self.assertEqual(ix.calc_indexation(bigger, "2026-07-01", self.org, 3200)["amount"], 0.0)

    def test_newly_hired_base_month_is_the_raise_of_the_position(self):
        from beeone_app.tests.factories.payroll import make_position

        position = make_position().name
        for day, salary in (("2025-06-01", 8000), ("2025-10-01", 9000)):
            table = frappe.get_doc({"doctype": "Staffing Table", "organization": self.org, "posting_date": day,
                                    "effective_date": day, "docstatus": 1})
            table.db_insert()
            frappe.get_doc({"doctype": "Staffing Table Row", "parent": table.name, "parenttype": "Staffing Table",
                            "parentfield": "rows", "idx": 1, "position": position, "department": self.department,
                            "staff_units": 1, "salary": salary}).db_insert()
        employee = self.employee(hired="2026-02-01", position=position)
        self.assertEqual(str(ix.base_month(employee, "2026-03-01")), "2025-10-01")

    def test_hourly_worker_gets_the_indexation_row(self):
        from beeone_app.payroll.accrual_fill import fill_accruals

        employee = self.staff(60, kind="hourly_pay")
        doc = self.doc("2026-06-01")
        with patch("beeone_app.payroll.calc.hourly.hourly_qty", return_value=100):  # the hours of the register
            fill_accruals(doc)
        rows = {r.earning_kind: r for r in doc.accruals if r.employee == employee}
        self.assertNotIn("salary", rows)
        self.assertEqual(rows["hourly_pay"].amount, 6000)  # 100 h × 60
        # 3.4 % × the living wage 3 328 = 113.15
        self.assertEqual((rows["indexation"].rate, rows["indexation"].amount), (3.4, 113.15))


class TestParametersPatch(BeeOneTestCase):
    """AC5 on populated PostgreSQL: the old seed is corrected, the user records are kept, a rerun changes nothing."""

    def test_patch(self):
        from beeone_app.company.tax_parameters import SSC_MAX_BASIS, SSC_MAX_BASIS_OLD
        from beeone_app.patches.t2830_payroll_parameters import execute

        frappe.db.delete("Tax Parameter", {"parameter": ("in", ("ssc_max_multiplier", "psp_share", "psp_income_multiplier")),
                                           "valid_from": ("in", ("2025-01-01", "2026-01-01"))})
        seed = make_tax_parameter(parameter="ssc_max_multiplier", valid_from="2026-01-01", value=15,
                                  comment=SSC_MAX_BASIS_OLD)
        user = make_tax_parameter(parameter="psp_share", valid_from="2025-01-01", value=60, comment="entered by the user")
        for _run in range(2):
            execute()
            rows = frappe.get_all("Tax Parameter", filters={"parameter": "ssc_max_multiplier", "valid_from": "2026-01-01",
                                                             **GLOBAL}, fields=["name", "value", "comment"])
            self.assertEqual([(r.name, float(r.value), r.comment) for r in rows], [(seed.name, 20.0, SSC_MAX_BASIS)])
            self.assertEqual(float(frappe.db.get_value("Tax Parameter", user.name, "value")), 60.0)
            self.assertEqual(frappe.db.count("Tax Parameter", {"parameter": "psp_share", "valid_from": "2025-01-01"}), 1)
            limit = frappe.get_all("Tax Parameter", filters={"parameter": "psp_income_multiplier",
                                                             "valid_from": "2025-01-01", **GLOBAL}, pluck="value")
            self.assertEqual([float(v) for v in limit], [1.4])
        # a record the user changed is not the old seed: it is kept
        frappe.db.set_value("Tax Parameter", seed.name, {"value": 18, "comment": "user"})
        execute()
        self.assertEqual(float(frappe.db.get_value("Tax Parameter", seed.name, "value")), 18.0)
        frappe.db.set_value("Tax Parameter", user.name, "value", 50)
        self.assertEqual(psp_params("2025-03-31"), {"psp_amount": Decimal("1514.00"), "psp_income_limit": Decimal(4240)})
