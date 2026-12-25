"""Synonym cards of the AI commands (beeone_app/ai/cards.json, hook beeone_ai_cards; T-3106)."""

import glob
import json
import os
import unittest

import frappe

import beeone_app
from beeone_app.ai import cards as ai_cards

APP = os.path.dirname(os.path.abspath(beeone_app.__file__))


def _metadata(pattern, doctype_only=False):
    out = {}
    for path in glob.glob(os.path.join(APP, pattern)):
        with open(path, encoding="utf-8") as f:
            meta = json.load(f)
        if doctype_only and meta.get("doctype") != "DocType":
            continue
        out[meta["name"]] = meta
    return out


DOCTYPES = _metadata("*/doctype/*/*.json", doctype_only=True)
REPORTS = _metadata("*/report/*/*.json")
PAGES = _metadata("*/page/*/*.json")

# the cases of the research: phrase -> cards that must offer it as a synonym
REQUIRED = {
    "осв": ["report:Ledger Trial Balance", "report:Trial Balance"],
    "оборотка": ["report:Ledger Trial Balance", "report:Trial Balance"],
    "осв по рахунку": ["report:Ledger Account Trial Balance"],
    "картка рахунку": ["report:Ledger Account Card"],
    "прийми на роботу": ["doc:Hire Transfer Dismissal"],
    "звільни": ["doc:Hire Transfer Dismissal"],
    "переведи": ["doc:Hire Transfer Dismissal"],
    "платіжка": ["doc:Bank Payment", "doc:Payment Order"],
    "оплата постачальнику": ["doc:Bank Payment"],
    "оплата від покупця": ["doc:Bank Receipt", "doc:Cash Receipt"],
    "касовий ордер": ["doc:Cash Receipt", "doc:Cash Payment"],
    "довідник складів": ["doc:Business Unit"],
    "товар": ["doc:Item"],
    "артикул": ["doc:Item"],
    "картка контрагента": ["doc:Counterparty"],
    "клієнт": ["doc:Counterparty"],
    "покупець": ["doc:Counterparty"],
    "постачальник": ["doc:Counterparty"],
    "неліквіди": ["report:Stock Balance Report", "report:Warehouse Stock Report"],
    "залишки на складі": ["report:Stock Balance Report", "report:Warehouse Stock Report"],
    "середній чек": ["report:Retail Sales Report"],
    "виписка банку": ["page:bank_exchange", "page:bank_statement"],
    "клієнт-банк": ["page:bank_exchange"],
    "видаткова": ["doc:Sales Shipment"],
    "прибуткова": ["doc:Purchase Receipt"],
    "податкова": ["doc:Tax Invoice"],
    "рахунок-фактура": ["doc:Sales Invoice for Payment"],
    "акт": ["doc:Service Act"],
    "зарплата": ["doc:Payroll Accrual"],
    "відпускні": ["doc:Vacation"],
    "лікарняний": ["doc:Sick Leave"],
    "табель": ["doc:Timesheet"],
    "закриття місяця": ["doc:Month Closing"],
    "перепроведення": ["page:batch_reposting"],
}

# the main reference books of the task
CATALOGS = ["Counterparty", "Item", "Employee", "Business Unit", "Counterparty Contract", "Bank Account",
            "Cash Box", "Currency Rate", "Ledger Account", "Price Type", "Organization"]


def _norm(text):
    return " ".join(text.lower().split())


class TestAICards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards = ai_cards.cards()

    def test_hook_returns_the_json_file(self):
        with open(os.path.join(APP, "ai", "cards.json"), encoding="utf-8") as f:
            self.assertEqual(self.cards, json.load(f))
        self.assertIn("beeone_app.ai.cards.cards", frappe.get_hooks("beeone_ai_cards"))

    def test_format(self):
        allowed = {"synonyms", "kind", "hidden", "examples"}
        for key, card in self.cards.items():
            kind, _, name = key.partition(":")
            self.assertIn(kind, ("doc", "report", "page"), key)
            self.assertTrue(name, key)
            self.assertTrue(set(card) <= allowed, key)
            for field in ("synonyms", "examples"):
                values = card.get(field, [])
                self.assertIsInstance(values, list, key)
                self.assertTrue(all(isinstance(v, str) and v.strip() for v in values), key)
                self.assertEqual(len(values), len({_norm(v) for v in values}), f"{key}: duplicates in {field}")
            if "hidden" in card:
                self.assertIs(card["hidden"], True, key)
            if not card.get("hidden"):
                self.assertGreaterEqual(len(card.get("synonyms", [])), 2, key)
            self.assertLessEqual(len(card.get("examples", [])), 2, key)

    def test_every_key_points_to_an_existing_object(self):
        for key in self.cards:
            kind, _, name = key.partition(":")
            registry = {"doc": DOCTYPES, "report": REPORTS, "page": PAGES}[kind]
            self.assertIn(name, registry, f"{key} points to nothing in the app metadata")

    def test_submittable_documents_and_reports_are_covered(self):
        for name, meta in DOCTYPES.items():
            if meta.get("is_submittable"):
                self._assert_covered(f"doc:{name}")
        for name in REPORTS:
            self._assert_covered(f"report:{name}")
        for name in PAGES:
            self._assert_covered(f"page:{name}")

    def _assert_covered(self, key):
        card = self.cards.get(key)
        self.assertTrue(card and (card.get("synonyms") or card.get("hidden")), f"{key} has neither synonyms nor hidden")

    def test_reference_books_are_covered(self):
        for name in CATALOGS:
            self.assertTrue(self.cards.get(f"doc:{name}", {}).get("synonyms"), name)

    def test_research_phrases_are_found(self):
        for phrase, keys in REQUIRED.items():
            for key in keys:
                synonyms = {_norm(s) for s in self.cards.get(key, {}).get("synonyms", [])}
                self.assertIn(phrase, synonyms, f"«{phrase}» is not a synonym of {key}")

    def test_hidden_cards_are_service_ones(self):
        for key in ("report:Activity Log Report", "report:POS Event Log Report", "doc:Numbering Counter"):
            self.assertTrue(self.cards[key].get("hidden"), key)
        for key, card in self.cards.items():
            if card.get("hidden"):
                self.assertFalse(card.get("synonyms"), f"{key}: hidden card with synonyms")

    def test_no_model_vendor_names(self):
        text = json.dumps(self.cards, ensure_ascii=False).lower()
        for word in ("gemini", "openai", "gpt", "anthropic", "claude", "google"):
            self.assertNotIn(word, text)
