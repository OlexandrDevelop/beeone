# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3068: print forms of the HR, payroll, fixed assets and low-value items (МШП) documents as in 1C UTP 1.2.76.1
(docs/компанія/друковані-форми-1с.md). Each form prints a demo document without an error and the HTML holds the
texts of the 1C template with the values of the document."""

import frappe

from beeone_app.onec_forms import build, onec_form
from beeone_app.onec_forms.common import template
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.company import enable_options, make_business_unit, make_organization
from beeone_app.tests.factories.payroll import (
    make_earning_deduction_kind,
    make_employee,
    make_employee_history,
    make_individual,
    make_planned_earnings,
    make_position,
    make_work_schedule,
    make_working_employee,
)


def nb(text):
    """Number as the 1C format prints it: thousands are separated by a no-break space."""
    return text.replace(" ", "\u00a0")


class PrintCase(BeeOneTestCase):
    def areas_exist(self, doc, form):
        name, parts, _page = build(doc, form)
        tpl = template(name)
        for part in parts:
            if part[0] not in ("\f", "\\j"):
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
        tag = make_tag(4)
        department = make_business_unit(unit_type="department", organization=org.name, title=f"Відділ збуту {tag}")
        position = make_position(title=f"Менеджер з продажу {tag}")
        schedule = make_work_schedule()
        if kind != "hire":  # переведення й звільнення: працівник уже працює у «Відділі закупівель»
            old_department = make_business_unit(unit_type="department", organization=org.name, title=f"Відділ закупівель {tag}")
            old_position = make_position(title=f"Закупівельник {tag}")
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
        self.assertTrue(parts["ПрежнееПодразделение"].startswith("Відділ закупівель"))
        self.assertTrue(parts["ПрежняяДолжность"].startswith("Закупівельник"))
        self.assertEqual(parts["ПрежнийОкладТарифнаяСтавка"], 10000)
        self.assertEqual(parts["ОкладТарифнаяСтавка"], 12345.67)
        self.assertIn("Відділ закупівель", html)

    def test_p4_2008(self):
        doc = self._hr("dismissal", dismissal_reason="за угодою сторін", severance_amount=1500.5)
        html = self.html(doc, "dismissal_p4_2008")
        self.assertIn("про припинення трудового договору", html)
        self.assertIn("за угодою сторін", html)
        self.assertIn("Шевченко Тарас Григорович", html)

    def test_p4_template_area_bounds_are_normalised(self):
        # the dump of «П4_от_05_12_2008» stores the area «Форма» as rows 42…0; the reader swaps them
        area = template("p4_2008.xml").areas["Форма"]
        self.assertEqual((area.top, area.bottom), (0, 42))

    def test_salary_is_hidden_without_the_right_to_see_rates(self):
        from unittest import mock

        doc = self._hr("hire")
        with mock.patch("beeone_app.onec_forms.payroll._can_see_rates", return_value=False):
            params = dict(build(doc, "hire_p1_2008")[1])["Форма"]
        self.assertEqual([params[f"Гривны{i}"] for i in range(1, 7)], [" "] * 5 + ["0"])

    def test_p8_1995(self):
        doc = self._hr("dismissal", dismissal_reason="за угодою сторін")
        html = self.html(doc, "dismissal_p8_1995")
        self.assertIn("за угодою сторін", html)
        self.assertIn("Шевченко Тарас Григорович", html)


class TestVacationForms(PrintCase):
    def _vacation(self, kind="annual_main", date_from="2026-12-14", date_to="2026-12-27"):
        enable_options("use_payroll")
        org = make_organization()
        individual = make_individual(last_name="Коваль", first_name="Ірина", middle_name="Олегівна", gender="female")
        employee = make_employee(individual=individual.name, organization=org.name, employee_number="0107")
        department = make_business_unit(unit_type="department", organization=org.name, title="Відділ кадрів")
        position = make_position(title="Інспектор")
        make_employee_history(employee=employee.name, period="2026-01-01", department=department.name,
            position=position.name, work_schedule=make_work_schedule().name)
        make_planned_earnings(employee=employee.name, period="2026-01-01", amount=15000)
        doc = frappe.get_doc({"doctype": "Vacation", "organization": org.name, "employee": employee.name,
            "vacation_kind": kind, "posting_date": "2026-12-10", "date_from": date_from, "date_to": date_to, "days": 14})
        doc.insert(ignore_permissions=True)
        return doc

    def test_p3_2008(self):
        doc = self._vacation()
        html = self.html(doc, "vacation_p3_2008")
        self.assertIn("Коваль Ірина Олегівна", html)
        self.assertIn("щорічна основна", html)
        self.assertIn("Відділ кадрів", html)
        params = dict(build(doc, "vacation_p3_2008")[1])["Форма"]
        # 14.12–27.12.2026: 14 календарних днів, свято 25.12 (ст. 73 КЗпП) всередині меж — у воєнний стан не виключається
        self.assertEqual([params["Продолжительность1"], params["Продолжительность2"]], ["1", "4"])

    def test_average(self):
        doc = self._vacation()
        for month, earnings, days in (("2026-10-01", 15000, 31), ("2026-11-01", 15000, 30)):
            doc.append("earnings", {"month": month, "earnings": earnings, "days": days, "counted": earnings})
        doc.period_from, doc.period_to, doc.average_daily, doc.amount = "2026-10-01", "2026-11-30", 491.80, 6885.2
        html = self.html(doc, "vacation_average")
        self.assertIn("Розрахунок середнього заробітку", html)
        self.assertIn("Жовтень", html)
        self.assertIn("Листопад", html)
        self.assertIn("Заробітна плата", html)
        self.assertIn(nb("30 000,00"), html)  # підсумок доходу за 2 місяці
        self.assertIn("61", html)  # календарні дні: 31 + 30
        self.assertIn(nb("491,80"), html)
        self.assertIn(nb("6 885,20"), html)  # нарахування за відпустку
        self.assertIn("Середньоденна (по календарних):", html)
        self.assertEqual(html.count("<table"), 3)  # шапка, таблиця розрахунку (joined), решта областей

    def test_p6_1995(self):
        doc = self._vacation(kind="annual_additional")
        html = self.html(doc, "vacation_p6_1995")
        self.assertIn("Коваль Ірина Олегівна", html)
        params = dict(build(doc, "vacation_p6_1995")[1])["Форма"]
        self.assertEqual(params["Продолжительность"], 0)
        self.assertEqual(params["ПродолжительностьДоп"], 14)
        self.assertEqual(params["Оклад"], 15000)


class TestPayrollForms(PrintCase):
    def _accrual(self):
        from beeone_app.tests.factories.payroll import add_accrual_row, make_payroll_accrual

        enable_options("use_payroll")
        org = make_organization()
        individual = make_individual(last_name="Мельник", first_name="Олег", middle_name="Іванович")
        employee = make_working_employee(individual=individual.name, organization=org.name, employee_number="0201")
        tax = lambda code: frappe.db.get_value("Tax Kind", {"code": code})
        deduction = dict(is_taxable=0, in_ssc_base=0)
        salary = make_earning_deduction_kind(calc_method="salary")
        pit = make_earning_deduction_kind(earning_class="deduction", calc_method="pit", tax=tax("pit"),
            rates=[{"valid_from": "2026-01-01", "rate_percent": 18}], **deduction)
        levy = make_earning_deduction_kind(earning_class="deduction", calc_method="military_levy", tax=tax("military_levy"),
            rates=[{"valid_from": "2026-01-01", "rate_percent": 5}], **deduction)
        ssc = make_earning_deduction_kind(earning_class="employer_contribution", calc_method="ssc", tax=tax("ssc"),
            rates=[{"valid_from": "2026-01-01", "rate_percent": 22}], **deduction)
        alimony = make_earning_deduction_kind(earning_class="deduction", calc_method="fixed", title="Аліменти", **deduction)
        doc = make_payroll_accrual(organization=org.name)
        add_accrual_row(doc, employee.name, salary.name, 10000)
        doc.append("contributions", {"employee": employee.name, "earning_kind": ssc.name, "base_amount": 10000, "rate_percent": 22,
            "amount": 2200, "department": doc.accruals[0].department, "business_line": doc.accruals[0].business_line,
            "income_expense_item": doc.accruals[0].income_expense_item})
        doc.append("deductions", {"employee": employee.name, "earning_kind": alimony.name, "base_amount": 10000, "rate_percent": 10, "amount": 1000})
        doc.append("deductions", {"employee": employee.name, "earning_kind": pit.name, "base_amount": 10000, "rate_percent": 18, "amount": 1800})
        doc.append("deductions", {"employee": employee.name, "earning_kind": levy.name, "base_amount": 10000, "rate_percent": 5, "amount": 500})
        return doc

    def test_pdfo(self):
        doc = self._accrual()
        html = self.html(doc, "accrual_pdfo")
        self.assertIn(nb("1 800,00"), html)
        self.assertNotIn("500,00", html)
        self.assertIn("Мельник Олег Іванович", html)
        self.assertIn("березень 2026", html)

    def test_vz(self):
        doc = self._accrual()
        html = self.html(doc, "accrual_vz")
        self.assertIn("500,00", html)
        self.assertIn("Мельник Олег Іванович", html)

    # -------------------------------------------------- Payroll Statement
    def _statement(self, **values):
        from beeone_app.tests.factories.payroll import add_statement_row, make_payroll_statement

        enable_options("use_payroll")
        org = make_organization()
        doc = make_payroll_statement(organization=org.name, **values)
        for last, number, amount in (("Бондар", "0301", 12000.5), ("Лисенко", "0302", 8000)):
            employee = make_employee(organization=org.name, employee_number=number,
                individual=make_individual(last_name=last, first_name="Андрій", middle_name="Петрович").name)
            add_statement_row(doc, employee.name, amount, paid=amount)
        doc.save(ignore_permissions=True)
        return doc

    def test_statement_forms(self):
        doc = self._statement()
        for form in ("statement", "statement_cash", "statement_old", "statement_cash_old"):
            with self.subTest(form=form):
                html = self.html(doc, form)
                self.assertIn("Бондар Андрій Петрович", html)
                self.assertIn("Лисенко Андрій Петрович", html)
                self.assertIn(nb("12 000,50"), html)
                self.assertIn(nb("20 000,50"), html)  # підсумок «Разом на аркуші»
                self.assertIn("двадцять тисяч гривень 50 копійок".capitalize(), html)

    def test_statement_bank_forms_take_card_rows(self):
        from beeone_app.tests.factories.company import make_bank_account
        from beeone_app.tests.factories.payroll import add_statement_row, make_payroll_statement

        enable_options("use_payroll")
        org = make_organization()
        doc = make_payroll_statement(organization=org.name, payout_method="card", cash_account_type="Bank Account",
            cash_account=make_bank_account(owner=org.name).name)
        from beeone_app.tests.factories.company import make_iban

        employee = make_employee(organization=org.name, employee_number="0310", payout_method="card",
            iban=make_iban("300001", 7),
            individual=make_individual(last_name="Гнатюк", first_name="Ірина", middle_name="Василівна").name)
        add_statement_row(doc, employee.name, 7000, paid=7000)
        doc.save(ignore_permissions=True)
        for form in ("statement_bank", "statement_bank_old"):
            with self.subTest(form=form):
                html = self.html(doc, form)
                self.assertIn("Гнатюк Ірина Василівна", html)
                self.assertIn(nb("7 000,00"), html)
        for form in ("statement_cash", "statement_cash_old"):
            with self.subTest(form=form):  # виплата на картку: у відомості «каса» рядків немає (1С: за способом виплати)
                self.assertNotIn("Гнатюк", self.html(doc, form))
        cash = self._statement()
        for form in ("statement_bank", "statement_bank_old"):
            with self.subTest(form=form):
                self.assertNotIn("Бондар", self.html(cash, form))

    def test_statement_taxes(self):
        from beeone_app.tests.factories.payroll import make_payroll_statement

        enable_options("use_payroll")
        accrual = self._accrual()
        accrual.save(ignore_permissions=True)
        self.assertEqual(frappe.db.count("Payroll Accrual Deduction", {"parent": accrual.name}), 3)
        doc = make_payroll_statement(organization=accrual.organization, statement_kind="contributions")
        doc.payroll_accrual = accrual.name  # the link is checked on save only; the form reads the accrual rows
        html = self.html(doc, "statement_taxes")
        self.assertIn("ПДФО", html)
        self.assertIn(nb("1 800,00"), html)  # ПДФО 18 % від 10 000,00
        self.assertIn(nb("2 200,00"), html)  # ЄСВ 22 % від 10 000,00
        self.assertIn(nb("500,00"), html)  # військовий збір 5 %
        self.assertEqual(html.count(nb("10 000,00")), 3)  # бази ПДФО, ВЗ, ЄСВ
        self.assertNotIn("Аліменти", html)  # 1С виводить лише податки й внески
        self.assertNotIn(nb("1 000,00"), html)
        with self.assertRaises(frappe.ValidationError):
            onec_form(doc, "statement")


DATE = "2026-03-15"


def _new(doctype, **values):
    return frappe.get_doc({"doctype": doctype, "posting_date": DATE, "posting_time": "10:00:00", **values}).insert(
        ignore_permissions=True)


class TestAssetForms(PrintCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.finance.data.management_accounts import ensure_management_accounts
        from beeone_app.tests.factories.company import make_currency
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

        if not frappe.db.get_single_value("BeeOne Settings", "accounting_currency"):
            frappe.db.set_single_value("BeeOne Settings", "accounting_currency", make_currency().name)
        if not frappe.db.get_single_value("BeeOne Settings", "accounting_start_date"):
            frappe.db.set_single_value("BeeOne Settings", "accounting_start_date", "2026-01-01")
        frappe.db.set_single_value("BeeOne Settings", "use_fixed_assets", 1)
        clear_settings_cache()
        ensure_management_accounts()
        self.org = make_organization(full_name="ТОВ «Основа»").name
        self.dep_a = make_business_unit(unit_type="department", organization=self.org, title="Цех 1").name
        self.dep_b = make_business_unit(unit_type="department", organization=self.org, title="Цех 2").name
        self.line = make_business_line().name
        self.expense = make_income_expense_item().name
        self.employee = make_working_employee(organization=self.org, employee_number="0555",
            individual=make_individual(last_name="Захарченко", first_name="Віктор", middle_name="Ігорович").name).name
        frappe.db.set_value("Employee", self.employee, "hire_date", "2026-01-01")  # the choice of a holder checks it

    def _acquire(self, title="Верстат токарний", inventory="ІН-001"):
        from beeone_app.tests.factories.assets import make_fixed_asset

        asset = make_fixed_asset(asset_group="machinery", title=title, inventory_number=inventory,
            serial_number="SN-77", manufacture_year=2020)
        row = {"asset": asset.name, "cost": 1000, "opening_depreciation": 100, "commissioning_date": DATE,
            "depreciation_method": "straight_line", "useful_life_months": 24, "liquidation_value": 10,
            "income_expense_item": self.expense, "business_line": self.line}
        doc = _new("Asset Acquisition", organization=self.org, operation_kind="from_investments",
            department=self.dep_a, responsible=self.employee, assets=[row])
        doc.submit()
        return doc, asset

    def test_oz1_acquisition(self):
        doc, asset = self._acquire()
        html = self.html(doc, "asset_acquisition_oz1")
        self.assertIn("Введення в експлуатацію", html)
        self.assertIn("Верстат токарний", html)
        self.assertIn("ІН-001", html)
        self.assertIn(nb("1 000,00"), html)
        params = dict(build(doc, "asset_acquisition_oz1")[1])["ОЗ1"]
        self.assertEqual((params["СчетДт"], params["СчетКт"]), ("104", "152"))  # Інструкція № 291: 104 «Машини», 152
        self.assertEqual(params["ПервоначальнаяСтоимость"], 1000)
        self.assertEqual(params["ПолучилФИО"], "Захарченко В. І.")

    def test_oz1_transfer(self):
        acq, asset = self._acquire()
        doc = _new("Asset Transfer", organization=self.org, department_to=self.dep_b, responsible_to=self.employee,
            assets=[{"asset": asset.name, "department_from": self.dep_a, "responsible_from": self.employee,
                "department_to": self.dep_b, "responsible_to": self.employee}])
        for form, accounting in (("asset_transfer_oz1_management", False), ("asset_transfer_oz1_accounting", True)):
            with self.subTest(form=form):
                html = self.html(doc, form)
                self.assertIn("Внутр. перемі", html)
                self.assertIn("Цех 1", html)
                self.assertIn("Цех 2", html)
                self.assertIn(nb("1 000,00"), html)  # первісна вартість з регістра «Майно»
                self.assertEqual("Управлінський облік" in html, not accounting)
        params = dict(build(doc, "asset_transfer_oz1_accounting")[1])["ОЗ1"]
        self.assertEqual((params["СчетДт"], params["СчетКт"], params["ПервоначальнаяСтоимость"]), ("104", "104", 1000))

    def test_oz3_disposal(self):
        acq, asset = self._acquire()
        doc = _new("Asset Disposal", organization=self.org, operation_kind="write_off", reason="Моральний знос",
            income_expense_item=self.expense, business_line=self.line,
            assets=[{"asset": asset.name, "department": self.dep_a, "cost": 1000, "depreciation_before": 100,
                "final_depreciation": 0, "residual_value": 900}])
        for form in ("asset_disposal_oz3_management", "asset_disposal_oz3_accounting"):
            with self.subTest(form=form):
                html = self.html(doc, form)
                self.assertIn("Списання", html)
                self.assertIn("Моральний знос", html)
                self.assertIn(nb("900,00"), html)  # залишкова вартість
                self.assertIn(nb("100,00"), html)  # знос
        params = dict(build(doc, "asset_disposal_oz3_accounting")[1])["ОЗ3"]
        # Інструкція № 291: Дт 976 «Списання необоротних активів», Кт 104; знос — 131
        self.assertEqual((params["СчетДт"], params["СчетКт"], params["КодСчетаИАналитикиПоАмортизации"]),
            ("976", "104", "131"))
        self.assertEqual((params["ОстаточнаяСтоимость"], params["Амортизация"]), (900, 100))

    def test_inventory_forms(self):
        acq, asset = self._acquire()
        missing = self._acquire("Прес гідравлічний", "ІН-002")[1]
        doc = _new("Asset Count", organization=self.org, department=self.dep_a, responsible=self.employee,
            commission_head=self.employee, basis="наказ № 5",
            assets=[{"asset": asset.name, "department": self.dep_a, "responsible": self.employee, "accounting_qty": 1,
                "actual_qty": 1, "residual_value": 900},
                {"asset": missing.name, "department": self.dep_a, "responsible": self.employee, "accounting_qty": 1,
                "actual_qty": 0, "residual_value": 900}])
        listing = self.html(doc, "asset_count_listing")
        self.assertIn("Верстат токарний", listing)
        self.assertIn(nb("2 000"), listing)  # за обліком: 2 × 1 000 (колонка без копійок)
        self.assertIn(nb("1 000"), listing)  # фактично: 1 засіб
        self.assertIn("2020", listing)
        self.assertIn("Захарченко В. І.", listing)
        totals = [p[1] for p in build(doc, "asset_count_listing")[1] if p[0] == "Итоги"][0]
        self.assertEqual((totals["КоличествоПорядковыхНомеровПрописью"], totals["КоличествоФактическоеПрописью"],
            totals["КоличествоПрописью"]), ("два", "один", "два"))
        self.assertIn("Одна тисяча гривень", totals["СтоимостьФактическаяПрописью"])
        foot = [p for p in build(doc, "asset_count_reconciliation")[1] if p[0] == "ПодвалТаблицы"][0][1]
        # нестача: 1 засіб на 1 000,00, надлишку немає
        self.assertEqual((foot["ИтогНедостачаКоличество"], foot["ИтогНедостачаСтоимость"], foot["ИтогИзлишекКоличество"]),
            (1, 1000, 0))
        self.assertIn(nb("1 000"), self.html(doc, "asset_count_reconciliation"))
        self.assertIn("Захарченко", self.html(doc, "asset_count_reconciliation_old"))
        self.assertIn("наказ № 5", self.html(doc, "asset_count_order"))
        for form in ("asset_count_oz9_management", "asset_count_oz9_accounting"):
            self.assertIn("Верстат токарний", self.html(doc, form))

    def test_oz2_modernization(self):
        acq, asset = self._acquire()
        doc = _new("Asset Modernization", organization=self.org, asset=asset.name, amount=300)
        for form in ("asset_modernization_oz2_management", "asset_modernization_oz2_accounting"):
            with self.subTest(form=form):
                html = self.html(doc, form)
                self.assertIn("Верстат токарний", html)
                self.assertIn(nb("300,00"), html)
        params = dict(build(doc, "asset_modernization_oz2_accounting")[1])["ОЗ2"]
        self.assertEqual((params["СчетДт"], params["СуммаМодернизацииИРемонта"]), ("104", 300))

    # -------------------------------------------------- МШП
    def _issue(self, posted=True):
        from beeone_app.tests.factories.assets import make_special_wear_issue
        from beeone_app.tests.factories.products import make_item

        enable_options("use_payroll")
        from beeone_app.tests.factories.ledger import make_ledger_account_mapping

        item = make_item(item_name="Рукавиці робочі", full_name="Рукавиці робочі брезентові")
        make_ledger_account_mapping(account_purpose="stock", organization=self.org, object_type="Item", object=item.name,
            account="221")  # МШП на рахунку 22 (221)
        doc = make_special_wear_issue(organization=self.org, warehouse=make_business_unit(unit_type="warehouse", organization=self.org).name,
            employee=self.employee, department=self.dep_a, useful_life_months=6, posting_date=DATE, items=[
            {"item": item.name, "quantity": 4}])
        if posted:  # як після проведення: вартість рядка обчислює проведення (А1)
            doc.items[0].cost = 480
            doc.docstatus = 1
        return doc

    def test_msh2_msh7_m11_issue(self):
        doc = self._issue()
        for form, text in (("special_wear_issue_msh2", "Рукавиці робочі брезентові"),
                ("special_wear_issue_msh7", "Рукавиці робочі брезентові"), ("special_wear_issue_m11", "Рукавиці робочі брезентові")):
            with self.subTest(form=form):
                html = self.html(doc, form)
                self.assertIn(text, html)
                self.assertIn("Захарченко", html)
        m11 = onec_form(doc, "special_wear_issue_m11")
        self.assertIn(nb("480,00"), m11)  # вартість (проведений документ)
        self.assertIn(nb("120,00"), m11)  # ціна = 480 / 4
        self.assertIn("Чотириста вісімдесят гривень".lower(), m11.lower())
        draft = self._issue(posted=False)
        self.assertNotIn("480,00", onec_form(draft, "special_wear_issue_m11"))  # чернетка — без вартості, як у 1С

    def test_oz1_issue_is_empty_like_1c(self):
        doc = self._issue()
        self.assertEqual([p[0] for p in build(doc, "special_wear_issue_oz1")[1]], ["НетДанных"])
        self.assertIn("У документі немає необоротних активів", self.html(doc, "special_wear_issue_oz1"))

    def test_msh8_m11_msh7_writeoff(self):
        from beeone_app.tests.factories.products import make_item

        item = make_item(item_name="Каска захисна", full_name="Каска захисна будівельна")
        doc = _new("Special Wear Writeoff", organization=self.org, employee=self.employee, department=self.dep_a,
            reason="Зношення", business_line=self.line, items=[{"item": item.name, "quantity": 2}])
        doc.append("allocations", {"issue_line": "ПЕ-1#1", "item": item.name, "quantity": 2, "cost": 300})
        doc.docstatus = 1
        for form in ("special_wear_writeoff_msh8", "special_wear_writeoff_msh7", "special_wear_writeoff_m11"):
            with self.subTest(form=form):
                html = self.html(doc, form)
                self.assertIn("Каска захисна будівельна", html)
        self.assertIn(nb("300,00"), onec_form(doc, "special_wear_writeoff_msh8"))
        self.assertIn(nb("150,00"), onec_form(doc, "special_wear_writeoff_msh8"))  # ціна = 300 / 2
        self.assertEqual([p[0] for p in build(doc, "special_wear_writeoff_oz3")[1]], ["НетДанных"])


# doctype -> the print forms of 1C UTP 1.2.76.1 in the menu «Друк» (name of the form + « (1С)»), the first is the main one
MENU = {
    "Hire Transfer Dismissal": ["Форма П-1 (1С)", "Форма П-1 (від 09.10.1995) (1С)", "Форма П-5 (від 09.10.1995) (1С)",
        "Форма П-4 (1С)", "Форма П-8 (від 09.10.1995) (1С)"],
    "Vacation": ["Форма П3 (1С)", "Форма П6 (від 09.10.1995) (1С)", "Розрахунок середньої (1С)"],
    "Payroll Accrual": ["ПДФО (1С)", "Військовий збір (1С)"],
    "Timesheet": ["Форма П-5 (1С)"],
    "Payroll Statement": ["Ведомость (1С)", "Відомість (каса) (1С)", "Відомість (банк) (1С)", "Відомість, стара версія (1С)",
        "Відомість (каса), стара версія (1С)", "Відомість (банк), стара версія (1С)", "Податки та внески (1С)"],
    "Asset Acquisition": ["Форма ОЗ-1 (1С)"],
    "Asset Transfer": ["Форма ОЗ-1 (упр. облік) (1С)", "Форма ОЗ-1 (бух. облік) (1С)"],
    "Asset Disposal": ["Форма ОЗ-3(упр. облік) (1С)", "Форма ОЗ-3(бух. облік) (1С)"],
    "Asset Modernization": ["Форма ОЗ-2(упр. облік) (1С)", "Форма ОЗ-2(бух. облік) (1С)"],
    "Asset Count": ["Інвентаризаційний опис (1С)", "Звіряльна відомість (1С)", "(застар.) Порівнювальна відомість (1С)",
        "Наказ (1С)", "Форма ОЗ-9(упр. облік) (1С)", "Форма ОЗ-9(бух. облік) (1С)"],
    "Special Wear Issue": ["Відомість МШ-2 (1С)", "Відомість МШ-7 (Передача спецодягу) (1С)",
        "Накладная M-11 (Передача спецодягу) (1С)", "Форма ОЗ-1 (Передача спецодягу) (1С)"],
    "Special Wear Writeoff": ["Відомість МШ-8 (1С)", "Відомість МШ-7 (Списання спецодягу) (1С)",
        "Накладная M-11 (Списання спецодягу) (1С)", "Форма ОЗ-3 (Списання спецодягу) (1С)"],
}
# forms of BeeOne with a counterpart in 1C are replaced by the forms above (T-3064 rule: the menu of a document that exists
# in UTP holds its 1C forms)
DISABLED = ["hire_order", "transfer_order", "dismissal_order", "vacation_order", "payroll_sheet_print",
    "payroll_summary_print", "payroll_statement_print", "payroll_bank_list", "special_wear_issue_sheet",
    "special_wear_writeoff_act", "asset_modernization_act", "timesheet_print", "average_earnings_calc"]


class TestMenu(BeeOneTestCase):
    def test_menu_has_the_forms_of_1c_and_the_main_one_first(self):
        from beeone_app.company.printing import list_formats, main_format

        for doctype, names in MENU.items():
            with self.subTest(doctype=doctype):
                formats = list_formats(doctype)
                for name in names:
                    self.assertIn(name, formats)
                    self.assertEqual(frappe.db.get_value("Print Format", name, "doc_type"), doctype)
                self.assertEqual(main_format(doctype), names[0])
                self.assertEqual(formats[0], names[0])
                self.assertEqual(frappe.get_meta(doctype).default_print_format, names[0])

    def test_forms_of_beeone_without_1c_counterpart_are_off(self):
        for name in DISABLED:
            with self.subTest(form=name):
                self.assertEqual(frappe.db.get_value("Print Format", name, "disabled"), 1)

    def test_forms_without_counterpart_in_utp_stay(self):
        # the timesheet П-5 is a report of 1C (ТиповаяФормаП5, not in the dump), the rest has no 1C document
        for name in ("special_wear_return_act", "asset_revaluation_act"):
            self.assertEqual(frappe.db.get_value("Print Format", name, "disabled"), 0, name)

    def test_main_form_of_hire_transfer_dismissal_follows_the_kind(self):
        from beeone_app.company.printing import render

        for kind, text in (("hire", "Типова форма N П-1"), ("transfer", "П-5"), ("dismissal", "про припинення трудового")):
            with self.subTest(kind=kind):
                doc = TestHrOrders("test_p1_2008")._hr(kind, **({"dismissal_reason": "за угодою сторін"} if kind == "dismissal" else {}))
                html = render(doc, "Форма П-1 (1С)")
                self.assertIn(text, html)


class TestTimesheetP5(PrintCase):
    def test_timesheet_p5(self):
        enable_options("use_payroll", "use_time_tracking")
        org = make_organization()
        department = make_business_unit(unit_type="department", organization=org.name)
        position = make_position(title="Бухгалтер")
        employee = make_employee(organization=org.name, employee_number="0777", hire_date="2026-01-01", position=position.name,
            individual=make_individual(last_name="Савчук", first_name="Марія", middle_name="Іванівна", gender="female").name)
        make_employee_history(employee=employee.name, period="2026-01-01", department=department.name,
            work_schedule=make_work_schedule().name, position=position.name)
        make_planned_earnings(employee=employee.name, period="2026-01-01", amount=15000)
        sheet = frappe.get_doc({"doctype": "Timesheet", "organization": org.name, "department": department.name,
            "period_month": "2026-03-01", "posting_date": "2026-03-31", "days": []})
        for day in (2, 3, 4):
            sheet.append("days", {"employee": employee.name, "work_date": f"2026-03-{day:02d}", "mark": "worked", "hours": 8})
        sheet.append("days", {"employee": employee.name, "work_date": "2026-03-05", "mark": "worked", "hours": 10,
            "overtime_hours": 2, "night_hours": 1})
        sheet.append("days", {"employee": employee.name, "work_date": "2026-03-16", "mark": "vacation", "hours": 0})
        sheet.append("days", {"employee": employee.name, "work_date": "2026-03-17", "mark": "vacation", "hours": 0})
        sheet.append("days", {"employee": employee.name, "work_date": "2026-03-18", "mark": "sick", "hours": 0})
        sheet.insert(ignore_permissions=True)
        html = self.html(sheet, "timesheet_p5")
        self.assertIn("Табель", html)
        self.assertIn("Савчук", html)
        row = dict(build(sheet, "timesheet_p5")[1])["Строка"]
        self.assertEqual(row["Пол"], "ж")
        self.assertEqual(row["ФИО"], "Савчук М. І.")
        self.assertEqual((row["Символ2"], row["ДополнительноеЗначение2"]), ("Я", "8"))
        self.assertEqual((row["Символ5"], row["ДополнительноеЗначение5"]), ("Я/НУ/РН", "8/2/1"))
        self.assertEqual((row["Символ16"], row["Символ18"]), ("В", "ТН"))
        # 4 робочі дні, 8 + 8 + 8 + 10 = 34 год, надурочні 2, нічні 1; відпустка 2 дні (графа 1), хвороба 1 (графа 10)
        self.assertEqual((row["ДниЗаМесяц"], row["ЧасыЗаМесяц"], row["Сверхурочные"], row["Ночные"]), (4, 34, 2, 1))
        self.assertEqual((row["НеявкиДни1"], row["НеявкиДни10"], row["НеявкиВсегоДни"]), (2, 1, 3))
        totals = dict(build(sheet, "timesheet_p5")[1])["Итоги"]
        self.assertEqual((totals["ДниЗаМесяцВсего"], totals["ЧасыЗаМесяцВсего"]), (4, 34))
        self.assertEqual(row["Оклад"], 15000)


class TestJoinedColumns(BeeOneTestCase):
    def test_render_joined_repeats_the_kind_column_and_merges_the_header(self):
        from beeone_app.core import mxl

        tpl = template("serednia.xml")
        kinds = ("Оклад", "Премія", "Надбавка")
        header = [(0, 1, {})] + [(2, 2, {"ВидРасчета": k}) for k in kinds] + [(3, 7, {})]
        row = [(0, 1, {"Год": "2026", "Месяц": "Жовтень"})] + [(2, 2, {"Результат": v}) for v in (100, 200, 300)] + [
            (3, 8, {"КалендарныеДни": 31})]
        html = mxl.render_joined(tpl, [(15, 16, header, {15}), (17, 17, row, set())])
        for kind in kinds:
            self.assertIn(kind, html)
        self.assertEqual(html.count('colspan="3"'), 2)  # «Дохід» над трьома колонками + «Відпрацьовано» (3 колонки макета)
        self.assertEqual(html.count("<col "), 2 + 3 + 6)  # Начало + 3 × ВидРасчета + Конец (найширша область)
        for value in ("100", "200", "300"):
            self.assertIn(value, html)
        # the plain renderer is unchanged: the whole row, one cell per column of the template
        single = mxl.render_fragment(tpl, [("СтрокаСреднего", {"Год": "2026"})])
        self.assertEqual(single.count("<col "), 9)
