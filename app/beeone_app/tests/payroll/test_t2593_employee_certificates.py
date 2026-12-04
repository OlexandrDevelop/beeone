"""T-2593 source contract: docs/зарплата/довідки-працівникам.md.

AC1 the income certificate printed from the employee card for the chosen period matches the register
«Нарахування і утримання»; AC2 the certificate of employment takes the position and the hire date from the HR
records; AC3 the signatures and the requisites come from the responsible persons of the organization on the
certificate date. The prints are the real ones (frappe.get_print of the standard print formats).
"""

import os
import re

import frappe
from frappe.utils import flt

from beeone_app.payroll import certificates as c
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag


def _money(value):
    return f"{flt(value):,.2f}".replace(",", " ").replace(".", ",")


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


class TestEmployeeCertificates(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_business_unit, make_organization
        from beeone_app.tests.factories.payroll import (
            make_earning_deduction_kind,
            make_employee,
            make_employee_history,
            make_individual,
            make_position,
        )

        self.org = make_organization(legal_address="м. Київ, вул. Довідкова, 7", phone="+380441234567")
        self.person = make_individual(last_name="Гончаренко", first_name="Олена", middle_name="Петрівна", gender="female")
        self.employee = make_employee(organization=self.org.name, individual=self.person.name).name
        self.other = make_employee(organization=self.org.name).name
        self.department = make_business_unit(unit_type="department").name
        tag = make_tag()
        self.clerk = make_position(title=f"Бухгалтер {tag}")
        self.economist = make_position(title=f"Економіст {tag}")
        # hired 03.02.2025 as a clerk, transferred 12.01.2026 as an economist
        make_employee_history(employee=self.employee, period="2025-02-03", position=self.clerk.name, department=self.department)
        make_employee_history(employee=self.employee, period="2026-01-12", position=self.economist.name,
                              department=self.department)
        make_employee_history(employee=self.other, period="2025-01-01", position=self.clerk.name)
        tax = lambda code: frappe.db.get_value("Tax Kind", {"code": code})
        deduction = dict(is_taxable=0, in_ssc_base=0)
        self.salary = make_earning_deduction_kind(calc_method="salary").name
        self.bonus = make_earning_deduction_kind().name
        self.pit = make_earning_deduction_kind(earning_class="deduction", calc_method="pit", tax=tax("pit"),
                                               rates=[{"valid_from": "2026-01-01", "rate_percent": 18}], **deduction).name
        self.levy = make_earning_deduction_kind(earning_class="deduction", calc_method="military_levy",
                                                tax=tax("military_levy"),
                                                rates=[{"valid_from": "2026-01-01", "rate_percent": 5}], **deduction).name
        from beeone_app.tests.factories.counterparties import make_counterparty

        self.writ = make_earning_deduction_kind(earning_class="deduction", payee=make_counterparty().name, **deduction).name
        self.ssc = make_earning_deduction_kind(earning_class="employer_contribution", calc_method="ssc", tax=tax("ssc"),
                                               rates=[{"valid_from": "2026-01-01", "rate_percent": 22}], **deduction).name

    def _row(self, period, kind, amount, record_kind="accrued", employee=None):
        from beeone_app.tests.factories.payroll import make_payroll_register_row

        make_payroll_register_row(organization=self.org.name, employee=employee or self.employee, earning_kind=kind,
                                  amount=amount, record_kind=record_kind, pay_period=period, date=period)

    def _issue(self, kind, **values):
        result = c.issue_certificate(self.employee, kind, **values)
        return frappe.get_doc(c.DOCTYPE, result["name"]), result

    def _register(self, period, record_kind, kinds=None):
        """Σ of the register by an independent query: the figure the certificate must show."""
        filters = {"organization": self.org.name, "employee": self.employee, "pay_period": period,
                   "record_kind": record_kind}
        if kinds:
            filters["earning_kind"] = ["in", kinds]
        return flt(sum(frappe.get_all("Payroll Register", filters=filters, pluck="amount")), 2)

    # AC1
    def test_ac1_income_by_months_matches_the_register(self):
        self._row("2026-01-01", self.salary, 20000)
        self._row("2026-01-01", self.pit, 3600, "withheld")
        self._row("2026-01-01", self.levy, 1000, "withheld")
        self._row("2026-01-01", self.ssc, 4400, "employer_contribution")
        self._row("2026-02-01", self.salary, 20000)
        self._row("2026-02-01", self.bonus, 5000.55)
        self._row("2026-02-01", self.pit, 4500.10, "withheld")
        self._row("2026-02-01", self.levy, 1250.03, "withheld")
        self._row("2026-02-01", self.writ, 2000, "withheld")
        # outside the period, the other employee: not in the certificate
        self._row("2025-12-01", self.salary, 77777)
        self._row("2026-02-01", self.salary, 88888, employee=self.other)

        doc, result = self._issue("income", certificate_date="2026-03-10", variant="other",
                                  period_from="2025-12-15", period_to="2026-02-20")
        self.assertEqual(result["print_format"], c.INCOME_FORMAT)
        self.assertEqual((str(doc.period_from), str(doc.period_to)), ("2025-12-01", "2026-02-01"))
        rows = c.income_rows(self.org.name, self.employee, "2026-01-01", "2026-03-01")
        self.assertEqual([str(r["month"]) for r in rows], ["2026-01-01", "2026-02-01", "2026-03-01"])
        for row in rows:
            period = str(row["month"])
            withheld = self._register(period, "withheld")
            self.assertEqual(row["accrued"], self._register(period, "accrued"))
            self.assertEqual(row["pit"], self._register(period, "withheld", [self.pit]))
            self.assertEqual(row["military_levy"], self._register(period, "withheld", [self.levy]))
            self.assertEqual(flt(row["pit"] + row["military_levy"] + row["other_withheld"], 2), withheld)
            self.assertEqual(row["net"], flt(self._register(period, "accrued") - withheld, 2))
        self.assertEqual(rows[1]["accrued"], 25000.55)
        self.assertEqual(rows[1]["other_withheld"], 2000)
        self.assertEqual(rows[2], {"month": rows[2]["month"], "accrued": 0, "pit": 0, "military_levy": 0,
                                   "other_withheld": 0, "net": 0})  # a month without records is a zero row

        html = _text(frappe.get_print(c.DOCTYPE, doc.name, c.INCOME_FORMAT))
        self.assertIn("Довідка про доходи", html)
        self.assertIn(f"№ {doc.number} від 10.03.2026", html)
        self.assertIn("з грудень 2025 по лютий 2026", html)
        self.assertIn(f"грудень 2025 {_money(77777)} 0,00 0,00 0,00 {_money(77777)}", html)
        self.assertIn("січень 2026 20 000,00 3 600,00 1 000,00 0,00 15 400,00", html)
        self.assertIn("лютий 2026 25 000,55 4 500,10 1 250,03 2 000,00 17 250,42", html)
        self.assertIn("Разом 122 777,55 8 100,10 2 250,03 2 000,00 110 427,42", html)
        self.assertIn("Разом нараховано: 122 777,55 (", html)
        self.assertNotIn("88 888", html)
        self.assertNotIn("4 400,00", html)  # employer contributions are not income of the employee
        self.assertIn("РНОКПП " + self.person.tax_id, html)
        self.assertIn("за місцем вимоги", html)

    def test_ac1_printed_from_the_employee_card(self):
        js = open(os.path.join(frappe.get_app_path("beeone_app"), "payroll", "doctype", "employee", "employee.js")).read()
        self.assertIn("add_certificate_commands(frm);", js)
        self.assertIn("certificates.issue_certificate", js.replace("${CERTIFICATES}", "certificates"))
        self.assertIn('"Employee Certificate"', js)
        formats = frappe.get_all("Print Format", filters={"doc_type": c.DOCTYPE, "disabled": 0}, pluck="name")
        self.assertEqual(set(formats), {c.INCOME_FORMAT, c.EMPLOYMENT_FORMAT})
        self.assertIn("beeone_app.payroll.certificates.employee_income_certificate_context",
                      frappe.get_hooks("jinja")["methods"])

    def test_ac1_variants_preset_the_period_and_the_purpose(self):
        self.assertEqual(c.default_period("subsidy_6", "2026-03-10"), (frappe.utils.getdate("2025-09-01"),
                                                                      frappe.utils.getdate("2026-02-01")))
        self.assertEqual(c.default_period("subsidy_12", "2026-03-10")[0], frappe.utils.getdate("2025-03-01"))
        doc, _ = self._issue("income", certificate_date="2026-03-10", variant="subsidy_12")
        self.assertEqual((str(doc.period_from), str(doc.period_to)), ("2025-03-01", "2026-02-01"))
        self.assertIn("субсидії", doc.purpose)
        html = _text(frappe.get_print(c.DOCTYPE, doc.name, c.INCOME_FORMAT))
        self.assertEqual(html.count(" 0,00 0,00 0,00 0,00 0,00"), 13)  # 12 zero months, all shown, and the total
        self._row("2026-02-01", self.salary, 30000)
        bank, _ = self._issue("income", certificate_date="2026-03-10", variant="bank")
        html = _text(frappe.get_print(c.DOCTYPE, bank.name, c.INCOME_FORMAT))
        self.assertIn("Середньомісячний дохід: нараховано 5 000,00 грн, до виплати 5 000,00 грн", html)
        self.assertIn("для пред'явлення до банку", html)

    def test_ac1_period_checks(self):
        for values, message in (
            ({"period_from": "2026-02-01", "period_to": "2026-01-01"}, "Початок періоду пізніше за кінець"),
            ({"period_from": "2026-01-01", "period_to": "2026-04-01"}, "не може бути пізніше"),
            ({"period_from": "2023-01-01", "period_to": "2026-01-01"}, "не більше 24"),
        ):
            with self.assertRaisesRegex(frappe.ValidationError, message):
                self._issue("income", certificate_date="2026-03-10", **values)

    def test_ac1_income_needs_the_salary_right(self):
        from beeone_app.tests.factories.company import make_user

        # the HR officer reads the employees and keeps the journal, but has no right «Бачити зарплату»
        frappe.set_user(make_user(roles=["Кадровик"]).name)
        self.addCleanup(frappe.set_user, "Administrator")
        with self.assertRaises(frappe.PermissionError):
            c.issue_certificate(self.employee, "income", certificate_date="2026-03-10")

    def test_number_in_the_journal_per_organization_and_year(self):
        first, _ = self._issue("employment", certificate_date="2026-03-10")
        second, _ = self._issue("income", certificate_date="2026-03-11")
        self.assertEqual((first.number, second.number), (second.number - 1, second.number))
        next_year, _ = self._issue("employment", certificate_date="2027-01-05")
        self.assertEqual(next_year.number, 1)
        self.assertEqual(first.issued_by, "Administrator")
        self.assertIn(f"Довідка № {first.number} від 10.03.2026", first.title)
        with self.assertRaisesRegex(frappe.ValidationError, "не можна видалити"):
            frappe.delete_doc(c.DOCTYPE, first.name)

    # AC2
    def test_ac2_employment_takes_position_and_hire_date_from_hr_data(self):
        from beeone_app.tests.factories.payroll import make_planned_earnings

        make_planned_earnings(employee=self.employee, earning_kind=self.salary, period="2026-01-12", amount=23456.78)
        doc, result = self._issue("employment", certificate_date="2026-03-10", show_salary=1)
        self.assertEqual(result["print_format"], c.EMPLOYMENT_FORMAT)
        html = _text(frappe.get_print(c.DOCTYPE, doc.name, c.EMPLOYMENT_FORMAT))
        self.assertIn("Довідка з місця роботи", html)
        self.assertIn("Гончаренко Олена Петрівна", html)
        self.assertIn("вона дійсно працює в", html)
        self.assertIn(f"з 03.02.2025 по теперішній час на посаді {self.economist.title}", html)
        self.assertIn(frappe.db.get_value("Business Unit", self.department, "title"), html)
        self.assertIn("за основним місцем роботи", html)
        self.assertIn("Посадовий оклад: 23 456,78 грн", html)
        # on an earlier date the position of that date
        before, _ = self._issue("employment", certificate_date="2025-12-01")
        html = _text(frappe.get_print(c.DOCTYPE, before.name, c.EMPLOYMENT_FORMAT))
        self.assertIn(f"з 03.02.2025 по теперішній час на посаді {self.clerk.title}", html)
        self.assertNotIn("Посадовий оклад", html)  # without «Вказати оклад»

    def test_ac2_dismissed_and_not_hired(self):
        from beeone_app.tests.factories.payroll import make_employee_history

        make_employee_history(employee=self.employee, period="2026-02-27", is_working=0)
        doc, _ = self._issue("employment", certificate_date="2026-03-10")
        html = _text(frappe.get_print(c.DOCTYPE, doc.name, c.EMPLOYMENT_FORMAT))
        self.assertIn("вона працювала в", html)
        self.assertIn(f"з 03.02.2025 по 27.02.2026 на посаді {self.economist.title}", html)
        with self.assertRaisesRegex(frappe.ValidationError, "не прийнятий на роботу"):
            self._issue("employment", certificate_date="2025-01-15")
        # a form of the other kind is refused
        with self.assertRaisesRegex(frappe.ValidationError, "лише для довідки виду"):
            frappe.get_print(c.DOCTYPE, doc.name, c.INCOME_FORMAT)

    # AC3
    def test_ac3_signatures_and_requisites_on_the_certificate_date(self):
        from beeone_app.tests.factories.company import make_responsible_person

        make_responsible_person(organization=self.org.name, responsible_kind="head", valid_from="2026-01-01",
                                person_name="Іваненко Іван Іванович", position_name="Директор")
        make_responsible_person(organization=self.org.name, responsible_kind="head", valid_from="2026-03-01",
                                person_name="Петренко Петро Петрович", position_name="Генеральний директор")
        make_responsible_person(organization=self.org.name, responsible_kind="chief_accountant",
                                valid_from="2026-01-01", person_name="Сидоренко Марія Іванівна",
                                position_name="Головний бухгалтер")
        february, _ = self._issue("employment", certificate_date="2026-02-15")
        march, _ = self._issue("income", certificate_date="2026-03-10")
        old = _text(frappe.get_print(c.DOCTYPE, february.name, c.EMPLOYMENT_FORMAT))
        new = _text(frappe.get_print(c.DOCTYPE, march.name, c.INCOME_FORMAT))
        self.assertIn("Директор Іваненко Іван Іванович", old)
        self.assertNotIn("Петренко", old)
        self.assertIn("Генеральний директор Петренко Петро Петрович", new)
        self.assertNotIn("Іваненко Іван", new)
        for html in (old, new):
            self.assertIn("Головний бухгалтер Сидоренко Марія Іванівна", html)
            self.assertIn(self.org.full_name, html)
            self.assertIn(f"Код ЄДРПОУ {self.org.edrpou}", html)
            self.assertIn("м. Київ, вул. Довідкова, 7", html)
            self.assertIn("тел. +380441234567", html)
            self.assertIn("М. П.", html)

    def test_ac3_without_responsible_persons_the_lines_stay_empty(self):
        doc, _ = self._issue("employment", certificate_date="2026-03-10")
        html = _text(frappe.get_print(c.DOCTYPE, doc.name, c.EMPLOYMENT_FORMAT))
        self.assertIn("Керівник", html)
        self.assertIn("Головний бухгалтер", html)
