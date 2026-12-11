"""Profit-return arithmetic and persisted manual-loss contract approved by Team Lead.

Source: docs/звітність/декларація-прибуток.md, lines 01–18, T-2513 decision.
"""

import unittest

import frappe

from beeone_app.tax_reporting.report.profit_tax_return.profit_tax_return import calculate, form_values, period
from beeone_app.tests.reports.test_reports_data import ReportsDataCase


class TestProfitArithmetic(unittest.TestCase):
    def test_loss_is_included_once_and_unused_balance_survives(self):
        values, remaining = form_values({"01": 1000}, {"11": 300, "18": 500, "loss_used": 200}, 18)
        self.assertEqual((values["09"], values["11"], values["12"], values["13"], values["18"], remaining),
                         (1000, 300, 700, 126, 500, 300))

    def test_unused_loss_does_not_reduce_the_tax_base(self):
        values, remaining = form_values({"01": 1000}, {"11": 100, "18": 500, "loss_used": 0}, 18, previous=20)
        self.assertEqual((values["12"], values["17"], remaining), (900, 142, 500))

    def test_used_loss_cannot_exceed_stock_or_total_decreasing_differences(self):
        for manual in ({"11": 600, "18": 500, "loss_used": 501},
                       {"11": 100, "18": 500, "loss_used": 101}):
            with self.assertRaises(frappe.ValidationError):
                form_values({"01": 1000}, manual, 18)

    def test_inclusion_in_a_loss_period_does_not_extinguish_carried_loss(self):
        values, remaining = form_values({"01": 100}, {"11": 300, "18": 500, "loss_used": 200}, 18)
        self.assertEqual((values["12"], remaining), (-200, 500))

    def test_cumulative_period_and_single_quarter(self):
        filters = {"year": 2024, "periodicity": "quarter", "period_number": 2}
        self.assertEqual(tuple(str(v) for v in period(filters)), ("2024-01-01", "2024-06-30", "2024-04-01"))
        self.assertEqual(str(period(dict(filters, cumulative=0))[0]), "2024-04-01")


class TestProfitDatabase(ReportsDataCase):
    def test_real_ledger_and_persisted_manual_loss(self):
        kind = frappe.db.get_value("Report Kind", {"code": "profit_return"}, "name")
        self.assertTrue(kind, "the approved profit-return kind must be installed")
        report = frappe.get_doc({
            "doctype": "Regulated Report", "organization": self.ds.organization,
            "report_kind": kind, "year": 2026, "periodicity": "quarter", "period_number": 4,
            "period_from": "2026-10-01", "period_to": "2026-12-31", "report_type": "original",
            "posting_date": "2026-11-30", "status": "draft",
            "posting_time": "12:00:00", "tax_office_code": "2650", "regime": "llc_general",
            "parameters_snapshot": "{}", "form_version": "T2513",
            "signer": self.ds.employee, "responsible": self.ds.employee,
            "rows": [dict(section="adjustments", row_code=code, row_title=code, value=value,
                          is_manual=1, source="T-2513 documented loss usage")
                     for code, value in (("11", 300), ("18", 500), ("loss_used", 200))],
        }).insert(ignore_permissions=True)
        values, remaining = calculate(dict(organization=self.ds.organization, year=2026,
                                           periodicity="quarter", period_number=4))
        # ВН-4 / A6 posts the shipment's estimated 400 cost to 902 already;
        # unlike management P&L, F2 includes it before the month is closed.
        # Same independent hand count as test_income_statement_f2_small_form.
        self.assertEqual((values["01"], values["05"], values["09"]), (720, 400, -11980))
        self.assertEqual((values["11"], values["12"], values["18"], remaining), (300, -12280, 500, 500))
        report.reload()
        self.assertEqual(next(r.value for r in report.rows if r.row_code == "18"), 500)
