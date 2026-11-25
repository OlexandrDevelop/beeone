"""The AI assistant in HiveFirm (hivefirm/ai, docs/адміністрування/ai-помічник.md): the checks, the data tools,
the help pages of docs/ and the personal fields."""

import frappe
from frappe.beeone.ai import tools as ai_tools
from frappe.beeone.ai.privacy import Masker
from frappe.beeone.ai.providers import _gemini_tool

from hivefirm.ai import help as hf_help
from hivefirm.ai import tools as hf_tools
from hivefirm.tests.base import HiveFirmTestCase
from hivefirm.tests.factories.company import make_business_unit, make_organization
from hivefirm.tests.factories.inventory import put_stock
from hivefirm.tests.factories.products import make_item

NO_STOCK_USER = "hf-ai-nostock@example.com"


class TestAITools(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.org = make_organization().name
        self.wh = make_business_unit().name

    def test_check_stock_finds_negative_balance_cost_without_quantity_and_negative_cost(self):
        minus, rest, cheap = make_item().name, make_item().name, make_item().name
        put_stock(self.org, self.wh, minus, 2, amount=10, movement="expense")
        put_stock(self.org, self.wh, rest, 1, amount=15)
        put_stock(self.org, self.wh, rest, 1, amount=10, movement="expense")
        put_stock(self.org, self.wh, cheap, 3, amount=1)
        put_stock(self.org, self.wh, cheap, 0, amount=5, movement="expense")
        out = hf_tools.check_stock(self.org)
        by_item = {p.get("name"): p for p in out["problems"] if p.get("doctype") == "Item"}
        self.assertEqual(by_item[minus]["severity"], "error")
        self.assertIn("Від'ємний залишок", by_item[minus]["message"])
        self.assertIn("-2", by_item[minus]["message"])
        self.assertIn("вартість без кількості", by_item[rest]["message"])
        self.assertIn("Від'ємна вартість", by_item[cheap]["message"])
        self.assertTrue(by_item[minus]["_link"].startswith("/desk/item/"))
        self.assertIn("Знайдено", out["summary"])
        self.assertTrue(out["checked"])

    def test_check_stock_of_a_clean_warehouse(self):
        put_stock(self.org, self.wh, make_item().name, 5, amount=50)
        out = hf_tools.check_stock(self.org, warehouse=self.wh)
        self.assertFalse([p for p in out["problems"] if p.get("doctype") == "Item"])

    def test_stock_balance_by_item_name(self):
        item = make_item()
        put_stock(self.org, self.wh, item.name, 4, amount=40)
        rows = hf_tools.stock_balance(item=item.item_name[2:12], organization=self.org)["rows"]
        self.assertEqual([(r["item"], r["qty"], r["amount"]) for r in rows], [(item.name, 4, 40)])

    def test_checks_read_with_the_rights_of_the_user(self):
        if not frappe.db.exists("User", NO_STOCK_USER):
            frappe.get_doc(
                {"doctype": "User", "email": NO_STOCK_USER, "first_name": "AI", "last_name": "Test", "send_welcome_email": 0}
            ).insert(ignore_permissions=True)
        frappe.set_user(NO_STOCK_USER)
        tool = {t["name"]: t for t in hf_tools.tools()}["check_stock"]
        out = ai_tools.call(tool, {"organization": self.org})
        self.assertEqual(out["error"], "permission")

    def test_the_tools_are_declared_for_the_model(self):
        tools = hf_tools.tools()
        self.assertEqual(len({t["name"] for t in tools}), len(tools))
        checks = [t for t in tools if t.get("check")]
        self.assertEqual({t["name"] for t in checks}, {"check_stock", "check_settlements", "check_accounting"})
        for t in tools:
            self.assertTrue(callable(t["fn"]))
            for name, schema in t["parameters"]["properties"].items():
                self.assertIn("type", schema, f"{t['name']}.{name}")
            self.assertEqual(_gemini_tool(t)["name"], t["name"])

    def test_counterparty_names_are_hidden_from_the_model(self):
        masked = Masker().mask({"rows": [{"counterparty_name": "Петренко Іван", "debt": 1}]})
        self.assertNotIn("Петренко", frappe.as_json(masked))


class TestAIHelpPages(HiveFirmTestCase):
    def test_user_guides_are_pages_with_existing_doctypes_or_reports_and_short_sections(self):
        from frappe.beeone.ai.help import MAX_SECTION, split_sections

        pages = hf_help.pages()
        guides = [p for p in pages if p["kind"] == "guide"]
        self.assertGreaterEqual(len(guides), 10)
        self.assertTrue([p for p in pages if p["kind"] == "reference"])
        for page in guides:
            self.assertTrue(page["title"].startswith("Як"), page["id"])
            self.assertTrue(page["doctypes"], page["id"])
            for doctype in page["doctypes"]:
                self.assertTrue(frappe.db.exists("DocType", doctype) or frappe.db.exists("Report", doctype), f"{page['id']}: {doctype}")
            for _heading, text in split_sections(page):
                self.assertLessEqual(len(text), MAX_SECTION)

    def test_reference_pages_know_their_doctype(self):
        page = next(p for p in hf_help.pages() if p["id"] == "склад/підбір-запасів.md")
        self.assertEqual(page["kind"], "reference")
        self.assertNotIn("audits", {p["id"].split("/")[0] for p in hf_help.pages()})
