# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2901: tools and context of the AI assistant for mode «ФОП» (beeone_app.ai.fop) and the draft of an invoice."""

import ast
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.beeone.ai import agent, providers
from frappe.beeone.ai import tools as ai_tools
from frappe.utils import getdate, today

from beeone_app.ai import fop as ai_fop
from beeone_app.company.settings import clear_settings_cache
from beeone_app.finance.report.income_expense_cash_report import limits
from beeone_app.money import fop_income
from beeone_app.sales.page.fop_invoice import fop_invoice as page
from beeone_app.tax_reporting import fop_taxes
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import (
    enable_options, make_bank_account, make_currency, make_currency_rate, make_organization)
from beeone_app.tests.factories.counterparties import make_counterparty
from beeone_app.tests.factories.money import make_bank_receipt, make_bank_statement_line
from beeone_app.tests.factories.products import make_item
from beeone_app.tests.factories.tax_reporting import make_tax_book_entry, make_tax_parameter
from beeone_app.tests.reports.dataset import make_report_policy

VALUES = {"min_wage": 8647, "living_wage": 3328, "ssc_rate": 22, "military_levy_ep12_share": 10,
          "military_levy_ep3_rate": 1, "ep1_rate": 10, "ep2_rate": 20, "ep3_rate_no_vat": 5, "ep3_rate_vat": 3,
          "ep1_income_limit": 1444000, "ep2_income_limit": 7211000, "ep3_income_limit": 10091000}
FOP_TOOLS = {"fop_taxes_due", "fop_limit_forecast", "fop_is_income", "fop_prepare_invoice"}



