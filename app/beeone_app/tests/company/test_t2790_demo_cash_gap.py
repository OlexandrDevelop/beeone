"""T-2790: демодані платіжного календаря — регулярні платежі, налаштування прогнозу, касовий розрив через 10–25 днів.

Потрібен сайт із демонабором medium (bench beeone demo --app beeone_app --scale medium); без нього — skip.
"""

import unittest

import frappe
from frappe.utils import add_days, getdate, nowdate

from beeone_app.company.demo_data.coverage import report
from beeone_app.company.settings import get_setting
from beeone_app.company.first_run import DEMO_TAG
from beeone_app.money.report.payment_calendar_report import payment_calendar_report


class TestDemoCashGap(unittest.TestCase):
    def setUp(self):
        if not frappe.db.exists("Organization", {"_user_tags": ["like", f"%{DEMO_TAG}%"]}):
            self.skipTest("Потрібен сайт із демонабором medium")

    def test_regular_payments_and_forecast_settings(self):
        data = report()["cash_forecast"]
        self.assertGreaterEqual(data["recurring"], 3)
        self.assertTrue(all(data["sources"].values()), data["sources"])
        titles = " ".join(frappe.get_all("Recurring Payment", pluck="title")).lower()
        for word in ("оренда", "комунальн", "підписка"):
            self.assertIn(word, titles)

    def test_first_gap_in_10_to_25_days_then_recovery(self):
        data = report()["cash_forecast"]
        self.assertIsNotNone(data["gap"], "У демо немає касового розриву")
        self.assertTrue(10 <= data["gap_days"] <= 25, data["gap_days"])
        today = getdate(nowdate())
        filters = {"period_from": str(today), "period_to": str(add_days(today, 45)), "periodicity": "day", "include_overdue": 1,
            "currency": get_setting("accounting_currency"), "variant": "Касові розриви"}
        result = payment_calendar_report.execute(filters)
        self.assertTrue(result)
        from beeone_app.money.cash_forecast import summary

        org = frappe.db.get_value("Organization", {"_user_tags": ["like", f"%{DEMO_TAG}%"]}, "name")
        series = summary.analysis([org], today, add_days(today, 45))
        self.assertEqual(len(series["gaps"]), 1, series["gaps"])
        self.assertLess(series["gaps"][0]["to"], add_days(today, 45))
