# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2883: filling and checks of the «Розрахунок ЄСВ ФОП за себе» and create_for_quarter.

Source: docs/звітність/есв-фоп-за-себе.md (поведінка полів, А1, перевірки). Закон 2464-VI ст. 4, ч. 8 ст. 9 — звірити.
"""

from datetime import date

import frappe
from frappe.beeone.registers.record_set import RecordSet

from beeone_app.tax_reporting.doctype.ssc_self_calculation.ssc_self_calculation import create_for_quarter
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.tax_reporting import make_budget_settlement_entry, make_tax_parameter

VALUES = {"min_wage": 8647, "ssc_rate": 22, "ssc_max_multiplier": 20}


class TestFopSscSelfCalculation(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        for name, value in VALUES.items():
            if not frappe.db.exists("Tax Parameter", {"parameter": name, "valid_from": "2026-01-01",
                                                      "organization": ["is", "not set"]}):
                make_tax_parameter(parameter=name, value=value, valid_from="2026-01-01")

    def fop(self):
        return make_organization(legal_entity_kind="individual_entrepreneur").name

    def make(self, org, quarter=1, **values):
        doc = {"doctype": "SSC Self Calculation", "organization": org, "posting_date": "2026-04-05",
               "posting_time": "10:00:00", "year": 2026, "quarter": quarter, "base_kind": "minimum"}
        doc.update(values)
        return frappe.get_doc(doc).insert(ignore_permissions=True)

    def test_minimum_base_first_quarter(self):
        doc = self.make(self.fop())
        self.assertEqual([(date(2026, m, 1), 8647, 1902.34) for m in (1, 2, 3)],
                         [(r.month, r.base, r.amount) for r in doc.months])
        self.assertEqual((5707.02, 5707.02, 0), (doc.total_amount, doc.due_amount, doc.paid_amount))
        self.assertEqual(date(2026, 4, 20), doc.payment_deadline)

    def test_deadline_moves_to_a_working_day(self):
        doc = self.make(self.fop(), quarter=2)  # 20.07.2026 is Monday
        self.assertEqual(date(2026, 7, 20), doc.payment_deadline)
        doc = self.make(self.fop(), quarter=4, posting_date="2026-12-05")  # 20.01.2027 is Wednesday
        self.assertEqual(date(2027, 1, 20), doc.payment_deadline)
        doc = self.make(self.fop(), quarter=3)  # 20.10.2026 is Tuesday
        self.assertEqual(date(2026, 10, 20), doc.payment_deadline)

    def test_chosen_base(self):
        doc = self.make(self.fop(), base_kind="chosen",
                        months=[{"month": f"2026-{m:02d}-01", "base": 20000} for m in (1, 2, 3)])
        self.assertEqual([4400, 4400, 4400], [r.amount for r in doc.months])
        self.assertEqual(13200, doc.total_amount)

    def test_chosen_base_above_the_maximum(self):
        doc = self.make(self.fop(), base_kind="chosen",
                        months=[{"month": f"2026-{m:02d}-01", "base": 200000} for m in (1, 2, 3)])
        with self.assertRaises(frappe.ValidationError) as ctx:
            doc.submit()
        self.assertIn("поза допустимими межами", str(ctx.exception))
        self.assertIn("172 940,00", str(ctx.exception))

    def test_chosen_base_below_the_minimum(self):
        doc = self.make(self.fop(), base_kind="chosen",
                        months=[{"month": f"2026-{m:02d}-01", "base": 5000} for m in (1, 2, 3)])
        with self.assertRaises(frappe.ValidationError):
            doc.submit()

    def test_exempt_february(self):
        doc = self.make(self.fop(), base_kind="exempt", exempt_from="2026-02-01", exempt_to="2026-02-28")
        self.assertEqual([0, 1, 0], [r.exempt for r in doc.months])
        self.assertEqual([1902.34, 0, 1902.34], [r.amount for r in doc.months])
        self.assertEqual(3804.68, doc.total_amount)

    def test_exempt_dates_checks(self):
        org = self.fop()
        with self.assertRaises(frappe.ValidationError):
            self.make(org, base_kind="exempt", exempt_from="2026-03-01", exempt_to="2026-02-01")
        with self.assertRaises(frappe.ValidationError):
            self.make(org, base_kind="exempt", exempt_from="2026-03-01", exempt_to="2026-04-30")

    def test_only_for_a_sole_proprietor(self):
        org = make_organization(legal_entity_kind="legal_entity").name
        with self.assertRaises(frappe.ValidationError) as ctx:
            self.make(org)
        self.assertIn("ЄСВ за себе нараховується лише для ФОП", str(ctx.exception))

    def test_the_quarter_is_unique(self):
        org = self.fop()
        self.make(org)
        with self.assertRaises(frappe.ValidationError) as ctx:
            self.make(org)
        self.assertIn("Розрахунок за I кв. 2026 вже існує", str(ctx.exception))

    def test_future_quarter(self):
        with self.assertRaises(frappe.ValidationError):
            self.make(self.fop(), quarter=1, year=2099)

    def test_missing_minimum_wage(self):
        org = self.fop()
        frappe.db.delete("Tax Parameter", {"parameter": "min_wage"})
        with self.assertRaises(frappe.ValidationError) as ctx:
            self.make(org)
        self.assertIn("Не задано параметр „Мінімальна заробітна плата“ на 01.01.2026", str(ctx.exception))

    def test_paid_amount_from_budget_settlement(self):
        org = self.fop()
        make_budget_settlement_entry(organization=org, charge_kind="ssc_self", tax_period="2026-01-01",
                                     accrued=0, paid=2000, date="2026-04-10")
        doc = self.make(org)
        self.assertEqual((2000, 3707.02), (doc.paid_amount, doc.due_amount))

    def test_posting_accrues_into_budget_settlement(self):
        doc = self.make(self.fop())
        doc.submit()
        rows = RecordSet("Budget Settlement", doc.doctype, doc.name).read()
        self.assertEqual([("ssc_self", date(2026, 1, 1), 5707.02)], [(r.charge_kind, r.tax_period, r.accrued) for r in rows])
        self.assertEqual(date(2026, 4, 20), rows[0].payment_deadline)

    def test_create_for_quarter_is_idempotent(self):
        org = self.fop()
        name = create_for_quarter(org, 2026, 1)
        self.assertEqual(name, create_for_quarter(org, 2026, 1))
        self.assertEqual(name, create_for_quarter(org, "2026", "1", submit="0"))
        self.assertEqual(1, frappe.db.count("SSC Self Calculation", {"organization": org, "docstatus": 1}))
        self.assertEqual(5707.02, frappe.db.get_value("SSC Self Calculation", name, "total_amount"))

    def test_create_for_quarter_posts_an_existing_draft(self):
        org = self.fop()
        draft = self.make(org)
        self.assertEqual(draft.name, create_for_quarter(org, 2026, 1, submit=1))
        self.assertEqual(1, frappe.db.get_value("SSC Self Calculation", draft.name, "docstatus"))
        self.assertEqual(draft.name, create_for_quarter(org, 2026, 1, submit=0))

    def test_create_for_quarter_without_submit(self):
        name = create_for_quarter(self.fop(), 2026, 1, submit=0)
        self.assertEqual(0, frappe.db.get_value("SSC Self Calculation", name, "docstatus"))

    def test_form_handlers_recount_the_months(self):
        from beeone_app.core.forms import registry

        doc = frappe.new_doc("SSC Self Calculation")
        doc.update({"organization": self.fop(), "year": 2026, "quarter": 1, "base_kind": "exempt",
                    "exempt_from": "2026-02-01", "exempt_to": "2026-02-28"})
        for fn in registry.get_on_change("SSC Self Calculation", "base_kind"):
            fn(doc)
        self.assertEqual(3804.68, doc.total_amount)