class FopAiCase(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(clear_settings_cache)
        self.addCleanup(frappe.set_user, "Administrator")
        self.org = make_organization(legal_entity_kind="individual_entrepreneur").name
        for name, value in VALUES.items():
            if not frappe.db.exists("Tax Parameter", {"parameter": name, "valid_from": "2026-01-01", "organization": ["is", "not set"]}):
                make_tax_parameter(parameter=name, value=value, valid_from="2026-01-01")
        make_report_policy(organization=self.org, tax_system="simplified_3", vat_payer=0, ssc_self_payer=1,
                           single_tax_rate=5, ssc_base_kind="minimum")
        frappe.db.set_single_value("BeeOne Settings", "default_organization", self.org)
        frappe.db.set_single_value("BeeOne Settings", "use_fop_mode", 1)
        clear_settings_cache()
        self.tools = lambda: ai_tools.all_tools()

    def run_tool(self, tool, **args):
        return ai_tools.call(self.tools()[tool], args)


class TestFopAiAvailability(FopAiCase):
    def test_premium_fop_mode_gives_four_tools_and_a_context_line(self):
        self.assertTrue(FOP_TOOLS <= set(self.tools()))
        for name in FOP_TOOLS:
            tool = self.tools()[name]
            self.assertTrue(tool["data"])
            self.assertTrue(tool["label"])
        text = agent.context_text({})
        self.assertIn("sole proprietor", text)
        self.assertIn("Single tax group 3", text)
        self.assertIn("fop_*", text)

    def test_basic_plan_or_mode_off_gives_neither(self):
        with patch.dict(frappe.conf, {"beeone_cloud": 1}), patch("frappe.beeone.plan_limits.plan_name", return_value="Базовий"):
            self.assertFalse(FOP_TOOLS & set(self.tools()))
            self.assertNotIn("sole proprietor", agent.context_text({}))
            self.assertEqual((ai_fop.tools(), ai_fop.context({})), ([], ""))
        with patch.dict(frappe.conf, {"beeone_cloud": 1}), patch("frappe.beeone.plan_limits.plan_name", return_value="ФОП Преміум"):
            self.assertTrue(FOP_TOOLS <= set(self.tools()))
        frappe.db.set_single_value("BeeOne Settings", "use_fop_mode", 0)
        clear_settings_cache()
        self.assertFalse(FOP_TOOLS & set(self.tools()))
        self.assertNotIn("sole proprietor", agent.context_text({}))
        self.assertEqual((ai_fop.tools(), ai_fop.context({})), ([], ""))


class TestFopTaxesDue(FopAiCase):
    def test_third_group_fourth_quarter_equals_obligations(self):
        make_tax_book_entry(organization=self.org, entry_date="2026-11-10", amount=148000)
        make_tax_book_entry(organization=self.org, entry_date="2026-12-10", amount=100000)
        out = self.run_tool("fop_taxes_due", year=2026, organization=self.org)
        rows = fop_taxes.obligations(self.org, 2026, "2026-12-31")
        due = {(r["charge_kind"], r["period_label"]): r for r in rows if r["due"] > 0}
        got = {(r["kind"], r["period"]): r for r in out["rows"]}
        self.assertEqual(len(due), len(got))
        tax = next(r for r in out["rows"] if r["kind"] == "Єдиний податок" and r["period"] == "IV кв. 2026")
        levy = next(r for r in out["rows"] if r["kind"] == "Військовий збір" and r["period"] == "IV кв. 2026")
        self.assertEqual((tax["amount"], levy["amount"], tax["deadline"]), (12400.00, 2480.00, "2027-02-19"))
        for row in rows:
            if row["due"] > 0:
                item = got[(fop_taxes.LABELS[row["charge_kind"]], row["period_label"])]
                self.assertEqual((item["amount"], item["paid"], item["due"]), (row["amount"], row["paid"], row["due"]))
                self.assertEqual(item["explain"], fop_taxes.explain(row))
        self.assertIn("248 000,00", tax["explain"])
        self.assertEqual(out["_link"], "/app/fop-taxes")
        self.assertEqual(out["total_due"], round(sum(r["due"] for r in rows), 2))

    def test_without_a_year_only_the_ended_quarters_up_to_the_date(self):
        make_tax_book_entry(organization=self.org, entry_date="2026-02-10", amount=100000)
        make_tax_book_entry(organization=self.org, entry_date="2026-05-10", amount=100000)
        out = self.run_tool("fop_taxes_due", on_date="2026-04-15", organization=self.org)
        self.assertEqual({r["period"] for r in out["rows"] if r["kind"] == "Єдиний податок"}, {"I кв. 2026"})


class TestFopLimitForecast(FopAiCase):
    def test_forecast_by_the_formula_and_the_widget_figures(self):
        make_tax_book_entry(organization=self.org, entry_date="2026-01-20", amount=500000)
        make_tax_book_entry(organization=self.org, entry_date="2026-03-10", amount=250000)
        out = self.run_tool("fop_limit_forecast", on_date="2026-04-10", organization=self.org)
        self.assertEqual(out["income_ytd"], 750000)
        limit = limits.get_income_limit(self.org, "2026-04-10")
        self.assertEqual(out["limit"], limit)
        self.assertEqual(out["share"], limits.limit_share(750000, limit))
        self.assertEqual(out["forecast"], round(750000 / getdate("2026-04-10").timetuple().tm_yday * 365, 2))
        self.assertFalse(out["will_exceed"])
        self.assertEqual(out["remaining"], round(limit - 750000, 2))
        self.assertEqual(out["level"], "ok")

    def test_exceeding_forecast_names_the_norm(self):
        make_tax_book_entry(organization=self.org, entry_date="2026-01-10", amount=5000000)
        out = self.run_tool("fop_limit_forecast", on_date="2026-02-01", organization=self.org)
        self.assertEqual(out["forecast"], round(5000000 / 32 * 365, 2))
        self.assertTrue(out["will_exceed"])
        self.assertIn("ПКУ п. 291.4; наслідки — п. 293.4, пп. 298.2.3", out["message"])
        self.assertEqual(out["level"], "ok")  # the share of the limit is counted on the income so far, not on the forecast


class TestFopIsIncome(FopAiCase):
    def receipt(self, **values):
        return make_bank_receipt(organization=self.org, bank_account=make_bank_account(owner=self.org).name, **values)

    def test_customer_payment_loan_own_money_and_currency_sale(self):
        customer = self.run_tool("fop_is_income", doctype="Bank Receipt", name=self.receipt(kind="customer_payment").name)
        self.assertTrue(customer["income"])
        loan = self.run_tool("fop_is_income", doctype="Bank Receipt", name=self.receipt(kind="loan_received").name)
        self.assertEqual((loan["income"], loan["kind"]), (False, "loan_received"))
        owner = self.receipt(kind="other", income_expense_item=fop_income._item("owner_contribution", "Внесок власника"))
        own = self.run_tool("fop_is_income", doctype="Bank Receipt", name=owner.name)
        self.assertEqual((own["income"], own["reason"]), (False, "Власні кошти"))
        enable_options("use_multi_currency")
        make_currency_rate(currency=make_currency("USD").name, rate=41.25, rate_date=today())
        sale = make_bank_receipt(kind="currency_sale", organization=self.org, bank_account=make_bank_account(owner=self.org).name,
                                 currency_account=make_bank_account(owner=self.org, currency="USD").name, posting_date=today())
        sold = self.run_tool("fop_is_income", doctype="Bank Receipt", name=sale.name)
        self.assertEqual((sold["income"], sold["kind"]), (False, "currency_sale"))
        for out in (customer, loan, own, sold):
            self.assertTrue(out["reason"])
            self.assertIn("/bank-receipt/", out["_link"])

    def test_statement_line_is_read_only(self):
        account = make_bank_account(owner=self.org).name
        line = make_bank_statement_line(bank_account=account, amount=700, operation_date=today(), counterparty_code="32855961", counterparty_name="ТОВ Замовник")
        frappe.db.set_value("Bank Statement Line", line.name, {"counterparty": make_counterparty(is_customer=1).name, "suggested_kind": "customer_payment", "line_state": "matched"})
        before = frappe.db.get_value("Bank Statement Line", line.name, "*", as_dict=True)
        counts = frappe.db.count("Bank Receipt"), frappe.db.count("Counterparty")
        out = self.run_tool("fop_is_income", statement_line=line.name)
        self.assertEqual((out["income"], out["kind"]), (True, "customer_payment"))
        self.assertEqual(frappe.db.get_value("Bank Statement Line", line.name, "*", as_dict=True), before)
        self.assertEqual((frappe.db.count("Bank Receipt"), frappe.db.count("Counterparty")), counts)

    def test_no_target_is_an_error_the_model_can_read(self):
        self.assertTrue(self.run_tool("fop_is_income").get("error"))


class TestFopPrepareInvoice(FopAiCase):
    def test_draft_total_link_and_nothing_written(self):
        client = make_counterparty(is_customer=1, edrpou="14360570")
        service = make_item(item_type="service")
        before = frappe.db.count("Sales Invoice for Payment"), frappe.db.count("Counterparty"), frappe.db.count("Item")
        out = self.run_tool("fop_prepare_invoice", client="14360570", rows=[{"name": service.item_name, "qty": 3, "price": 1500}])
        self.assertEqual(out["total"], 4500)
        key = out["_link"].split("?draft=")[1]
        self.assertTrue(out["_link"].startswith("/app/fop-invoice?draft="))
        self.assertEqual((frappe.db.count("Sales Invoice for Payment"), frappe.db.count("Counterparty"), frappe.db.count("Item")), before)
        draft = page.take_draft(key)
        self.assertEqual((draft["counterparty"], draft["total"]), (client.name, 4500))
        self.assertEqual([(r["service"], r["item"], r["qty"], r["price"]) for r in draft["rows"]], [(service.item_name, service.name, 3, 1500)])
        self.assertEqual(page.take_draft(key), {})  # read once

    def test_other_user_gets_nothing_and_the_draft_stays(self):
        make_counterparty(is_customer=1, edrpou="00131305")
        out = self.run_tool("fop_prepare_invoice", client="00131305", rows=[{"name": "Консультація", "qty": 3, "price": 1500}])
        key = out["_link"].split("?draft=")[1]
        user = "fop_other@example.com"
        if not frappe.db.exists("User", user):
            frappe.get_doc({"doctype": "User", "email": user, "first_name": "Other", "last_name": "User", "roles": [{"role": "System Manager"}]}).insert(ignore_permissions=True)
        frappe.set_user(user)
        self.assertEqual(page.take_draft(key), {})
        frappe.set_user("Administrator")
        self.assertEqual(page.take_draft(key)["total"], 4500)

    def test_several_clients_are_candidates_and_no_draft(self):
        for _i in range(7):
            make_counterparty(is_customer=1, counterparty_name="Ромашка-тест")
        out = self.run_tool("fop_prepare_invoice", client="Ромашка-тест", rows=[{"name": "Послуга", "qty": 1, "price": 10}])
        self.assertEqual(len(out["candidates"]), ai_fop.MAX_CANDIDATES)
        self.assertNotIn("_link", out)

    def test_new_client_and_bad_rows(self):
        out = self.run_tool("fop_prepare_invoice", client="ТОВ Нова Назва Тест", rows=[{"name": "Послуга", "qty": 2, "price": 10.5}])
        self.assertEqual(out["total"], 21)
        draft = page.take_draft(out["_link"].split("?draft=")[1])
        self.assertEqual(draft["new_counterparty"]["name"], "ТОВ Нова Назва Тест")
        self.assertTrue(self.run_tool("fop_prepare_invoice", client="x", rows=[{"name": "Послуга", "qty": 0, "price": 10}]).get("error"))
        self.assertTrue(self.run_tool("fop_prepare_invoice", client="x", rows=[]).get("error"))


class TestFopAssistant(FopAiCase):
    def test_question_goes_through_the_cloud_with_fop_tools_and_no_direct_http_client(self):
        source = Path(ai_fop.__file__).read_text(encoding="utf-8")
        imported = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                imported |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertFalse(imported & {"requests", "urllib", "http", "httpx", "socket"})

        make_tax_book_entry(organization=self.org, entry_date="2026-01-20", amount=100000)
        settings = frappe.get_single("AI Assistant Settings")
        settings.update({"enabled": 1, "daily_limit": 0, "max_steps": 4, "allow_data": 1, "mask_personal_data": 1, "cache_help_answers": 0})
        settings.save()
        frappe.clear_document_cache("AI Assistant Settings", "AI Assistant Settings")
        sent = []

        def complete(_self, system, messages, tools):
            sent.append({"system": system, "tools": [t["name"] for t in tools], "messages": len(messages)})
            if len(sent) == 1:
                return providers.Reply(calls=[providers.Call("fop_limit_forecast", {"on_date": "2026-04-10", "organization": self.org}, "c1")])
            result = messages[-1]["results"][0][1]
            return providers.Reply(text=f"Дохід {result['income_ytd']:.0f}, ліміт {result['limit']:.0f}")

        with patch("frappe.beeone.subscription.has_feature", return_value=True), \
                patch.object(providers.BeeOneCloud, "complete", autospec=True, side_effect=complete):
            agent.settings()
            result = agent.ask("Чи не перевищу я ліміт ФОП?", None, {})
        self.assertTrue(FOP_TOOLS <= set(sent[0]["tools"]))
        self.assertIn("sole proprietor", sent[0]["system"])
        self.assertEqual([s["tool"] for s in result["steps"]], ["fop_limit_forecast"])
        self.assertIsNone(result["steps"][0]["error"])
        self.assertIn(f"ліміт {limits.get_income_limit(self.org, '2026-04-10'):.0f}", result["answer"])
