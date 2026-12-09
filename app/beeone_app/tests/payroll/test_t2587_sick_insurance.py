"""T-2587: source-to-task contract in лікарняний.md, statutory bounds, HR defaults and additive PostgreSQL patch."""

from datetime import date
from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.payroll import absences, sick_insurance as insurance
from beeone_app.tests.base import BeeOneTestCase


class TestSickInsurance(BeeOneTestCase):
    def doc(self, **values):
        data = dict(doctype="Sick Leave", organization="ORG", employee="EMP", sick_kind="illness",
                                   date_from="2026-12-01", date_to="2026-12-10", insurance_years=1,
                                   insurance_manual=1, benefit_manual=1, recent_insurance_months=12,
                                   recent_service_confirmed=1)
        data.update(values)
        return frappe.get_doc(data)

    def calc(self, average="100", employment="main", **values):
        doc = self.doc(**values)

        def average_for(document, **kwargs):
            document.average_daily = float(average)
            return Decimal(average)

        with mock.patch.object(insurance, "fill_defaults"), \
                mock.patch.object(absences, "apply_average", side_effect=average_for), \
                mock.patch.object(insurance, "rate_on", return_value={"min_base": Decimal(8647), "max_base": Decimal(129705)}), \
                mock.patch("beeone_app.payroll.insurance.employment_on", return_value=employment):
            absences.calculate_sick(doc)
        self.assertEqual(round(sum(r.amount for r in doc.distribution), 2), doc.amount)
        self.assertEqual(round(doc.employer_amount + doc.fund_amount, 2), doc.amount)
        return doc

    def test_maternity_minimum_primary_job_and_no_minimum_for_illness_or_secondary_job(self):
        doc = self.calc(sick_kind="maternity")
        self.assertEqual((doc.percent, doc.employer_days, doc.fund_days, doc.amount), (100, 0, 10, 2840.7))
        self.assertIn("Maternity minimum benefit guarantee applied", doc.flags.sick_limit_warnings)
        self.assertEqual(self.calc(sick_kind="maternity", employment="part_time").amount, 1000)
        self.assertEqual(self.calc().amount, 500)

    def test_short_service_cap_applied_after_percentage_and_exact_six_month_boundary(self):
        doc = self.calc(average="1000", recent_insurance_months=5.99)
        self.assertEqual((doc.percent, doc.amount), (50, 2840.7))
        self.assertEqual(self.calc(average="1000", recent_insurance_months=6).amount, 5000)
        self.assertEqual(self.calc(average="100", recent_insurance_months=0).amount, 500)
        self.assertEqual(self.calc(average="1000", sick_kind="injury", recent_insurance_months=1).amount, 2840.7)

    def test_maternity_short_service_maximum_and_minimum(self):
        doc = self.calc(average="1000", sick_kind="maternity", recent_insurance_months=0)
        self.assertEqual(doc.amount, 5681.3)
        self.assertIn("Sick leave recent service maximum limit applied", doc.flags.sick_limit_warnings)
        self.assertEqual(self.calc(average="10", sick_kind="maternity", recent_insurance_months=0).amount, 2840.7)

    def test_daily_ssc_cap_before_service_percentage_and_shared_monthly_cap(self):
        doc = self.calc(average="10000")
        self.assertEqual(doc.average_daily, 4261.01)
        self.assertEqual((doc.percent, doc.amount), (50, 21305.06))
        full = self.calc(average="10000", insurance_years=10, date_to="2026-12-31")
        self.assertEqual(full.amount, 129705)
        self.assertEqual(full.employer_amount, 20920.16)
        self.assertEqual(full.fund_amount, 108784.84)

    def test_privileged_categories_and_no_automatic_idp_entitlement(self):
        for category in insurance.CATEGORIES:
            doc = self.calc(sick_benefit_category=category, sick_benefit_evidence="Certificate 7",
                            sick_benefit_from="2026-01-01", sick_benefit_to="2026-12-31",
                            care_for_chornobyl_child=int(category == "chornobyl_child_care"))
            self.assertEqual((doc.insurance_years, doc.percent, doc.amount), (1, 100, 1000), category)
            self.assertIn("Sick benefit category applies: payment is 100% regardless of service", doc.flags.sick_limit_warnings)
            if category == "chornobyl_child_care":
                self.assertEqual(doc.employer_days, 0)
        with self.assertRaises(frappe.ValidationError):
            self.calc(sick_benefit_category="idp", sick_benefit_evidence="IDP", sick_benefit_from="2026-01-01")

    def test_privileged_percentage_does_not_bypass_short_service_cap(self):
        doc = self.calc(average="1000", recent_insurance_months=1, sick_benefit_category="war_veteran",
                        sick_benefit_evidence="UBD", sick_benefit_from="2020-01-01")
        self.assertEqual((doc.percent, doc.amount), (100, 2840.7))

    def test_evidence_dates_and_donor_transition(self):
        for start, end, valid in (("2026-01-25", "2027-01-24", True), ("2026-01-26", "2027-01-25", False),
                                  ("2026-01-25", "2027-01-25", False), ("2025-01-01", None, False)):
            if valid:
                insurance.validate_benefit("donor", "Qualified donation", start, end)
            else:
                with self.assertRaises(frappe.ValidationError):
                    insurance.validate_benefit("donor", "Qualified donation", start, end)
        for values in (dict(sick_benefit_evidence=""), dict(sick_benefit_from="2027-01-01"),
                       dict(sick_benefit_to="2026-11-30")):
            data = dict(sick_benefit_category="war_veteran", sick_benefit_evidence="UBD", sick_benefit_from="2020-01-01")
            data.update(values)
            with self.assertRaises(frappe.ValidationError):
                self.calc(**data)
        with self.assertRaises(frappe.ValidationError):
            self.calc(sick_benefit_category="chornobyl_child_care", sick_benefit_evidence="Child certificate",
                      sick_benefit_from="2020-01-01")

    def test_rates_use_exact_date_and_fail_on_missing_or_invalid_history(self):
        # A later row in the same month must not affect an earlier illness.
        real_get_all = frappe.get_all
        with mock.patch.object(frappe, "get_all", return_value=[frappe._dict(min_base=8000, max_base=120000)]) as query:
            self.assertEqual(insurance.rate_on("2026-01-02")["min_base"], 8000)
        self.assertEqual(query.call_args.kwargs["filters"]["valid_from"], ["<=", date(2026, 1, 2)])
        for rows in ([], [frappe._dict(min_base=0, max_base=100)], [frappe._dict(min_base=100, max_base=None)]):
            with mock.patch.object(frappe, "get_all", return_value=rows), self.assertRaises(frappe.ValidationError):
                insurance.rate_on("2026-01-02")
        self.assertIs(frappe.get_all, real_get_all)

    def test_postgres_rate_history_does_not_pick_a_future_rate_in_same_month(self):
        before = insurance.rate_on("2026-06-14")
        row = frappe.get_doc(dict(doctype="Earning Deduction Rate", parent="ssc", parenttype="Earning Deduction Kind",
                                  parentfield="rates", valid_from="2026-06-15", rate_percent=22,
                                  min_base=9000, max_base=135000))
        row.db_insert()
        self.assertEqual(insurance.rate_on("2026-06-14"), before)
        self.assertEqual(insurance.rate_on("2026-06-15"), {"min_base": Decimal(9000), "max_base": Decimal(135000)})

    def test_different_monthly_caps_and_year_boundary_distribution(self):
        def rate(day):
            return {"min_base": Decimal(9000), "max_base": Decimal(100000 if str(day)[:7] == "2026-11" else 200000)}

        with mock.patch.object(insurance, "rate_on", side_effect=rate), \
                mock.patch.object(insurance, "fill_defaults"), \
                mock.patch.object(absences, "apply_average", return_value=Decimal(10000)):
            doc = self.doc(insurance_years=10, date_to="2027-01-10")
            absences.calculate_sick(doc)
        self.assertEqual(doc.average_daily, 3285.15)  # November base / 30.44, not December base
        self.assertEqual(sum(r.amount for r in doc.distribution if str(r.month) == "2026-12-01"), 100000)
        self.assertEqual(sum(r.amount for r in doc.distribution if str(r.month) == "2027-01-01"), 32851.5)
        self.assertEqual(doc.amount, 132851.5)

    def test_negative_and_out_of_range_service_rejected_and_confirmation_required(self):
        for values in (dict(insurance_years=-1), dict(recent_insurance_months=-1), dict(recent_insurance_months=12.01)):
            with self.assertRaises(frappe.ValidationError):
                self.calc(**values)
        doc = self.calc(recent_service_confirmed=0)
        self.assertIn("Verify insured months in the previous year against the insured persons registry", doc.flags.sick_limit_warnings)
        with self.assertRaisesRegex(frappe.ValidationError, "Verify insured months"):
            doc._check_before_post()

    def employee(self):
        from beeone_app.tests.factories.payroll import make_individual, make_employee, make_employee_history

        person = make_individual(insurance_prior_years=2, insurance_prior_months=11, insurance_prior_days=29,
                                 sick_benefits=[dict(category="war_veteran", evidence="UBD 11", valid_from="2026-01-01")])
        employee = make_employee(individual=person.name)
        for period, working in (("2020-01-01", 1), ("2021-01-01", 1), ("2022-12-31", 0),
                                ("2025-01-01", 1), ("2026-12-31", 0)):
            make_employee_history(employee=employee.name, period=period, is_working=working)
        return person, employee

    def test_hr_defaults_rehire_gaps_dismissal_day_prior_service_and_manual_overrides(self):
        person, employee = self.employee()
        doc = self.doc(employee=employee.name, organization=employee.organization, insurance_manual=0, benefit_manual=0)
        insurance.fill_defaults(doc)
        # 3 complete years in 2020–2022 + 1 year 11 months in 2025–Nov2026 + 2y11m29d = 7 full years.
        self.assertEqual(doc.insurance_years, 7)
        self.assertEqual((doc.sick_benefit_category, doc.sick_benefit_evidence), ("war_veteran", "UBD 11"))
        doc.date_from = "2027-01-01"
        insurance.fill_defaults(doc)
        self.assertEqual(doc.insurance_years, 7)
        doc.insurance_manual, doc.benefit_manual, doc.insurance_years = 1, 1, 1.99
        doc.sick_benefit_category = None
        insurance.fill_defaults(doc)
        self.assertEqual((doc.insurance_years, doc.sick_benefit_category), (1.99, None))
        doc.insurance_manual, doc.benefit_manual = 0, 0
        insurance.fill_defaults(doc)
        self.assertEqual((doc.insurance_years, doc.sick_benefit_category), (7, "war_veteran"))
        doc.date_from = "2019-01-01"
        insurance.fill_defaults(doc)
        self.assertEqual((doc.insurance_years, doc.sick_benefit_category), (2, None))

    def test_individual_validates_service_evidence_and_conflicting_intervals(self):
        person = frappe.get_doc(dict(doctype="Individual", insurance_prior_months=12))
        with self.assertRaises(frappe.ValidationError):
            insurance.validate_individual(person)

        person.insurance_prior_months = 0
        for start in ("2020-01-01", "2021-01-01"):
            person.append("sick_benefits", dict(category="war_veteran", evidence="UBD", valid_from=start))
        with self.assertRaises(frappe.ValidationError):
            insurance.validate_individual(person)

    def test_saved_document_automatically_fills_service_and_preserves_explicit_overrides(self):
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.payroll import make_employee

        frappe.db.set_single_value("BeeOne Settings", "use_payroll", 1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        person, employee = self.employee()
        doc = self.doc(employee=employee.name, organization=employee.organization, insurance_manual=0, benefit_manual=0)
        doc.posting_date = "2026-12-01"
        doc.append("earnings", dict(month="2026-11-01", earnings=30000, days=30, is_manual=1))
        doc.insert(ignore_permissions=True)
        doc.reload()
        self.assertEqual((doc.insurance_years, doc.sick_benefit_category, doc.percent, doc.amount),
                         (7, "war_veteran", 100, 10000))
        doc.insurance_manual, doc.benefit_manual = 1, 1
        doc.insurance_years, doc.sick_benefit_category = 3.99, ""
        doc.save(ignore_permissions=True)
        doc.reload()
        self.assertEqual((doc.insurance_years, doc.percent, doc.amount), (3.99, 60, 6000))
        doc.insurance_manual, doc.benefit_manual = 0, 0
        doc.date_from, doc.date_to = "2026-12-02", "2026-12-11"
        doc.save(ignore_permissions=True)
        doc.reload()
        # the manual tick is reset by the new date; HR history shows 12 months worked, so BeeOne confirms (no registry)
        self.assertEqual((doc.insurance_years, doc.sick_benefit_category, doc.recent_service_confirmed,
                          doc.recent_service_auto, doc.recent_insurance_months), (7, "war_veteran", 1, 1, 12))
        other = make_employee(organization=employee.organization)
        doc.employee = other.name
        doc.save(ignore_permissions=True)
        self.assertEqual((doc.insurance_years, doc.sick_benefit_category), (0, None))

    def test_populated_postgres_migration_preserves_manual_conflicts_posted_amounts_and_references(self):
        from beeone_app.patches.t2587_sick_insurance import execute

        self.assertEqual(frappe.db.db_type, "postgres")
        person, employee = self.employee()
        documents = []
        for status, initialized, manual in ((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 1, 1)):
            doc = self.doc(employee=employee.name, organization=employee.organization, docstatus=status,
                           insurance_initialized=initialized, insurance_manual=manual, insurance_years=6.25, amount=123.45)
            doc.name = "T2587-" + frappe.generate_hash(length=10)
            doc.db_insert()
            row = doc.append("distribution", dict(month="2026-12-01", earning_kind="sick_pay", days=5, amount=123.45))
            row.parent, row.parenttype, row.parentfield = doc.name, "Sick Leave", "distribution"
            row.db_insert()
            documents.append((doc, initialized, manual, row.name))
        evidence = frappe.db.get_value("Individual Sick Benefit", {"parent": person.name}, ["name", "parent", "evidence"])
        execute()
        # A later automatic edit must survive rerunning the migration.
        frappe.db.set_value("Sick Leave", documents[0][0].name, "insurance_manual", 0)
        execute()
        for index, (doc, initialized, manual, child) in enumerate(documents):
            saved = frappe.get_doc("Sick Leave", doc.name)
            self.assertEqual((saved.employee, saved.organization, saved.insurance_years, saved.amount, saved.docstatus),
                             (employee.name, employee.organization, 6.25, 123.45, doc.docstatus))
            self.assertEqual(saved.insurance_manual, 0 if index == 0 else manual if initialized else 1)
            self.assertEqual(frappe.db.get_value("Absence Month Amount", child, ["parent", "amount"]), (doc.name, 123.45))
        self.assertEqual(frappe.db.get_value("Individual Sick Benefit", evidence[0], ["name", "parent", "evidence"]), evidence)
        meta = frappe.db.get_value("DocField", {"parent": "Sick Leave", "fieldname": "insurance_manual"}, "name")
        try:
            frappe.db.set_value("DocField", meta, "fieldtype", "Data")
            with self.assertRaisesRegex(frappe.ValidationError, "conflicting insurance field"):
                execute()
            self.assertEqual(frappe.db.get_value("Sick Leave", documents[1][0].name, "amount"), 123.45)
        finally:
            frappe.db.set_value("DocField", meta, "fieldtype", "Check")

    def test_populated_postgres_additive_column_upgrade(self):
        """Exercise actual ALTER/addition on populated legacy rows, not only a no-op reload."""
        from beeone_app.patches.t2587_sick_insurance import execute

        self.assertEqual(frappe.db.db_type, "postgres")
        person, employee = self.employee()
        doc = self.doc(employee=employee.name, organization=employee.organization, docstatus=1,
                       insurance_years=4.75, amount=456.78)
        doc.name = "T2587-legacy-" + frappe.generate_hash(length=10)
        doc.db_insert()
        row = doc.append("earnings", dict(month="2026-11-01", earnings=12000, counted=12000, days=30, is_manual=1))
        row.parent, row.parenttype, row.parentfield = doc.name, "Sick Leave", "earnings"
        row.db_insert()
        # PostgreSQL transactional DDL; limited to the two NEW migration columns on our leased test site.
        frappe.db.sql("alter table `tabSick Leave` drop column insurance_manual, drop column insurance_initialized")
        execute()
        execute()
        doc.reload()
        self.assertEqual((doc.insurance_years, doc.insurance_manual, doc.insurance_initialized, doc.amount, doc.docstatus),
                         (4.75, 1, 1, 456.78, 1))
        self.assertEqual((doc.employee, doc.organization), (employee.name, employee.organization))
        self.assertEqual([(r.name, r.parent, r.earnings, r.is_manual) for r in doc.earnings],
                         [(row.name, doc.name, 12000, 1)])
        self.assertTrue(frappe.db.exists("Individual Sick Benefit", {"parent": person.name}))
