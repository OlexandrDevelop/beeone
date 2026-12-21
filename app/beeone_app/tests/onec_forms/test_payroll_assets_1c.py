# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3068: print forms of the HR, payroll, fixed assets and low-value items (МШП) documents as in 1C UTP 1.2.76.1
(docs/компанія/друковані-форми-1с.md). Each form prints a demo document without an error and the HTML holds the
texts of the 1C template with the values of the document."""

import frappe

from beeone_app.onec_forms import build, onec_form
from beeone_app.onec_forms.common import template
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import enable_options, make_business_unit, make_organization
from beeone_app.tests.factories.payroll import (
    make_employee,
    make_employee_history,
    make_individual,
    make_planned_earnings,
    make_position,
    make_work_schedule,
)


class PrintCase(BeeOneTestCase):
    def areas_exist(self, doc, form):
        name, parts, _page = build(doc, form)
        tpl = template(name)
        for part in parts:
            if part[0] != "\f":
                self.assertIn(part[0], tpl.areas, f"{form}: {part[0]}")
        return parts

    def html(self, doc, form):
        self.areas_exist(doc, form)
        return onec_form(doc, form)


class TestHrOrders(PrintCase):
    def _hr(self, kind, **row):
        enable_options("use_payroll")
        org = make_organization()
        individual = make_individual(last_name="Шевченко", first_name="Тарас", middle_name="Григорович")
        employee = make_employee(individual=individual.name, organization=org.name, employee_number="0042")
        department = make_business_unit(unit_type="department", organization=org.name, title="Відділ збуту")
        position = make_position(title="Менеджер з продажу")
        schedule = make_work_schedule()
        if kind != "hire":  # переведення й звільнення: працівник уже працює у «Відділі закупівель»
            old_department = make_business_unit(unit_type="department", organization=org.name, title="Відділ закупівель")
            old_position = make_position(title="Закупівельник")
            make_employee_history(employee=employee.name, period="2026-01-01", department=old_department.name,
                position=old_position.name, work_schedule=schedule.name)
            make_planned_earnings(employee=employee.name, period="2026-01-01", amount=10000)
        values = {"employee": employee.name, "effective_date": "2026-12-01", "department": department.name,
            "position": position.name, "employment_type": "main", "salary_amount": 12345.67,
            "work_schedule": schedule.name}
        values.update(row)
        doc = frappe.get_doc({"doctype": "Hire Transfer Dismissal", "operation_kind": kind, "organization": org.name,
            "posting_date": "2026-12-01", "employees": [values]})
        doc.insert(ignore_permissions=True)
        return doc

    def test_p1_2008(self):
        doc = self._hr("hire")
        html = self.html(doc, "hire_p1_2008")
        self.assertIn("Типова форма N П-1", html)
        self.assertIn("Шевченко Тарас Григорович", html)
        self.assertIn("0042", html)
        self.assertIn("Відділ збуту", html)
        self.assertIn("Менеджер з продажу", html)
        parts = dict(build(doc, "hire_p1_2008")[1])["Форма"]
        # оклад 12 345,67: гривні в 6 клітинках (1С РазложитьЧислоВСтроку), копійки в 2
        self.assertEqual([parts[f"Гривны{i}"] for i in range(1, 7)], [" ", "1", "2", "3", "4", "5"])
        self.assertEqual([parts["Копейки1"], parts["Копейки2"]], ["6", "7"])

    def test_p1_1995(self):
        doc = self._hr("hire")
        html = self.html(doc, "hire_p1_1995")
        self.assertIn("Без строку випробування", html)
        self.assertIn("безстроковий", html)
        self.assertIn("Шевченко Тарас Григорович", html)

    def test_p5_1995(self):
        doc = self._hr("transfer")
        html = self.html(doc, "transfer_p5_1995")
        self.assertIn("Шевченко Тарас Григорович", html)
        self.assertIn("Відділ збуту", html)
        parts = dict(build(doc, "transfer_p5_1995")[1])["Форма"]
        self.assertEqual(parts["ПрежнееПодразделение"], "Відділ закупівель")
        self.assertEqual(parts["ПрежняяДолжность"], "Закупівельник")
        self.assertEqual(parts["ПрежнийОкладТарифнаяСтавка"], 10000)
        self.assertEqual(parts["ОкладТарифнаяСтавка"], 12345.67)
        self.assertIn("Відділ закупівель", html)

    def test_p4_2008(self):
        doc = self._hr("dismissal", dismissal_reason="за угодою сторін", severance_amount=1500.5)
        html = self.html(doc, "dismissal_p4_2008")
        self.assertIn("про припинення трудового договору", html)
        self.assertIn("за угодою сторін", html)
        self.assertIn("Шевченко Тарас Григорович", html)

    def test_p8_1995(self):
        doc = self._hr("dismissal", dismissal_reason="за угодою сторін")
        html = self.html(doc, "dismissal_p8_1995")
        self.assertIn("за угодою сторін", html)
        self.assertIn("Шевченко Тарас Григорович", html)
