"""T-2738 source contract: docs/зарплата/кадрове-переміщення.md (ТЧ «Нарахування» › ЄСВ; ТЧ «Утримання і внески»).

AC1 a hire shows ПДФО, військовий збір, ЄСВ and the indexation with the rate on the effective date and the basis;
AC2 the SSC kind for persons with disability is chosen in «Нарахування» only with a certificate in force, and one SSC
kind per employee; without a chosen kind a certificate makes the automatic 8,41 %; a dismissal has no rows.
"""

import frappe

from beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_form import refill_withholdings
from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds
from beeone_app.tests.base import BeeOneTestCase

DAY = "2026-03-02"


class TestHrWithholdings(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_beeone_settings, make_business_unit, make_organization
        from beeone_app.tests.factories.payroll import make_employee, make_individual, make_position, make_work_schedule

        make_beeone_settings(accounting_start_date="2025-01-01", use_payroll=1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        ensure_predefined_kinds()
        self.org = make_organization().name
        self.department = make_business_unit(unit_type="department").name
        self.position = make_position().name
        self.schedule = make_work_schedule().name
        self.person = make_individual(documents=[])
        self.employee = make_employee(organization=self.org, individual=self.person.name).name

    def order(self, kind="hire", employment_type="main", salary=20000, earnings=(), insert=True):
        row = {"employee": self.employee, "effective_date": DAY}
        if kind != "dismissal":
            row.update(employment_type=employment_type, department=self.department, position=self.position,
                       work_schedule=self.schedule, salary_amount=salary)
        else:
            row.update(dismissal_reason="ст. 38 КЗпП")
        doc = frappe.get_doc({"doctype": "Hire Transfer Dismissal", "organization": self.org, "operation_kind": kind,
                              "posting_date": DAY, "employees": [row],
                              "earnings": [{"employee": self.employee, "earning_kind": k} for k in earnings]})
        if insert:
            doc.insert(ignore_permissions=True)
        return doc

    def disability(self, start="2026-01-01", end=None):
        self.person.append("disability_periods", {"valid_from": start, "valid_to": end, "received_on": start,
                                                 "evidence": "Довідка МСЕК № 7"})
        self.person.save(ignore_permissions=True)

    def rows(self, doc):
        return {r.earning_kind: r for r in doc.withholdings}

    def test_ac1_hire_shows_taxes_contribution_and_indexation(self):
        rows = self.rows(self.order())
        self.assertEqual(set(rows), {"indexation", "pit", "military_levy", "ssc"})
        self.assertEqual(rows["pit"].rate_percent, 18)
        self.assertEqual(rows["military_levy"].rate_percent, 5)
        self.assertEqual(rows["ssc"].rate_percent, 22)
        self.assertIn("ПСП не заявлено", rows["pit"].basis)
        self.assertIn("Загальна ставка; мінімальна база", rows["ssc"].basis)
        self.assertIn("103 %", rows["indexation"].basis)
        self.assertIsNone(rows["indexation"].rate_percent)

    def test_ac1_psp_civil_contract_and_no_salary(self):
        frappe.db.set_value("Individual", self.person.name, "social_benefit", 1)
        rows = self.rows(self.order())
        self.assertIn("ПСП застосовується", rows["pit"].basis)
        rows = self.rows(self.order(employment_type="civil_contract", salary=0))
        self.assertNotIn("indexation", rows)
        self.assertIn("не основне місце роботи", rows["pit"].basis)
        self.assertIn("Договір ЦПД", rows["ssc"].basis)

    def test_ac2_certificate_makes_automatic_reduced_rate(self):
        self.disability()
        rows = self.rows(self.order())
        self.assertEqual(rows["ssc"].earning_kind, "ssc")
        self.assertEqual(rows["ssc"].rate_percent, 8.41)
        self.assertIn("Довідка МСЕК № 7", rows["ssc"].basis)

    def test_ac2_disabled_kind_needs_a_certificate(self):
        with self.assertRaisesRegex(frappe.ValidationError, "немає довідки про інвалідність, чинної на 02.03.2026"):
            self.order(earnings=("ssc_disabled",))
        self.disability(start="2026-04-01")
        with self.assertRaisesRegex(frappe.ValidationError, "немає довідки про інвалідність"):
            self.order(earnings=("ssc_disabled",))

    def test_ac2_disabled_kind_chosen_in_the_order(self):
        self.disability()
        rows = self.rows(self.order(earnings=("ssc_disabled",)))
        self.assertEqual(rows["ssc_disabled"].rate_percent, 8.41)
        self.assertIn("обрано в «Нарахуваннях»", rows["ssc_disabled"].basis)
        self.assertNotIn("ssc", rows)

    def test_ac2_one_ssc_kind_per_employee(self):
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind

        self.disability()
        other = make_earning_deduction_kind(earning_class="employer_contribution", calc_method="ssc", calc_order=100,
                                            rates=[{"valid_from": "2025-01-01", "rate_percent": 22}])
        with self.assertRaisesRegex(frappe.ValidationError, "лише один вид ЄСВ"):
            self.order(earnings=("ssc_disabled", other.name))

    def test_dismissal_has_no_rows_and_refill_rewrites_saved_order(self):
        from beeone_app.tests.factories.payroll import make_employee_history

        make_employee_history(employee=self.employee, period="2025-01-01", position=self.position,
                              department=self.department)
        self.assertEqual(self.order(kind="dismissal").withholdings, [])
        doc = self.order()
        frappe.db.delete("Hire Transfer Dismissal Withholding", {"parent": doc.name})
        self.assertEqual(refill_withholdings(doc.name), 4)
        self.assertEqual(len(frappe.get_doc("Hire Transfer Dismissal", doc.name).withholdings), 4)

    def test_payroll_refuses_disabled_kind_without_certificate_in_the_month(self):
        from datetime import date

        from beeone_app.payroll.calc.ssc import employee_rates

        with self.assertRaisesRegex(frappe.ValidationError, "немає довідки про інвалідність на 03.2026"):
            employee_rates(self.employee, date(2026, 3, 1), "ssc_disabled")
        self.disability()
        rates = employee_rates(self.employee, date(2026, 3, 1), "ssc_disabled")
        self.assertEqual((float(rates["rate"]), rates["min_base"]), (8.41, 0))
