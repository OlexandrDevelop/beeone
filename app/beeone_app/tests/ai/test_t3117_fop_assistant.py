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


class TestT3117ClientSources(BeeOneTestCase):
    """The chat of the shell (JS/SCSS of the core): sources are read, the browser is not started."""

    def read(self, path):
        import os

        import frappe as f

        root = os.path.join(os.path.dirname(f.__file__), "public")
        with open(os.path.join(root, path), encoding="utf-8") as h:
            return h.read()

    def test_chat_steps_aside_on_a_phone_only_after_an_opening_action_that_needs_nothing(self):
        js = self.read("js/beeone/shell/assistant.js")
        self.assertIn('res.opened && !res.error && !(res.rest || []).length && document.body.classList.contains("bo-compact")) close()', js)
        # the answer to a phrase, the button «Do it» and the choice of a card each step aside; a held or unresolved answer does not
        self.assertEqual(js.count("step_aside(res)"), 4)
        self.assertIn('else if (r.status === "ok" && !(r.unresolved || []).length) step_aside(res)', js)
        actions = self.read("js/beeone/shell/assistant_actions.js")
        self.assertIn('const OPENING = new Set(["open_list", "open_doc", "open_page", "open_report", "new_doc", "basis"])', actions)
        # the history stays: close() does not touch `chat`
        close_fn = js[js.index("export function close()"): js.index("export function toggle()")]
        self.assertNotIn("chat =", close_fn)

    def test_what_i_did_shows_titles_not_identifiers(self):
        actions = self.read("js/beeone/shell/assistant_actions.js")
        self.assertIn('__("Opened the page {0}", [a.title || (win && win.title) || __(a.page)])', actions)
        self.assertNotIn('__("Opened the page {0}", [a.page])', actions)
        self.assertIn('[a.title || __(a.report)]', actions)

    def test_heading_and_counter_fit_one_line_at_390_px(self):
        scss = self.read("scss/beeone/shell/_assistant.scss")
        head = scss[scss.index(".bo-ai-head h2"): scss.index(".bo-ai-mark")]
        self.assertIn("white-space: nowrap", head)
        self.assertIn("text-overflow: ellipsis", head)
        self.assertIn("Лишилось: 30", "Лишилось: {0}".replace("{0}", "30"))
        js = self.read("js/beeone/shell/assistant.js")
        self.assertIn('__("{0} questions left", [boot.remaining])', js)
