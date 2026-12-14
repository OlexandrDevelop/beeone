# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2888: mail reminders of the sole proprietor — payments, reports, the income limit 80/95/100 %, the КЕП term."""

from datetime import date
from unittest.mock import patch

import frappe
from frappe.utils import add_days

from beeone_app import hooks
from beeone_app.company.settings import clear_settings_cache
from beeone_app.tax_reporting import fop_reminders
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization, make_user
from beeone_app.tests.factories.tax_reporting import (
    make_reporting_setting, make_tax_book_entry, make_tax_parameter)
from beeone_app.tests.reports.dataset import make_report_policy

DEADLINE = date(2026, 2, 19)
LIMIT = 10091000
CALENDAR = "beeone_app.tax_reporting.report.reporting_calendar.reporting_calendar.execute"


class TestFopReminders(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(clear_settings_cache)
        if not frappe.db.exists("Tax Parameter", {"parameter": "ep3_income_limit", "valid_from": "2026-01-01",
                                                  "organization": ["is", "not set"]}):
            make_tax_parameter(parameter="ep3_income_limit", value=LIMIT, valid_from="2026-01-01")
        self.org = make_organization(legal_entity_kind="individual_entrepreneur").name
        make_report_policy(organization=self.org, tax_system="simplified_3", vat_payer=0, single_tax_rate=5, ssc_self_payer=1, ssc_base_kind="minimum", valid_from="2026-01-01")
        frappe.db.set_single_value("BeeOne Settings", "use_fop_mode", 1)
        clear_settings_cache()
        self.user = make_user(roles=["Керівник"])
        self.addCleanup(lambda: frappe.db.delete("Notification Log", {"for_user": self.user.name}))
        patcher = patch.object(fop_reminders, "recipients", lambda: {self.user.name: self.user.email})
        patcher.start()
        self.addCleanup(patcher.stop)
        mail = patch("frappe.sendmail")
        self.mail = mail.start()
        self.addCleanup(mail.stop)
        # only the organization of the test is looked at; the real choice of the organizations stays
        real = fop_reminders.organizations
        organizations = patch.object(fop_reminders, "organizations", lambda today: [o for o in real(today) if o == self.org])
        organizations.start()
        self.addCleanup(organizations.stop)

    def logs(self):
        return frappe.get_all("Notification Log", filters={"for_user": self.user.name}, pluck="subject")

    def obligation(self):
        return {"charge_kind": "single_tax", "tax_period": date(2026, 1, 1), "deadline": DEADLINE, "due": 12400.0}

    # ------------------------------------------------------------------ payments (AC1)

    def test_payment_seven_days_before_once(self):
        with patch("beeone_app.tax_reporting.fop_taxes.obligations", lambda *a: [self.obligation()]), \
                patch(CALENDAR, lambda f: ([], [])):
            self.assertEqual(1, fop_reminders.run_daily(date(2026, 2, 12)))
            self.assertEqual(1, self.mail.call_count)
            self.assertEqual(1, len(self.logs()))
            text = self.mail.call_args.kwargs["message"]
            self.assertIn("До 19 лютого сплатити ЄП 12 400 грн. Квитанція: ", text)
            self.assertIn("/app/fop-taxes", text)
            self.assertEqual(0, fop_reminders.run_daily(date(2026, 2, 12)))  # the same day again
            self.assertEqual(0, fop_reminders.run_daily(date(2026, 2, 13)))  # a day without a reminder
            self.assertEqual(1, self.mail.call_count)
            self.assertEqual(1, len(self.logs()))

    def test_payment_two_days_and_on_the_day(self):
        with patch("beeone_app.tax_reporting.fop_taxes.obligations", lambda *a: [self.obligation()]), \
                patch(CALENDAR, lambda f: ([], [])):
            self.assertEqual(1, fop_reminders.run_daily(date(2026, 2, 17)))
            self.assertEqual(1, fop_reminders.run_daily(date(2026, 2, 19)))
        self.assertEqual(2, len(self.logs()))

    def test_paid_payment_is_not_reminded(self):
        row = {**self.obligation(), "due": 0}
        with patch("beeone_app.tax_reporting.fop_taxes.obligations", lambda *a: [row]), patch(CALENDAR, lambda f: ([], [])):
            self.assertEqual(0, fop_reminders.run_daily(date(2026, 2, 12)))

    def test_not_a_fop_mode_site_gets_nothing(self):
        frappe.db.set_single_value("BeeOne Settings", "use_fop_mode", 0)
        clear_settings_cache()
        with patch("beeone_app.tax_reporting.fop_taxes.obligations", lambda *a: [self.obligation()]):
            self.assertEqual(0, fop_reminders.run_daily(date(2026, 2, 12)))

    # ------------------------------------------------------------------ reports

    def test_unsent_report_is_reminded_once_with_the_link(self):
        row = {"deadline": DEADLINE, "report_kind": "ep_fop", "item": "Декларація ЄП", "year": 2026,
               "period_number": 1, "periodicity": "quarter", "period_label": "2026/1", "status": "draft"}
        sent = {**row, "report_kind": "other", "status": "sent"}
        with patch("beeone_app.tax_reporting.fop_taxes.obligations", lambda *a: []), \
                patch(CALENDAR, lambda f: ([], [row, sent])):
            self.assertEqual(1, fop_reminders.run_daily(date(2026, 2, 12)))
            self.assertEqual(0, fop_reminders.run_daily(date(2026, 2, 12)))
        self.assertIn("/app/fop-reports", self.mail.call_args.kwargs["message"])

    # ------------------------------------------------------------------ limit (AC2)

    def income(self, amount, day=date(2026, 6, 1)):
        make_tax_book_entry(organization=self.org, entry_date=day, amount=amount)

    def run_limit(self):
        with patch("beeone_app.tax_reporting.fop_taxes.obligations", lambda *a: []), patch(CALENDAR, lambda f: ([], [])):
            return fop_reminders.run_daily(date(2026, 6, 15))

    def test_limit_levels_once_per_year(self):
        self.income(LIMIT * 0.81)
        self.assertEqual(1, self.run_limit())
        self.assertIn("80 %", self.mail.call_args.kwargs["subject"])
        self.assertEqual(0, self.run_limit())
        self.income(LIMIT * 0.15)  # 96 %
        self.assertEqual(1, self.run_limit())
        self.assertIn("95 %", self.mail.call_args.kwargs["subject"])
        self.assertEqual(0, self.run_limit())
        self.assertEqual(2, len(self.logs()))

    def test_limit_below_eighty_is_silent(self):
        self.income(LIMIT * 0.5)
        self.assertEqual(0, self.run_limit())

    # ------------------------------------------------------------------ КЕП (AC3)

    def test_certificate_thirty_days_before_the_end(self):
        today = date(2026, 6, 15)
        make_reporting_setting(organization=self.org, certificate_valid_to=add_days(today, 30))
        with patch("beeone_app.tax_reporting.fop_taxes.obligations", lambda *a: []), patch(CALENDAR, lambda f: ([], [])):
            self.assertEqual(1, fop_reminders.run_daily(today))
            self.assertEqual(0, fop_reminders.run_daily(today))
            self.assertEqual(0, fop_reminders.run_daily(add_days(today, 1)))
        self.assertEqual(1, len(self.logs()))

    # ------------------------------------------------------------------ the schedule (AC4)

    def test_run_daily_is_in_the_cron_of_the_site(self):
        self.assertIn("beeone_app.tax_reporting.fop_reminders.run_daily", hooks.scheduler_events["cron"]["0 8 * * *"])
