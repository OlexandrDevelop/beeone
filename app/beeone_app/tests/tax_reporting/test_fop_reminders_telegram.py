# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2899: the reminders of the sole proprietor go to Telegram together with the mail."""

from datetime import date
from unittest.mock import patch

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tax_reporting import fop_reminders
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization, make_user
from beeone_app.tests.factories.tax_reporting import make_tax_parameter
from beeone_app.tests.reports.dataset import make_report_policy

DEADLINE = date(2026, 2, 19)
LIMIT = 10091000
CALENDAR = "beeone_app.tax_reporting.report.reporting_calendar.reporting_calendar.execute"
SEND = "beeone_app.company.fop_telegram.send"
CHANNEL = "beeone_app.company.fop_telegram.channel"
PREMIUM = "beeone_app.company.fop_mode.fop_premium"


class TestFopRemindersTelegram(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(clear_settings_cache)
        if not frappe.db.exists("Tax Parameter", {"parameter": "ep3_income_limit", "valid_from": "2026-01-01",
                                                  "organization": ["is", "not set"]}):
            make_tax_parameter(parameter="ep3_income_limit", value=LIMIT, valid_from="2026-01-01")
        self.org = make_organization(legal_entity_kind="individual_entrepreneur").name
        make_report_policy(organization=self.org, tax_system="simplified_3", vat_payer=0, single_tax_rate=5,
                           ssc_self_payer=1, ssc_base_kind="minimum", valid_from="2026-01-01")
        frappe.db.set_single_value("BeeOne Settings", "use_fop_mode", 1)
        clear_settings_cache()
        self.users = [make_user(roles=["Керівник"]), make_user(roles=["Керівник"])]
        names = [u.name for u in self.users]
        self.addCleanup(lambda: frappe.db.delete("Notification Log", {"for_user": ["in", names]}))
        self.use_recipients(self.users[:1])
        mail = patch("frappe.sendmail")
        self.mail = mail.start()
        self.addCleanup(mail.stop)
        real = fop_reminders.organizations
        organizations = patch.object(fop_reminders, "organizations", lambda today: [o for o in real(today) if o == self.org])
        organizations.start()
        self.addCleanup(organizations.stop)

    def use_recipients(self, users):
        patcher = patch.object(fop_reminders, "recipients", lambda: {u.name: u.email for u in users})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_day(self):
        row = {"charge_kind": "single_tax", "tax_period": date(2026, 1, 1), "deadline": DEADLINE, "due": 12400.0}
        with patch("beeone_app.tax_reporting.fop_taxes.obligations", lambda *a: [row]), patch(CALENDAR, lambda f: ([], [])):
            return fop_reminders.run_daily(date(2026, 2, 12))

    def test_premium_linked_user_gets_mail_and_telegram_once(self):
        with patch(PREMIUM, return_value=True), patch(CHANNEL, return_value="beeone"), patch(SEND) as send:
            self.assertEqual(1, self.run_day())
            self.assertEqual(1, self.mail.call_count)
            self.assertEqual(1, send.call_count)
            user, text, url = send.call_args.args
            self.assertEqual(self.users[0].name, user)
            self.assertEqual(self.mail.call_args.kwargs["message"], text)
            self.assertIn("/app/fop-taxes", url)
            self.assertEqual(0, self.run_day())
            self.assertEqual(1, self.mail.call_count)
            self.assertEqual(1, send.call_count)

    def test_not_linked_user_gets_mail_only(self):
        with patch(PREMIUM, return_value=True), patch(CHANNEL, return_value=None), patch(SEND) as send:
            self.assertEqual(1, self.run_day())
        self.assertEqual(1, self.mail.call_count)
        send.assert_not_called()

    def test_basic_plan_does_not_send(self):
        with patch(PREMIUM, return_value=False), patch(CHANNEL, return_value="beeone"), patch(SEND) as send:
            self.assertEqual(1, self.run_day())
        self.assertEqual(1, self.mail.call_count)
        send.assert_not_called()

    def test_send_failure_stops_nobody(self):
        self.use_recipients(self.users)
        with patch(PREMIUM, return_value=True), patch(CHANNEL, return_value="beeone"), \
                patch(SEND, side_effect=[RuntimeError("boom"), True]) as send:
            self.assertEqual(2, self.run_day())
        self.assertEqual(2, self.mail.call_count)
        self.assertEqual(2, send.call_count)
        self.assertEqual({u.name for u in self.users}, {c.args[0] for c in send.call_args_list})
        for user in self.users:
            self.assertEqual(1, frappe.db.count("Notification Log", {"for_user": user.name}))
