# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3118: short phrases in the simple mode «ФОП» open the pages of the mode without the model; the extended mode keeps its
objects; the chat does not fold on an answer that asks; the examples of the empty chat follow the mode.
Basis: the pages are the Ukrainian ФОП on the single tax (ПКУ розд. XIV, гл. 1 — п. 291.4 limit, п. 295 payment of the tax),
the ЄСВ is Закон 2464-VI ст. 4 (the fast path only routes, no posting)."""

import os
from datetime import date

import frappe
from frappe.beeone.ai import api as ai_api
from frappe.beeone.ai import parser, registry

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tests.base import BeeOneTestCase

# phrase -> the page of the mode it opens (no model)
PHRASES = {
    "банк": "fop-bank",
    "відкрий банк": "fop-bank",
    "декларація": "fop-reports",
    "подати декларацію": "fop-reports",
    "єсв": "fop-taxes",
    "єдиний податок": "fop-taxes",
    "відкрий єдиний податок": "fop-taxes",
    "акт": "fop-invoice",
    "виписка": "fop-bank",
    "рахунок": "fop-invoice",
    "відкрий рахунок": "fop-invoice",
    "сповіщення": "fop-notifications",
}
# the same phrases in the extended mode: bare names go on to the model (None), verbs open the object of the extended mode
EXTENDED = {
    "банк": None,
    "декларація": None,
    "єсв": None,
    "акт": None,
    "відкрий банк": ("ask", None),
    "відкрий єдиний податок": ("ask", None),
    "відкрий рахунок": ("ask", None),
}


class TestT3118FopPhrases(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(clear_settings_cache)
        self.mode(1)

    def mode(self, on):
        frappe.db.set_single_value("BeeOne Settings", "use_fop_mode", on)
        clear_settings_cache()

    def fast(self, phrase):
        return parser.fast_path(phrase, registry.cards_for_user(), {"type": "none"})

    def test_short_phrases_open_the_pages_of_the_mode(self):
        for phrase, page in PHRASES.items():
            answer = self.fast(phrase)
            self.assertIsNotNone(answer, phrase)
            self.assertEqual(answer["status"], "ok", phrase)
            self.assertEqual([(a["op"], a.get("page")) for a in answer["actions"]], [("open_page", page)], phrase)

    def test_paid_taxes_phrase_gives_way_to_the_page_not_to_the_report_of_the_extended_mode(self):
        cards = registry.cards_for_user()
        for phrase in ("скільки податків я сплатив цього року", "скільки податків я сплатив", "сплачені податки"):
            ids = [c["id"] for c in parser.candidate_cards(phrase, cards)]
            self.assertIn("page:fop-taxes", ids, phrase)
            for other in ("report:Unified Tax Calculation", "report:Budget Settlements Report", "doc:SSC Self Calculation"):
                self.assertNotIn(other, ids, f"{phrase}: {other}")

    def test_extended_mode_keeps_its_answers(self):
        self.mode(0)
        for phrase, expected in EXTENDED.items():
            answer = self.fast(phrase)
            if expected is None:
                self.assertIsNone(answer, phrase)
            else:
                self.assertEqual(answer["status"], expected[0], phrase)
                self.assertEqual(answer["actions"], [], phrase)
        # the extended objects are offered as before
        ids = [c["id"] for c in parser.candidate_cards("скільки податків я сплатив цього року", registry.cards_for_user())]
        self.assertIn("report:Unified Tax Calculation", ids)
        answer = self.fast("відкрий банк")
        self.assertEqual({c["name"] for c in answer["unresolved"][0]["candidates"]} & {"doc:Bank"}, {"doc:Bank"})
        self.assertNotIn("page:fop-bank", {c["name"] for c in answer["unresolved"][0]["candidates"]} - {"page:fop-bank"} | set())

    def test_this_year_resolves_to_the_year(self):
        field = {"name": "year", "type": "Int"}
        today = date(2026, 12, 26)
        self.assertEqual(parser.normalise_value(field, "цього року", today), (2026, None))
        self.assertEqual(parser.normalise_value(field, "минулого року", today), (2025, None))
        self.assertEqual(parser.normalise_value(field, "за 2024 рік", today), (2024, None))
        # a number field that is not a year keeps the old rule
        self.assertEqual(parser.normalise_value({"name": "qty", "type": "Int"}, "цього року", today)[1], {"text": "цього року", "candidates": []})

    def test_examples_follow_the_mode(self):
        simple = ai_api.bootstrap()["examples"]
        self.assertEqual(len(simple), 4)
        text = " ".join(simple).lower()
        for word in ("зарплат", "товар", "покупц", "salar", "goods", "customer"):
            self.assertNotIn(word, text)
        for word in ("заробив", "рахунок", "податк", "декларацію"):
            self.assertIn(word, text)
        self.mode(0)
        self.assertEqual(ai_api.bootstrap()["examples"], [frappe._(e) for e in ai_api.EXAMPLES])

    def test_chat_does_not_fold_on_an_answer_that_asks(self):
        import frappe as f

        path = os.path.join(os.path.dirname(f.__file__), "public/js/beeone/shell/assistant.js")
        with open(path, encoding="utf-8") as h:
            js = h.read()
        # step aside only for status ok and nothing unresolved in the raw answer (an unresolved value without candidates counts)
        self.assertIn('else if (r.status === "ok" && !(r.unresolved || []).length) step_aside(res)', js)
        self.assertNotIn("else if (!m.unresolved.length) step_aside(res)", js)
