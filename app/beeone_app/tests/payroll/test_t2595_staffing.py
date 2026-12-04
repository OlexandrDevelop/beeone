"""T-2595 source contract: docs/зарплата/штатний-розпис.md, звіт-вакансії.md, фізичні-особи.md («Друковані форми»).

AC1 the staffing table with its effective date is entered and printed; a hire over the staff units warns;
AC2 the report «Вакансії» shows the vacant staff units on a date; AC3 the personal card П-2 is printed from the
individual and the HR records. The prints are the real ones (frappe.get_print of the standard print formats).
"""

import re
from datetime import date
from unittest import mock

import frappe

from beeone_app.payroll import staffing
from beeone_app.payroll.print_format import personnel_forms as pf
from beeone_app.payroll.report.vacancies import vacancies as report
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


class TestStaffing(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_business_unit, make_beeone_settings, make_organization
        from beeone_app.tests.factories.payroll import make_position, make_work_schedule

        make_beeone_settings(accounting_start_date="2025-01-01", use_payroll=1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        self.org = make_organization().name
        self.office = make_business_unit(unit_type="department").name
        self.shop = make_business_unit(unit_type="department").name
        tag = make_tag()
        self.manager = make_position(title=f"Менеджер {tag}", kp_code="1475.4").name
        self.clerk = make_position(title=f"Касир {tag}").name
        self.driver = make_position(title=f"Водій {tag}").name
        self.schedule = make_work_schedule().name

    def _table(self, effective, rows, submit=True, **values):
        doc = frappe.get_doc({"doctype": "Staffing Table", "organization": self.org, "posting_date": effective,
                              "effective_date": effective, "rows": rows, **values})
        doc.insert(ignore_permissions=True)
        if submit:
            doc.submit()
        return doc

    def _working(self, position, department, period="2025-03-01", employment_type="main"):
        from beeone_app.tests.factories.payroll import make_employee, make_employee_history

        employee = make_employee(organization=self.org).name
        make_employee_history(employee=employee, period=period, position=position, department=department,
                              employment_type=employment_type)
        return employee

    def _hire(self, position, department, day="2026-03-02", employment_type="main"):
        from beeone_app.tests.factories.payroll import make_employee

        employee = make_employee(organization=self.org).name
        doc = frappe.get_doc({"doctype": "Hire Transfer Dismissal", "organization": self.org, "operation_kind": "hire",
                              "posting_date": day, "employees": [{
                                  "employee": employee, "effective_date": day, "employment_type": employment_type,
                                  "department": department, "position": position, "work_schedule": self.schedule}]})
        doc.insert(ignore_permissions=True)
        return doc

    def _post_and_collect(self, doc):
        messages = []
        real = frappe.msgprint

        def record(message, *args, **kwargs):
            messages.append(str(message))
            return real(message, *args, **kwargs)

        with mock.patch.object(frappe, "msgprint", side_effect=record):
            doc.submit()
        return [m for m in messages if "штатн" in m]

    # AC1: entered with the effective date
    def test_ac1_rows_are_checked_and_the_fund_is_counted(self):
        def bad(**row):
            return [{"department": self.office, "position": self.manager, "staff_units": 1, **row}]

        for rows in (bad(staff_units=0), bad(salary=20000, salary_max=15000),
                     bad() + [{"department": self.office, "position": self.manager, "staff_units": 2}]):
            with self.assertRaises(frappe.ValidationError):
                self._table("2026-01-01", rows, submit=False)
        doc = self._table("2026-01-01", [
            {"department": self.office, "position": self.manager, "staff_units": 2, "salary": 25000, "salary_max": 30000},
            {"department": self.shop, "position": self.clerk, "staff_units": 1.5, "salary": 12000},
            {"department": self.shop, "position": self.manager, "staff_units": 1, "salary": 20000},
        ])
        self.assertEqual([r.monthly_fund for r in doc.rows], [50000, 18000, 20000])
        self.assertEqual((doc.total_units, doc.total_fund), (4.5, 88000))
        self.assertTrue(doc.name.startswith("ШР"), doc.name)
        # the same effective date twice is refused; an empty table cannot be posted
        with self.assertRaises(frappe.ValidationError):
            self._table("2026-01-01", [{"department": self.office, "position": self.driver, "staff_units": 1}])
        with self.assertRaises(frappe.ValidationError):
            self._table("2026-02-01", [])

    def test_ac1_the_table_in_force_is_the_latest_effective_one(self):
        first = self._table("2026-01-01", [{"department": self.office, "position": self.manager, "staff_units": 2}])
        second = self._table("2026-04-01", [{"department": self.office, "position": self.manager, "staff_units": 3}])
        self._table("2026-06-01", [{"department": self.office, "position": self.manager, "staff_units": 9}], submit=False)
        self.assertIsNone(staffing.table_on(self.org, "2025-12-31"))
        self.assertEqual(staffing.table_on(self.org, "2026-03-31"), first.name)
        self.assertEqual(staffing.table_on(self.org, "2026-07-01"), second.name)  # a draft is not in force
        name, effective, units = staffing.positions_on(self.org, "2026-04-01")
        self.assertEqual((name, str(effective)), (second.name, "2026-04-01"))
        self.assertEqual(units[(self.office, self.manager)]["staff_units"], 3)
        second.cancel()
        self.assertEqual(staffing.table_on(self.org, "2026-07-01"), first.name)

    def test_ac1_the_print_lists_the_positions_by_departments(self):
        doc = self._table("2026-01-01", [
            {"department": self.office, "position": self.manager, "staff_units": 2, "salary": 25000, "salary_max": 30000},
            {"department": self.shop, "position": self.clerk, "staff_units": 1.5, "salary": 12000},
        ], approval_order="№ 5-к від 28.12.2025")
        html = _text(frappe.get_print("Staffing Table", doc.name, "staffing_table_print"))
        title = lambda doctype, name: frappe.db.get_value(doctype, name, "title")
        self.assertIn("Штатний розпис на 2026 рік", html)
        self.assertIn("вводиться в дію з 01.01.2026", html)
        self.assertIn("наказом № 5-к від 28.12.2025", html)
        for text in (title("Business Unit", self.office), title("Business Unit", self.shop), title("Position", self.manager),
                     "1475.4", "25 000,00 – 30 000,00", "50 000,00", "1,5", "18 000,00", "Усього", "3,5", "68 000,00"):
            self.assertIn(text, html)

    # AC1: a hire over the staff units warns and posts
    def test_ac1_a_hire_over_the_staff_units_warns(self):
        self._table("2026-01-01", [{"department": self.office, "position": self.manager, "staff_units": 2},
                                   {"department": self.shop, "position": self.clerk, "staff_units": 1}])
        self._working(self.manager, self.office)
        self._working(self.manager, self.office, employment_type="civil_contract")  # not on the staff
        within = self._hire(self.manager, self.office)
        self.assertEqual(self._post_and_collect(within), [])
        self.assertEqual(within.docstatus, 1)

        over = self._hire(self.manager, self.office, day="2026-03-03")
        warnings = self._post_and_collect(over)
        self.assertEqual(over.docstatus, 1)  # only a warning: the order is posted
        office = frappe.db.get_value("Business Unit", self.office, "title")
        manager = frappe.db.get_value("Position", self.manager, "title")
        self.assertEqual(warnings, [f"Перевищення штатного розпису: {office} / {manager} — ставок 2, буде зайнято 3"])

        absent = self._hire(self.driver, self.office, day="2026-03-04")
        warnings = self._post_and_collect(absent)
        self.assertEqual(len(warnings), 1)
        self.assertIn("немає в штатному розписі з 01.01.2026", warnings[0])

        # a civil contract takes no staff unit; a hire before any staffing table is not checked
        self.assertEqual(staffing.hr_document_warnings(self._hire(self.manager, self.office, "2026-03-05", "civil_contract")), [])
        self.assertEqual(staffing.hr_document_warnings(self._hire(self.manager, self.office, "2025-12-01")), [])

    def test_ac1_two_rows_of_one_order_count_together(self):
        self._table("2026-01-01", [{"department": self.shop, "position": self.clerk, "staff_units": 1}])
        doc = self._hire(self.clerk, self.shop)
        from beeone_app.tests.factories.payroll import make_employee

        doc.append("employees", {"employee": make_employee(organization=self.org).name, "effective_date": "2026-03-02",
                                 "employment_type": "part_time", "department": self.shop, "position": self.clerk,
                                 "work_schedule": self.schedule})
        warnings = staffing.hr_document_warnings(doc)
        self.assertEqual(len(warnings), 1)
        self.assertIn("ставок 1, буде зайнято 2", warnings[0])

    # AC2
    def test_ac2_vacancies_on_a_date(self):
        self._table("2026-01-01", [{"department": self.office, "position": self.manager, "staff_units": 3, "salary": 25000},
                                   {"department": self.shop, "position": self.clerk, "staff_units": 1}])
        self._working(self.manager, self.office, period="2025-03-01")
        self._working(self.manager, self.office, period="2026-05-01")  # hired later: still vacant on 01.04
        self._working(self.clerk, self.shop)
        self._working(self.driver, self.shop)  # out of the staffing table
        gone = self._working(self.manager, self.office)
        from beeone_app.tests.factories.payroll import make_employee_history

        make_employee_history(employee=gone, period="2026-02-15", is_working=0, position=self.manager,
                              department=self.office)

        _columns, rows, message = report.execute({"organization": self.org, "date": "2026-04-01"})
        self.assertIsNone(message)
        self.assertEqual([(r["position"], r["staff_units"], r["occupied"], r["vacant"]) for r in rows],
                         [(self.manager, 3, 1, 2)])
        _columns, rows, _m = report.execute({"organization": self.org, "date": "2026-06-01", "vacant_only": 0})
        found = {(r["department"], r["position"]): (r["staff_units"], r["occupied"], r["vacant"]) for r in rows}
        self.assertEqual(found, {(self.office, self.manager): (3, 2, 1), (self.shop, self.clerk): (1, 1, 0),
                                 (self.shop, self.driver): (0, 1, -1)})
        _columns, rows, _m = report.execute({"organization": self.org, "date": "2026-06-01", "vacant_only": 0,
                                             "department": self.shop})
        self.assertEqual({r["department"] for r in rows}, {self.shop})
        _columns, rows, message = report.execute({"organization": self.org, "date": "2025-12-31"})
        self.assertEqual((rows, message), ([], "На 31.12.2025 немає затвердженого штатного розпису"))


class TestPersonalCard(HiveFirmTestCase):
    def test_ac3_experience_adds_the_working_periods(self):
        periods = pf.working_periods([
            {"period": "2024-01-10", "is_working": 1}, {"period": "2024-06-01", "is_working": 1},
            {"period": "2025-01-09", "is_working": 0}, {"period": "2025-03-01", "is_working": 1},
        ], date(2026, 2, 28))
        self.assertEqual(periods, [(date(2024, 1, 10), date(2025, 1, 9)), (date(2025, 3, 1), date(2026, 2, 28))])
        # 1 year + 1 year = 2 years; 3 y 11 m 25 d before the hire + 2 y + 10 d = 5 y 12 m 5 d = 6 y 0 m 5 d
        self.assertEqual(pf.add_experience(0, 0, 0, periods), (2, 0, 0))
        self.assertEqual(pf.add_experience(3, 11, 25, periods + [(date(2026, 3, 1), date(2026, 3, 10))]), (6, 0, 5))

    def test_ac3_the_card_fields_are_checked(self):
        from beeone_app.tests.factories.payroll import make_individual

        for values in ({"prior_experience_months": 12}, {"prior_experience_days": 31},
                       {"education": [{"level": "bachelor", "institution": "КНУ", "graduation_year": 1800}]},
                       {"last_dismissal_date": "2999-01-01"}):
            with self.assertRaises(frappe.ValidationError):
                make_individual(**values)

    def test_ac3_the_card_is_printed_from_the_individual_and_the_hr_records(self):
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_business_unit, make_beeone_settings, make_organization
        from beeone_app.tests.factories.payroll import (
            make_employee,
            make_individual,
            make_individual_document,
            make_position,
            make_work_schedule,
        )

        make_beeone_settings(accounting_start_date="2025-01-01", use_payroll=1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        org = make_organization()
        person = make_individual(
            last_name="Коваленко", first_name="Марія", middle_name="Іванівна", gender="female", birth_date="1990-04-12",
            birth_place="м. Полтава", citizenship="Україна", marital_status="married", foreign_languages="англійська",
            registration_address="м. Київ, вул. Реєстраційна, 3", last_workplace="ТОВ «Попередня»",
            last_position="економіст", last_dismissal_date="2025-01-31", last_dismissal_reason="ст. 38 КЗпП",
            prior_experience_years=6, prior_experience_months=4, prior_experience_days=10,
            military_status="liable", military_rank="солдат", tck="Шевченківський РТЦК та СП",
            documents=[make_individual_document(issued_by="Полтавський РВ", issued_date="2010-05-05")],
            education=[{"level": "master", "institution": "Полтавський університет", "diploma": "ПВ 123456",
                        "graduation_year": 2012, "specialty": "Фінанси", "qualification": "магістр фінансів",
                        "study_form": "full_time"}],
            family=[{"relation": "husband", "full_name": "Коваленко Петро Олегович", "birth_year": 1988},
                    {"relation": "son", "full_name": "Коваленко Андрій Петрович", "birth_year": 2015}],
        )
        employee = make_employee(organization=org.name, individual=person.name, employee_number="0042")
        office = make_business_unit(unit_type="department").name
        tag = make_tag()
        clerk = make_position(title=f"Бухгалтер {tag}", kp_code="3433").name
        chief = make_position(title=f"Головний бухгалтер {tag}", kp_code="1231").name
        schedule = make_work_schedule().name
        orders = []
        for kind, day, position in (("hire", "2025-02-03", clerk), ("transfer", "2026-01-12", chief)):
            doc = frappe.get_doc({"doctype": "Hire Transfer Dismissal", "organization": org.name, "operation_kind": kind,
                                  "posting_date": day, "employees": [{
                                      "employee": employee.name, "effective_date": day, "employment_type": "main",
                                      "department": office, "position": position, "work_schedule": schedule}]})
            doc.insert(ignore_permissions=True)
            doc.submit()
            orders.append(doc.name)

        with mock.patch.object(pf, "nowdate", return_value="2026-02-02"):
            html = _text(frappe.get_print("Employee", employee.name, "employee_personal_card"))
        title = lambda name: frappe.db.get_value("Position", name, "title")
        for text in ("Типова форма № П-2", "ОСОБОВА КАРТКА ПРАЦІВНИКА", "02.02.2026", "0042", person.tax_id,
                     "Основне місце роботи", "Коваленко", "Марія", "Іванівна", "12.04.1990", "м. Полтава", "Україна",
                     "магістр", "Полтавський університет", "ПВ 123456", "2012", "Фінанси", "денна", "англійська",
                     "ТОВ «Попередня»", "економіст", "31.01.2025", "ст. 38 КЗпП", "заміжня", "дітей: 1",
                     "Коваленко Андрій Петрович", "2015", "чоловік", "м. Київ, вул. Реєстраційна, 3",
                     "Полтавський РВ", "05.05.2010", "військовозобов'язаний", "солдат", "Шевченківський РТЦК та СП",
                     "03.02.2025", title(clerk), "3433", "12.01.2026", title(chief), "1231",
                     f"наказ № {orders[0]}-к", f"наказ № {orders[1]}-к"):
            self.assertIn(text, html)
        # 6 y 4 m 10 d before the hire + 03.02.2025..02.02.2026 (1 year) on the print date
        self.assertIn("загальний 7 років 4 місяців 10 днів", html)
