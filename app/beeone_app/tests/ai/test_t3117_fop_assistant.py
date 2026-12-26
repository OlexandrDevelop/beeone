# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3117: the assistant in the simple mode «ФОП» — pages of the mode before the objects of the extended mode,
no stock/ledger checks in the list, titles (not identifiers) in the actions. The model is never called."""

import frappe
from frappe.beeone.ai import api as ai_api
from frappe.beeone.ai import parser, registry

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tests.base import BeeOneTestCase

# phrase of the user -> (page of the mode that must be found, the cards of the extended mode that must not be offered)
TOPICS = {
    "скільки податків я сплатив цього року": ("page:fop-taxes", ["report:Budget Settlements Report", "doc:Budget Settlement"]),
    "мої доходи за рік": ("page:fop-income", ["report:Income Book", "report:Income Expense Book", "doc:Tax Book Entry"]),
    "покажи декларації": ("page:fop-reports", ["page:regulated-reporting", "doc:Regulated Report"]),
    "виставити рахунок клієнту": ("page:fop-invoice", ["doc:Sales Invoice for Payment"]),
    "підключити банк": ("page:fop-bank", ["page:bank_exchange", "page:bank_statement"]),
    "налаштування": ("page:fop-settings", ["page:accounting-settings"]),
}
EXTENDED_CHECKS = {"Перевірка товарних залишків", "Перевірка розрахунків з контрагентами", "Неліквідні запаси (90+ днів)", "Експрес-перевірка ведення обліку"}


class TestT3117FopAssistant(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(clear_settings_cache)
        self.mode(1)

    def mode(self, on):
        frappe.db.set_single_value("BeeOne Settings", "use_fop_mode", on)
        clear_settings_cache()

    def offered(self, phrase):
        return [c["id"] for c in parser.candidate_cards(phrase, registry.cards_for_user())]

    def test_simple_mode_offers_the_page_of_the_mode_not_the_extended_object(self):
        for phrase, (page, extended) in TOPICS.items():
            ids = self.offered(phrase)
            self.assertIn(page, ids, phrase)
            for other in extended:
                self.assertNotIn(other, ids, f"{phrase}: {other}")

    def test_extended_mode_keeps_the_extended_objects(self):
        self.mode(0)
        self.assertIn("report:Budget Settlements Report", self.offered("скільки податків я сплатив цього року"))
        self.assertIn("page:regulated-reporting", self.offered("відкрий регламентовану звітність"))

    def test_fast_path_opens_the_page_of_the_mode(self):
        cards = registry.cards_for_user()
        for phrase, page in (("відкрий податки", "fop-taxes"), ("відкрий доходи", "fop-income"), ("відкрий налаштування", "fop-settings")):
            answer = parser.fast_path(phrase, cards, {"type": "none"})
            self.assertEqual(answer["status"], "ok", phrase)
            self.assertEqual([(a["op"], a["page"]) for a in answer["actions"]], [("open_page", page)], phrase)

    def test_an_explicit_name_of_an_extended_report_still_opens_it(self):
        answer = parser.fast_path("відкрий розрахунки з бюджетом", registry.cards_for_user(), {"type": "none"})
        self.assertEqual(answer["actions"][0]["report"], "Budget Settlements Report")

    def test_actions_carry_the_title_of_the_object_not_its_identifier(self):
        cards = {c["id"]: c for c in registry.cards_for_user()}
        message, actions = parser.open_actions(cards["page:fop-income"])
        self.assertIn(cards["page:fop-income"]["label"], message)
        self.assertEqual(actions[0]["page"], "fop-income")
        self.assertEqual(actions[0]["title"], cards["page:fop-income"]["label"])
        self.assertNotEqual(actions[0]["title"], "fop-income")
        for card_id in ("report:Budget Settlements Report", "doc:Budget Settlement"):
            _msg, acts = parser.open_actions(cards[card_id])
            self.assertEqual(acts[0]["title"], cards[card_id]["label"])

    def test_checks_list_has_no_extended_checks_in_the_simple_mode(self):
        labels = {c["label"] for c in ai_api.bootstrap()["checks"]}
        self.assertFalse(labels & EXTENDED_CHECKS, labels)
        self.mode(0)
        labels = {c["label"] for c in ai_api.bootstrap()["checks"]}
        self.assertTrue(EXTENDED_CHECKS <= labels, labels)
