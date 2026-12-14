# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2889: wizard «Підключити банк» of mode «ФОП» (docs/фоп/режим-фоп.md): monobank / ПриватБанк / file.

`beeone_app.money.fop_bank`: the token is checked with a test request (the bank is mocked), the Exchange Rule is
created with the token encrypted, the schedule depends on the plan, the first import is cut in periods of at most 31 days
and a receipt of a known client is posted and goes to the Tax Book.
"""

import json
import time
from unittest.mock import patch

import frappe
from frappe.utils import add_days, getdate, today

from beeone_app.company.settings import clear_settings_cache
from beeone_app.money import fop_bank
from beeone_app.money.bank_exchange import rate_limit, settings
from beeone_app.money.bank_exchange.parsers import monobank
from beeone_app.sales import fop_invoice
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_bank_account, make_organization
from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
from beeone_app.tests.reports.dataset import make_report_policy

TOKEN = "uSecretTokenT2889-abcdef"
CLIENT_CODE = "32855961"  # a valid ЄДРПОУ


class TestFopBank(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(clear_settings_cache)
        self.org = make_organization(legal_entity_kind="individual_entrepreneur").name
        make_report_policy(organization=self.org, tax_system="simplified_3", vat_payer=0, ssc_self_payer=1,
                           single_tax_rate=5, ssc_base_kind="minimum")
        self.account = make_bank_account(owner=self.org).name
        frappe.db.set_value("Organization", self.org, "main_bank_account", self.account)
        frappe.db.set_single_value("BeeOne Settings", "default_organization", self.org)
        # a site of a sole proprietor without VAT: the money documents take «Без ПДВ» by default
        frappe.db.set_single_value("BeeOne Settings", "default_vat_rate", fop_invoice._no_vat_rate())
        clear_settings_cache()

    def connect(self, bank="monobank", token=TOKEN, **kwargs):
        with patch.object(monobank, "get_json", return_value=[]):
            return fop_bank.connect(bank, token, organization=self.org, start_import=False, **kwargs)

    def sleeper(self, sleeps=None):
        """A `time.sleep` that does not wait but lets the rate limit of monobank pass."""
        def sleep(seconds):
            if sleeps is not None:
                sleeps.append(seconds)
            frappe.cache().delete_value(rate_limit.KEY.format(account=self.account))

        return patch.object(time, "sleep", side_effect=sleep)

    def rule(self, name):
        return frappe.get_doc("Exchange Rule", name)

    # ------------------------------------------------------------------ AC1, AC2: the rule

    def test_right_token_enables_the_rule_and_the_options_keep_no_token(self):
        result = self.connect()
        rule = self.rule(result["rule"])
        options = json.loads(rule.options)
        self.assertEqual((rule.enabled, rule.handler, rule.direction), (1, "bank_exchange", "Import"))
        self.assertEqual(options["access_token"], settings.SECRET_REF)
        self.assertEqual((options["bank_account"], options["statement_format"], options["auto_post"], options["account_id"]),
                         (self.account, "monobank", 1, "0"))
        self.assertNotIn(TOKEN, rule.options)
        self.assertEqual(settings.get_secret(rule, "access_token"), TOKEN)

    def test_the_second_connection_updates_the_same_rule(self):
        first = self.connect()["rule"]
        second = self.connect(token=TOKEN + "2")["rule"]
        self.assertEqual(first, second)
        self.assertEqual(settings.get_secret(second, "access_token"), TOKEN + "2")

    def test_basic_plan_is_manual_and_premium_is_hourly(self):
        with patch("beeone_app.company.fop_mode.fop_premium", return_value=False):
            self.assertEqual(self.rule(self.connect()["rule"]).schedule, "Manual")
        with patch("beeone_app.company.fop_mode.fop_premium", return_value=True):
            self.assertEqual(self.rule(self.connect()["rule"]).schedule, "Hourly")

    def test_account_is_created_from_the_iban_when_the_organization_has_none(self):
        org = make_organization(legal_entity_kind="individual_entrepreneur").name
        donor = frappe.get_doc("Bank Account", self.account)
        iban = donor.iban[:-1] + ("0" if donor.iban[-1] != "0" else "1")
        with patch.object(fop_bank, "_create_account", return_value=self.account) as create:
            self.assertEqual(fop_bank.main_account(org, iban), self.account)
        create.assert_called_once_with(org, iban)

    def test_other_bank_opens_the_file_page(self):
        result = fop_bank.choose_bank("file")
        self.assertEqual((result["page"], result["formats"]), ("bank_exchange", ["ibank2", "generic"]))

    # ------------------------------------------------------------------ AC4: the wrong token

    def test_wrong_token_is_refused_without_the_token_in_the_text_and_the_log(self):
        before = frappe.db.count("Error Log")
        rules = frappe.db.count("Exchange Rule")

        def refuse(url, headers=None, params=None):
            frappe.throw(f"Помилка API банку: HTTP 403 {headers['X-Token']}")

        with patch.object(monobank, "get_json", side_effect=refuse):
            with self.assertRaises(frappe.ValidationError) as caught:
                fop_bank.connect("monobank", TOKEN, organization=self.org, start_import=False)
        self.assertIn("Банк відхилив токен", str(caught.exception))
        self.assertNotIn(TOKEN, str(caught.exception))
        self.assertEqual(frappe.db.count("Error Log"), before)
        self.assertEqual(frappe.db.count("Exchange Rule"), rules)
        self.assertFalse(frappe.db.sql("select 1 from `tabError Log` where error like %s", f"%{TOKEN}%"))

    # ------------------------------------------------------------------ AC3: the first import

    def test_first_import_is_three_runs_of_at_most_31_days(self):
        periods = fop_bank.periods("monobank", 90)
        self.assertEqual(len(periods), 3)
        self.assertTrue(all((end - start).days + 1 <= 31 for start, end in periods))
        self.assertEqual((periods[0][0], periods[-1][1]), (getdate(add_days(today(), -89)), getdate(today())))
        rule = self.connect()["rule"]
        sleeps = []
        with patch.object(monobank, "get_json", return_value=[]), self.sleeper(sleeps):
            result = fop_bank.import_history(rule)
        self.assertEqual(len(result["runs"]), 3)
        self.assertEqual([r["status"] for r in result["runs"]], ["Success"] * 3)
        runs = frappe.get_all("Bank Exchange Run", filters={"exchange_rule": rule}, fields=["period_from", "period_to"])
        self.assertEqual(len(runs), 3)
        self.assertTrue(all((r.period_to - r.period_from).days + 1 <= 31 for r in runs))
        # the interval between the requests of monobank is kept
        self.assertTrue(sleeps and all(0 < s <= rate_limit.INTERVAL for s in sleeps))

    def test_connect_puts_the_import_in_the_queue(self):
        with patch.object(monobank, "get_json", return_value=[]), patch("frappe.enqueue") as enqueue:
            fop_bank.connect("monobank", TOKEN, organization=self.org)
        self.assertEqual(enqueue.call_args.args[0], "beeone_app.money.fop_bank.import_history")

    # ------------------------------------------------------------------ AC5: the receipt

    def test_receipt_from_a_known_client_is_posted_and_goes_to_the_tax_book(self):
        client = make_counterparty(edrpou=CLIENT_CODE)
        make_counterparty_contract(counterparty=client.name, organization=self.org)
        rule = self.connect()["rule"]
        stamp = int(time.time()) - 3600
        item = {"id": "mono-t2889-1", "time": stamp, "amount": 1500000, "counterEdrpou": CLIENT_CODE,
                "counterName": client.counterparty_name, "comment": "Оплата за послуги"}
        with patch.object(monobank, "get_json", return_value=[item]), self.sleeper():
            fop_bank.import_history(rule, days=31)
        line = frappe.get_all("Bank Statement Line", filters={"external_id": "mono-t2889-1"},
                              fields=["name", "line_state", "counterparty", "error_message"])[0]
        self.assertEqual((line.line_state, line.counterparty), ("posted", client.name), line.error_message)
        receipt = frappe.get_all("Bank Receipt", filters={"bank_account": self.account}, fields=["name", "docstatus"])
        self.assertEqual([r.docstatus for r in receipt], [1])
        entries = frappe.get_all("Tax Book Entry", filters={"source_document": receipt[0].name},
                                 fields=["entry_kind", "amount", "organization"])
        self.assertEqual([(e.entry_kind, e.amount, e.organization) for e in entries], [("income", 15000, self.org)])
