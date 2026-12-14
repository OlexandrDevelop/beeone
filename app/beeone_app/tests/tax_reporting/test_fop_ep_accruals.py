# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2884: the payment term of the FOP single tax declaration, its military levy in Budget Settlement, the patch.

Sources: ПКУ п. 57.1, п. 295.3 (the payment term: 10 days after the filing term), docs/звітність/регламентований-звіт.md.
"""

from datetime import date
from unittest import mock

import frappe
from frappe.beeone.registers.record_set import RecordSet

from beeone_app.ledger.data.tax_kinds import PREDEFINED_TAX_KINDS
from beeone_app.patches import t_fop_ep_payment_days as patch
from beeone_app.tax_reporting import fill
from beeone_app.tax_reporting.data.report_kinds import BY_CODE
from beeone_app.tax_reporting.report.reporting_calendar import reporting_calendar
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.tax_reporting import make_regulated_report, make_report_kind

BUDGET = "Budget Settlement"


def ep_kind():
    name = frappe.db.get_value("Report Kind", {"code": "ep_fop"})
    return frappe.get_doc("Report Kind", name or make_report_kind(code="ep_fop").name)


class TestEpPaymentTerm(BeeOneTestCase):
    def test_predefined_ep_fop_has_payment_days(self):
        self.assertEqual(10, BY_CODE["ep_fop"]["payment_days"])

    def test_fourth_quarter_2026_payment_deadline(self):
        org = make_organization(legal_entity_kind="individual_entrepreneur").name
        doc = frappe._dict(organization=org, period_to=date(2026, 12, 31), periodicity="quarter")
        fill.set_deadlines(doc, frappe._dict(code="ep_fop", deadline_days=60, payment_days=10))
        self.assertEqual(date(2027, 2, 9), doc.filing_deadline)
        self.assertEqual(date(2027, 2, 19), doc.payment_deadline)

    def test_calendar_shows_payment_deadline_of_the_declaration(self):
        from beeone_app.tax_reporting.data.reporting_matrix import ensure_tax_rows
        from beeone_app.tests.reports.dataset import make_report_policy

        org = make_organization(legal_entity_kind="individual_entrepreneur").name
        make_report_policy(organization=org, tax_system="simplified_3", vat_payer=0, single_tax_rate=5,
                           ssc_self_payer=1, ssc_base_kind="minimum")
        frappe.db.set_value("Report Kind", ep_kind().name, "payment_days", 10)
        ensure_tax_rows()
        rows = reporting_calendar.execute(
            {"organizations": [org], "date_from": "2027-02-01", "date_to": "2027-02-28", "kind": "Reports",
             "pending_only": 0}
        )[1]
        (row,) = [r for r in rows if r.get("report_kind") == ep_kind().name and r["period_label"] == "2026/4"]
        self.assertEqual(("2027-02-09", "2027-02-19"), (str(row["deadline"]), str(row["payment_deadline"])))


class TestEpLevyAccrual(BeeOneTestCase):
    def report(self, levy):
        doc = make_regulated_report(
            report_kind=ep_kind().name, status="filled", amount_to_pay=3000, payment_deadline="2027-02-19",
            period_from="2026-10-01", period_to="2026-12-31", period_number=4,
        )
        doc.append("rows", {"section": "1", "row_code": "1", "row_title": "Група", "value": 3})
        doc.save()
        with mock.patch(
            "beeone_app.tax_reporting.xml_forms.ep_fop.military_levy", return_value={"R025G3": levy}
        ):
            return doc, doc.make_movements()[BUDGET]

    def test_third_group_accrues_single_tax_and_levy(self):
        _doc, rows = self.report(2480)
        self.assertEqual([("single_tax", 3000), ("military_levy", 2480)], [(r["charge_kind"], r["accrued"]) for r in rows])

    def test_zero_levy_is_not_accrued(self):
        _doc, rows = self.report(0)
        self.assertEqual(["single_tax"], [r["charge_kind"] for r in rows])

    def test_other_group_has_no_levy(self):
        doc = make_regulated_report(report_kind=ep_kind().name, status="filled", amount_to_pay=100)
        doc.append("rows", {"section": "1", "row_code": "1", "row_title": "Група", "value": 1})
        doc.save()
        self.assertEqual(["single_tax"], [r["charge_kind"] for r in doc.make_movements()[BUDGET]])


class TestPatch(BeeOneTestCase):
    def tax_kind(self, code):
        return frappe.db.get_value("Tax Kind", {"code": code}, "name")

    def test_predefined_budget_codes(self):
        codes = {row[0]: row[3] for row in PREDEFINED_TAX_KINDS}
        self.assertEqual(("11011000", "71040000"), (codes["military_levy"], codes["ssc"]))

    def test_fills_empty_values_and_is_idempotent(self):
        kind = ep_kind()
        frappe.db.set_value("Report Kind", kind.name, "payment_days", 0)
        for code in patch.BUDGET_CODES:
            frappe.db.set_value("Tax Kind", self.tax_kind(code), "budget_code", "")
        patch.execute()
        patch.execute()
        self.assertEqual(10, frappe.db.get_value("Report Kind", kind.name, "payment_days"))
        for code, value in patch.BUDGET_CODES.items():
            self.assertEqual(value, frappe.db.get_value("Tax Kind", self.tax_kind(code), "budget_code"))

    def test_keeps_values_changed_by_the_user(self):
        kind = ep_kind()
        frappe.db.set_value("Report Kind", kind.name, "payment_days", 15)
        frappe.db.set_value("Tax Kind", self.tax_kind("ssc"), "budget_code", "71040001")
        patch.execute()
        self.assertEqual(15, frappe.db.get_value("Report Kind", kind.name, "payment_days"))
        self.assertEqual("71040001", frappe.db.get_value("Tax Kind", self.tax_kind("ssc"), "budget_code"))
