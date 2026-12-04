"""T-2576: «Заява-розрахунок ПФУ» of a sick leave — the state of the claim, the print and the register.

Source of truth: docs/зарплата/лікарняний.md, «Заява-розрахунок ПФУ».
"""

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tests.base import HiveFirmTestCase

REGISTER = "beeone_app.payroll.report.sick_leave_pfu_register.sick_leave_pfu_register"


class TestPfuClaim(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import get_setting
        from beeone_app.tests.factories.company import make_currency, make_organization
        from beeone_app.tests.factories.finance import make_business_line
        from beeone_app.tests.factories.payroll import make_employee, make_employee_history

        self.addCleanup(clear_settings_cache)
        self.organization = make_organization().name
        values = {"accounting_start_date": "2026-01-01", "default_organization": self.organization, "use_payroll": 1}
        if not get_setting("accounting_currency"):
            values["accounting_currency"] = make_currency("UAH").name
        if not get_setting("default_business_line"):
            values["default_business_line"] = make_business_line().name
        for fieldname, value in values.items():
            frappe.db.set_single_value("BeeOne Settings", fieldname, value)
        clear_settings_cache()
        self.employee = make_employee(organization=self.organization, hire_date="2026-01-01").name
        make_employee_history(employee=self.employee, period="2026-01-01", is_working=1, employment_type="main")

    def _sick_leave(self, date_from, date_to, certificate="1234567-12345678-1"):
        doc = frappe.get_doc({
            "doctype": "Sick Leave",
            "organization": self.organization,
            "employee": self.employee,
            "posting_date": date_to,
            "sick_kind": "illness",
            "insurance_years": 10,
            # T-2587: explicitly retain this fixture's ten-year/100% scenario, confirmed by the registry.
            "insurance_manual": 1,
            "recent_insurance_months": 12,
            "recent_service_confirmed": 1,
            "certificate_number": certificate,
            "date_from": date_from,
            "date_to": date_to,
            # the pay of the period entered by hand: 31 + 28 days, 15 500 + 14 000 → 500.00 a day
            "earnings": [
                {"month": "2026-01-01", "earnings": 15500, "days": 31, "is_manual": 1},
                {"month": "2026-02-01", "earnings": 14000, "days": 28, "is_manual": 1},
            ],
        })
        doc.insert(ignore_permissions=True)
        doc.submit()
        return doc

    def test_state_on_posting(self):
        with_fund = self._sick_leave("2026-03-02", "2026-03-11")
        self.assertEqual((with_fund.fund_days, with_fund.fund_amount), (5, 2500))
        self.assertEqual(frappe.db.get_value("Sick Leave", with_fund.name, "pfu_status"), "to_file")
        employer_only = self._sick_leave("2026-03-16", "2026-03-20", certificate="7654321-87654321-2")
        self.assertEqual(employer_only.fund_days, 0)
        self.assertEqual(frappe.db.get_value("Sick Leave", employer_only.name, "pfu_status"), "not_needed")

    def test_state_changes_after_posting(self):
        doc = self._sick_leave("2026-03-02", "2026-03-11")
        doc = frappe.get_doc("Sick Leave", doc.name)
        doc.pfu_status = "filed"
        doc.pfu_filed_on = "2026-03-13"
        doc.pfu_comment = "Подано на вебпорталі ПФУ"
        doc.save(ignore_permissions=True)
        values = frappe.db.get_value("Sick Leave", doc.name, ["docstatus", "pfu_status", "pfu_filed_on", "pfu_comment"], as_dict=True)
        self.assertEqual((values.docstatus, values.pfu_status, str(values.pfu_filed_on)), (1, "filed", "2026-03-13"))
        doc.pfu_status = "paid"
        doc.pfu_paid_on = "2026-03-25"
        doc.save(ignore_permissions=True)
        self.assertEqual(str(frappe.db.get_value("Sick Leave", doc.name, "pfu_paid_on")), "2026-03-25")

    def test_patch_fills_the_state_of_the_posted_sick_leaves_only(self):
        from beeone_app.patches import t2576_sick_leave_pfu_status

        with_fund = self._sick_leave("2026-03-02", "2026-03-11")
        employer_only = self._sick_leave("2026-03-16", "2026-03-20", certificate="7654321-87654321-2")
        paid = self._sick_leave("2026-04-01", "2026-04-10", certificate="1111111-22222222-3")
        draft = frappe.get_doc({"doctype": "Sick Leave", "organization": self.organization, "employee": self.employee,
                                "sick_kind": "illness", "insurance_years": 10, "date_from": "2026-05-04", "date_to": "2026-05-15"})
        draft.insert(ignore_permissions=True)
        # posted before T-2576: no state; one state is already set by hand
        for name in (with_fund.name, employer_only.name):
            frappe.db.set_value("Sick Leave", name, "pfu_status", None, update_modified=False)
        frappe.db.set_value("Sick Leave", paid.name, "pfu_status", "paid", update_modified=False)
        for _run in range(2):  # idempotent
            t2576_sick_leave_pfu_status.execute()
            states = {n: frappe.db.get_value("Sick Leave", n, "pfu_status") for n in (with_fund.name, employer_only.name, paid.name, draft.name)}
            self.assertEqual(states, {with_fund.name: "to_file", employer_only.name: "not_needed", paid.name: "paid", draft.name: ""})
        self.assertEqual(frappe.db.get_value("Sick Leave", with_fund.name, "fund_amount"), 2500)

    def test_print_has_the_certificate_and_the_fund_amount(self):
        doc = self._sick_leave("2026-03-02", "2026-03-11")
        html = frappe.get_print("Sick Leave", doc.name, "Sick Leave PFU Claim")
        for text in ("Заява-розрахунок", "1234567-12345678-1", "02.03.2026", "11.03.2026", "500,00", "2 500,00",
                     "29 500,00", "01.01.2026", "28.02.2026"):
            self.assertIn(text, html)

    def test_register_by_period_with_total(self):
        from frappe.desk.query_report import run

        first = self._sick_leave("2026-03-02", "2026-03-11")
        second = self._sick_leave("2026-03-16", "2026-03-20", certificate="7654321-87654321-2")
        outside = self._sick_leave("2026-04-01", "2026-04-10", certificate="1111111-22222222-3")
        module = frappe.get_module(REGISTER)
        filters = {"organization": self.organization, "date_from": "2026-03-01", "date_to": "2026-03-31"}
        columns, rows, _message, _chart, summary = module.execute(filters)
        self.assertEqual([r.name for r in rows], [first.name, second.name])
        self.assertNotIn(outside.name, [r.name for r in rows])
        self.assertEqual(rows[0].certificate_number, "1234567-12345678-1")
        self.assertEqual((rows[0].fund_days, rows[0].fund_amount), (5, 2500))
        totals = {s["label"]: s["value"] for s in summary}
        self.assertEqual(list(totals.values()), [5, 2500])
        # the state filter
        _c, filed, *_rest = module.execute({**filters, "pfu_status": "not_needed"})
        self.assertEqual([r.name for r in filed], [second.name])
        # the report as the desk runs it: the total row of the amount
        result = run("Sick Leave PFU Register", filters=filters, ignore_prepared_report=True)
        self.assertEqual(result["result"][-1][6] if isinstance(result["result"][-1], list) else result["result"][-1]["fund_amount"], 2500)

    def test_register_requires_the_organization(self):
        module = frappe.get_module(REGISTER)
        with self.assertRaises(frappe.ValidationError):
            module.execute({"date_from": "2026-03-01"})

    def test_register_is_in_the_payroll_menu_next_to_sick_leave(self):
        from beeone_app.payroll.platform import DESK

        names = [e["doctype"] if isinstance(e, dict) else e for e in DESK["payroll"]]
        self.assertEqual(names[names.index("Sick Leave") + 1], "Sick Leave PFU Register")
