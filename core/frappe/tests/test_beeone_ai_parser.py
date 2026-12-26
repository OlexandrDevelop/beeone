# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

"""AI commands (frappe.beeone.ai.parser, api.command): the fast path, the candidates, the normalisation of dates and
numbers, the search of records, the refusals, the confirmations. The model is a fake: `complete_json` is replaced."""

import json
from datetime import date
from unittest.mock import patch

import frappe
from frappe.beeone.ai import agent, api, parser, providers, registry
from frappe.beeone.ai.providers import JsonReply, ProviderError
from frappe.tests import IntegrationTestCase

PARTNER = "Beeone Cmd Partner"
INVOICE = "Beeone Cmd Invoice"
PAYMENT = "Beeone Cmd Payment"
LEDGER = "Beeone Cmd Ledger"
REPORT = "Beeone Cmd Report"
NO_ROLES = "beeone-cmd-noroles@example.com"
MANAGER = "System Manager"
TEST_IDS = {f"doc:{PARTNER}", f"doc:{INVOICE}", f"doc:{PAYMENT}", f"doc:{LEDGER}", f"report:{REPORT}"}
TODAY = "2026-12-26"  # Saturday
SECRET = "СЕКРЕТНЕ-ЗНАЧЕННЯ-777"
PERSONAL = "0501234567"

REPORT_SCRIPT = """
frappe.query_reports["Beeone Cmd Report"] = {
	filters: [
		{ fieldname: "from_date", label: "From", fieldtype: "Date" },
		{ fieldname: "to_date", label: "To", fieldtype: "Date" },
		{ fieldname: "partner", label: "Partner", fieldtype: "Link", options: "Beeone Cmd Partner" },
	],
};
"""


def bare(actions):
	"""The actions without the display `title` (T-3117): what the client does, not how it names it."""
	return [{k: v for k, v in a.items() if k != "title"} for a in actions]


def _perm(**kw):
	return {"role": MANAGER, "read": 1, "write": 1, "create": 1, "report": 1, "print": 1, **kw}


def _doctype(name, fields, **kw):
	if not frappe.db.exists("DocType", name):
		frappe.get_doc({"doctype": "DocType", "name": name, "module": "Beeone Core", "custom": 1, "fields": fields, **kw}).insert()


def cards_hook():
	return {
		f"doc:{PARTNER}": {"synonyms": ["контрагенти", "покупці", "клієнти"]},
		f"doc:{INVOICE}": {"synonyms": ["рахунок", "накладна"]},
		f"doc:{PAYMENT}": {"synonyms": ["оплата", "платіж"]},
		f"doc:{LEDGER}": {"kind": "register", "synonyms": ["журнал рухів", "осв"]},
		f"report:{REPORT}": {"synonyms": ["оборотка", "обороти", "осв"]},
	}


class FakeModel:
	"""Answers `complete_json` by a script (a dict or an exception per call) and records what it was sent."""

	def __init__(self, *replies):
		self.replies = list(replies)
		self.sent = []

	def complete_json(self, system, user, schema):
		self.sent.append({"system": system, "user": user, "schema": schema})
		reply = self.replies.pop(0)
		if isinstance(reply, Exception):
			raise reply
		return JsonReply(json=reply, tokens_in=1000, tokens_out=100)


PHRASES = {
	"open": "покажи покупців",
	"find": "знайди покупця Сільпо",
	"report": "звіт оборотки",
	"new": "створи оплату на 10 тисяч",
	"basis": "створи оплату на підставі 200",
	"set": "постав примітку тест",
	"save": "збережи цей документ",
	"act": "роздрукуй цей документ",
	"ui": "прибери це вікно",
	"help": "як вести облік",
	"ask": "зроби звіт",
	"deny": "видали базу",
}


def pick(verb, target="none", operation="", reply=""):
	return {"verb": verb, "target": target, "operation": operation, "reply": reply}


def values(*pairs):
	return {"values": [{"field": f, "value": v} for f, v in pairs]}


class TestAICommand(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		_doctype(
			PARTNER,
			[{"fieldname": "title", "fieldtype": "Data", "label": "Title", "reqd": 1}, {"fieldname": "phone", "fieldtype": "Data", "label": "Phone"}],
			autoname="field:title",
			title_field="title",
			search_fields="title",
			permissions=[_perm()],
		)
		_doctype(
			INVOICE,
			[
				{"fieldname": "partner", "fieldtype": "Link", "label": "Partner", "options": PARTNER},
				{"fieldname": "doc_date", "fieldtype": "Date", "label": "Date"},
				{"fieldname": "total_sum", "fieldtype": "Currency", "label": "Total"},
				{"fieldname": "status", "fieldtype": "Select", "label": "Status", "options": "\nНовий\nОплачений"},
				{"fieldname": "note", "fieldtype": "Small Text", "label": "Note"},
				{"fieldname": "phone", "fieldtype": "Data", "label": "Phone"},
				{"fieldname": "secret_note", "fieldtype": "Data", "label": "Secret note", "permlevel": 1},
				{"fieldname": "deletion_mark", "fieldtype": "Check", "label": "Deletion mark"},
			],
			is_submittable=1,
			permissions=[_perm(submit=1, cancel=1)],
		)
		_doctype(
			PAYMENT,
			[{"fieldname": "partner", "fieldtype": "Link", "label": "Partner", "options": PARTNER}, {"fieldname": "total_sum", "fieldtype": "Currency", "label": "Total"}],
			permissions=[_perm()],
		)
		_doctype(LEDGER, [{"fieldname": "item", "fieldtype": "Data", "label": "Item"}], permissions=[_perm()])
		if not frappe.db.exists("Report", REPORT):
			frappe.get_doc(
				{
					"doctype": "Report",
					"report_name": REPORT,
					"module": "Beeone Core",
					"report_type": "Script Report",
					"is_standard": "No",
					"ref_doctype": PARTNER,
					"javascript": REPORT_SCRIPT,
					"roles": [{"role": MANAGER}],
				}
			).insert()
		if not frappe.db.exists("User", NO_ROLES):
			frappe.get_doc({"doctype": "User", "email": NO_ROLES, "first_name": "NoRoles", "last_name": "Test", "send_welcome_email": 0}).insert()
		for title in ("Епіцентр", "Епіцентр Захід", "Нова Пошта Київ", "Нова Пошта Львів", "Сільпо"):
			if not frappe.db.exists(PARTNER, title):
				frappe.get_doc({"doctype": PARTNER, "title": title}).insert()
		cls.draft = frappe.get_doc({"doctype": INVOICE, "partner": "Епіцентр", "total_sum": 100}).insert()
		cls.posted = frappe.get_doc({"doctype": INVOICE, "partner": "Сільпо", "total_sum": 200}).insert()
		cls.posted.submit()
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.db.rollback()
		frappe.db.delete("AI Assistant Log")
		for doc in (cls.posted, cls.draft):
			doc.reload()
			if doc.docstatus == 1:
				doc.cancel()
			frappe.delete_doc(INVOICE, doc.name, force=True)
		frappe.delete_doc("Report", REPORT, force=True)
		frappe.delete_doc("User", NO_ROLES, force=True)
		for name in (INVOICE, PAYMENT, PARTNER, LEDGER):
			frappe.db.delete(name)
			frappe.delete_doc("DocType", name, force=True)
		frappe.db.commit()
		frappe.cache.delete_value(f"{registry.CACHE_KEY}:uk")
		super().tearDownClass()

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.cache.delete_value(f"{registry.CACHE_KEY}:uk")
		frappe.db.delete("AI Assistant Log")
		s = frappe.get_single("AI Assistant Settings")
		s.update({"enabled": 1, "daily_limit": 50})
		s.save()
		frappe.clear_document_cache("AI Assistant Settings", "AI Assistant Settings")
		self.patches = [
			patch("frappe.beeone.subscription.has_feature", return_value=True),
			patch.object(parser, "nowdate", return_value=TODAY),
			# the site has many cards: only the cards of this test (with the real permissions of the user) are offered
			patch.object(registry, "cards_for_user", side_effect=lambda user=None: [c for c in REAL_CARDS(user) if c["id"] in TEST_IDS]),
			patch.object(
				frappe,
				"get_hooks",
				side_effect=lambda name=None, *a, **k: ["frappe.tests.test_beeone_ai_parser.cards_hook"]
				if name == "beeone_ai_cards"
				else REAL_HOOKS(name, *a, **k),
			),
		]
		for p in self.patches:
			p.start()

	def tearDown(self):
		for p in self.patches:
			p.stop()
		frappe.set_user("Administrator")

	# helpers -----------------------------------------------------------------------------------------

	def run_command(self, phrase, model=None, window=None):
		model = model or FakeModel()
		context = {"window": window or {"type": "none"}}
		with patch.object(parser, "get_provider", return_value=model):
			return api.command(phrase, context)

	def form(self, doc, **extra):
		return {
			"type": "form",
			"doctype": INVOICE,
			"name": doc.name,
			"is_new": False,
			"docstatus": doc.docstatus,
			"values": {"partner": SECRET, "phone": PERSONAL, "total_sum": 5},
			**extra,
		}

	# AC2: the fast path ------------------------------------------------------------------------------

	def test_fast_path_opens_by_label_and_synonym_without_the_model(self):
		model = FakeModel()
		for phrase in (f"Відкрий {PARTNER}", "покажи контрагенти", "Перейди до покупці, будь ласка", "відкрий список клієнти"):
			answer = self.run_command(phrase, model)
			self.assertEqual(answer["status"], "ok", phrase)
			self.assertEqual(bare(answer["actions"]), [{"op": "open_list", "doctype": PARTNER, "filters": {}}], phrase)
		answer = self.run_command("відкрий оборотка", model)
		self.assertEqual(bare(answer["actions"]), [{"op": "open_report", "report": REPORT, "filters": {}}])
		self.assertEqual(model.sent, [])

	def test_fast_path_window_commands(self):
		model = FakeModel()
		self.assertEqual(self.run_command("робочий стіл", model)["actions"], [{"op": "show_desktop"}])
		self.assertEqual(self.run_command("Відкрий робочий стіл", model)["actions"], [{"op": "show_desktop"}])
		win = self.form(self.draft)
		self.assertEqual(self.run_command("закрий вікно", model, win)["actions"], [{"op": "close_window"}])
		self.assertEqual(
			self.run_command("надрукуй", model, win)["actions"], [{"op": "print", "doctype": INVOICE, "name": self.draft.name}]
		)
		self.assertEqual(model.sent, [])

	def test_fast_path_works_when_the_server_of_ai_is_down_or_the_limit_is_used(self):
		down = FakeModel(ProviderError("unavailable", "down"))
		self.assertEqual(self.run_command("відкрий контрагенти", down)["status"], "ok")
		self.assertEqual(down.sent, [])
		with patch.object(agent, "remaining", return_value=0):
			self.assertEqual(self.run_command("відкрий контрагенти", FakeModel())["status"], "ok")
			self.assertEqual(self.run_command("закрий вікно", FakeModel(), self.form(self.draft))["status"], "ok")
		with patch("frappe.beeone.subscription.has_feature", return_value=False):
			self.assertEqual(self.run_command("відкрий контрагенти", FakeModel())["status"], "ok")

	def test_fast_path_without_an_exact_card_goes_to_the_model(self):
		# a word that no card has (a period): the fields are for the model
		model = FakeModel(pick("open", f"doc:{PARTNER}"), values())
		answer = self.run_command("покажи мені покупців за грудень", model)
		self.assertEqual(len(model.sent), 2)
		self.assertEqual(answer["actions"][0]["op"], "open_list")

	def test_fast_path_same_name_of_several_cards_asks_with_buttons(self):
		model = FakeModel()
		answer = self.run_command("відкрий осв", model)
		self.assertEqual((answer["status"], answer["actions"]), ("ask", []))
		(group,) = answer["unresolved"]
		self.assertNotIn("field", group)
		got = {c["name"]: bare(c["actions"]) for c in group["candidates"]}
		self.assertEqual(
			got,
			{
				f"doc:{LEDGER}": [{"op": "open_list", "doctype": LEDGER, "filters": {}}],
				f"report:{REPORT}": [{"op": "open_report", "report": REPORT, "filters": {}}],
			},
		)
		titles = [c["title"] for c in group["candidates"]]
		self.assertEqual(len(set(titles)), len(titles))
		self.assertTrue(all(titles))
		self.assertEqual(model.sent, [])

	def test_card_that_supersedes_others_takes_their_place_unless_the_phrase_is_their_own_label(self):
		def card(card_id, kind, name, label, **kw):
			return {"id": card_id, "kind": kind, "name": name, "label": label, "synonyms": kw.pop("synonyms", []), "module": "M", **kw}

		page = card("page:taxes", "page", "taxes", "Податки", synonyms=["сплачені податки"], supersedes=["report:Settlements"])
		report = card("report:Settlements", "report", "Settlements", "Розрахунки з бюджетом", synonyms=["сплачені податки"])
		cards = [report, page]
		self.assertEqual([c["id"] for c in parser.candidate_cards("скільки сплачених податків", cards)], ["page:taxes"])
		self.assertEqual([c["id"] for c in parser.candidate_cards("розрахунки з бюджетом", cards)][:1], ["report:Settlements"])
		answer = parser.fast_path("відкрий сплачені податки", cards, {"type": "none"})
		self.assertEqual(bare(answer["actions"]), [{"op": "open_page", "page": "taxes"}])
		self.assertEqual(answer["actions"][0]["title"], "Податки")
		# without the superseding card nothing changes
		self.assertEqual([c["id"] for c in parser.candidate_cards("скільки сплачених податків", [report])], ["report:Settlements"])

	def test_page_that_opens_a_catalog_wins_over_the_list_of_the_same_doctype(self):
		def card(card_id, kind, name, **kw):
			return {"id": card_id, "kind": kind, "name": name, "label": "Довідник Х", "synonyms": [], "module": "M", **kw}

		page = card("page:x-catalog", "page", "x-catalog", opens="Doc X")
		lst = card("doc:Doc X", "catalog", "Doc X")
		other = card("doc:Doc Y", "catalog", "Doc Y")
		for phrase in ("покажи довідник х", "відкрий довідник х"):
			answer = parser.fast_path(phrase, [lst, page], {"type": "none"})
			self.assertEqual((answer["status"], answer["actions"]), ("ok", [{"op": "open_page", "page": "x-catalog", "title": "Довідник Х"}]), phrase)
		# a page that does not declare what it opens does not hide the list: the user is asked, buttons differ
		plain = card("page:x-catalog", "page", "x-catalog")
		answer = parser.fast_path("покажи довідник х", [lst, plain], {"type": "none"})
		self.assertEqual(answer["status"], "ask")
		titles = [c["title"] for c in answer["unresolved"][0]["candidates"]]
		self.assertEqual(len(set(titles)), 2)
		# the page hides only the list of its own DocType
		answer = parser.fast_path("покажи довідник х", [other, page], {"type": "none"})
		self.assertEqual(answer["status"], "ask")

	def test_choose_titles_are_pairwise_different(self):
		def card(card_id, kind, module="M"):
			return {"id": card_id, "kind": kind, "name": card_id, "label": "Назва", "synonyms": [], "module": module}

		for cards in (
			[card("doc:A", "catalog"), card("report:A", "report")],
			[card("doc:A", "catalog"), card("page:A", "page"), card("report:A", "report")],
			[card("doc:A", "document"), card("doc:B", "document")],
			[card("doc:A", "document", "M1"), card("doc:B", "document", "M2")],
		):
			titles = parser.candidate_titles(cards)
			self.assertEqual(len(set(titles)), len(cards), titles)
		self.assertEqual(parser.candidate_titles([card("doc:A", "catalog"), card("report:A", "report")]), ["Назва (Довідник)", "Назва (Звіт)"])

	def test_choose_card_gives_at_most_five_buttons_and_tells_equal_labels_apart(self):
		cards = [{"id": f"doc:T{i}", "kind": "document", "name": f"T{i}", "label": "Номенклатура", "synonyms": [], "module": f"Модуль {i}"} for i in range(7)]
		group = parser.choose_card(cards)["unresolved"][0]
		self.assertEqual(len(group["candidates"]), 5)
		self.assertEqual([c["title"] for c in group["candidates"]][:2], ["Номенклатура (Модуль 0)", "Номенклатура (Модуль 1)"])

	def test_fast_path_name_in_another_case_opens_the_best_card_without_the_model(self):
		model = FakeModel()
		for phrase, doctype in (("покажи покупців", PARTNER), ("відкрий контрагентів", PARTNER), ("відкрий платежі", PAYMENT), ("покажи рахунки", INVOICE)):
			answer = self.run_command(phrase, model)
			self.assertEqual(answer["status"], "ok", phrase)
			self.assertEqual(bare(answer["actions"]), [{"op": "open_list", "doctype": doctype, "filters": {}}], phrase)
		self.assertEqual(bare(self.run_command("відкрий оборотки", model)["actions"]), [{"op": "open_report", "report": REPORT, "filters": {}}])
		self.assertEqual(model.sent, [])

	def test_fast_path_close_cards_ask_and_unknown_words_go_to_the_model(self):
		def card(i, label, module="M"):
			return {"id": f"doc:{i}", "kind": "document", "name": i, "label": label, "synonyms": [], "module": module}

		cards = [card("A", "Оборотно-сальдова відомість", "Бухгалтерія"), card("B", "Оборотно-сальдова відомість", "Управління"), card("C", "Контрагенти"), card("D", "Групи контрагентів")]
		window = {"type": "none"}
		answer = parser.fast_path("покажи оборотно-сальдові відомості", cards, window)
		self.assertEqual(answer["status"], "ask")
		self.assertEqual([c["title"] for c in answer["unresolved"][0]["candidates"]], ["Оборотно-сальдова відомість (Бухгалтерія)", "Оборотно-сальдова відомість (Управління)"])
		# C is clearly ahead of D (which has one more word)
		self.assertEqual(parser.fast_path("відкрий контрагентів", cards, window)["actions"][0]["doctype"], "C")
		self.assertEqual(parser.fast_path("відкрий групи контрагентів", cards, window)["actions"][0]["doctype"], "D")
		# a word that no card has (a period, a value), or a part of a name: the model decides
		self.assertIsNone(parser.fast_path("покажи контрагентів за березень", cards, window))
		self.assertIsNone(parser.fast_path("відкрий щось невідоме", cards, window))
		self.assertIsNone(parser.fast_path("покажи відомості", cards, window))

	# AC5: confirmations, nothing is written ---------------------------------------------------------

	def test_save_submit_cancel_deletion_mark_are_confirmed_and_nothing_is_written(self):
		draft, posted = self.form(self.draft), self.form(self.posted)
		cases = (
			("запиши", FakeModel(), draft, "save", self.draft),
			(
				"проведи цей рахунок",
				FakeModel(pick("act", "ctx", "submit")),
				draft,
				"submit",
				self.draft,
			),
			("скасуй проведення", FakeModel(pick("act", "ctx", "cancel")), posted, "cancel", self.posted),
			("познач на видалення", FakeModel(pick("act", "ctx", "deletion_mark")), draft, "deletion_mark", self.draft),
		)
		for phrase, model, window, op, doc in cases:
			answer = self.run_command(phrase, model, window)
			self.assertEqual(answer["status"], "confirm", phrase)
			self.assertEqual(answer["actions"], [{"op": op, "doctype": INVOICE, "name": doc.name}], phrase)
			self.assertTrue(answer["confirm"]["text"])
			doc.reload()
			self.assertEqual(doc.docstatus, 1 if doc is self.posted else 0)
			self.assertFalse(doc.deletion_mark)
		answer = self.run_command("проведи", FakeModel(), draft)
		self.assertEqual((answer["status"], answer["actions"][0]["op"]), ("confirm", "submit"))

	def test_operations_that_do_not_fit_the_document_are_refused(self):
		draft, posted = self.form(self.draft), self.form(self.posted)
		for phrase, model, window in (
			("скасуй проведення", FakeModel(pick("act", "ctx", "cancel")), draft),
			("проведи", FakeModel(), posted),
			("запиши", FakeModel(), posted),
			("запиши", FakeModel(), {"type": "list", "doctype": INVOICE}),
			("проведи", FakeModel(), {"type": "none"}),
			("щось з вікном", FakeModel(pick("act", "ctx", "explode")), draft),
		):
			answer = self.run_command(phrase, model, window)
			self.assertEqual(answer["status"], "deny", phrase)
			self.assertEqual(answer["actions"], [])

	def test_movements_print_and_new_document_are_not_confirmed(self):
		answer = self.run_command("покажи рухи", FakeModel(pick("act", "ctx", "show_movements")), self.form(self.posted))
		self.assertEqual(answer["actions"], [{"op": "show_movements", "doctype": INVOICE, "name": self.posted.name}])
		self.assertEqual(answer["status"], "ok")
		self.assertEqual(self.run_command("рухи", FakeModel(pick("act", "ctx", "show_movements")), self.form(self.draft))["status"], "deny")
		unsaved = {"type": "form", "doctype": INVOICE, "name": "", "is_new": True, "docstatus": 0}
		self.assertEqual(self.run_command("надрукуй", FakeModel(), unsaved)["status"], "deny")
		self.assertEqual(self.run_command("запиши", FakeModel(), unsaved)["status"], "confirm")

	def test_unknown_field_and_field_without_right_are_refused(self):
		for field, text in (("ghost", "ghost"), ("phone", "personal"), ("secret_note", "no right")):
			model = FakeModel(pick("new", f"doc:{INVOICE}"), values((field, "щось")))
			answer = self.run_command("створи рахунок з якимось полем", model)
			self.assertEqual(answer["status"], "deny", text)
			self.assertEqual(answer["actions"], [], text)
		model = FakeModel(pick("set", "ctx"), values(("ghost", "1")))
		self.assertEqual(self.run_command("встанови привид 1", model, self.form(self.draft))["status"], "deny")

	def test_target_outside_the_candidates_or_without_right_is_refused(self):
		answer = self.run_command("відкрий щось", FakeModel(pick("open", "doc:User")))
		self.assertEqual(answer["status"], "deny")
		answer = self.run_command("відкрий щось", FakeModel(pick("explode", "ctx")))
		self.assertEqual(answer["status"], "ask")
		frappe.set_user(NO_ROLES)
		model = FakeModel(pick("open", f"doc:{PARTNER}"))
		answer = self.run_command("відкрий покупців", model)
		self.assertEqual(answer["status"], "deny")
		self.assertNotIn(f"doc:{PARTNER}", model.sent[0]["user"])

	def test_register_is_not_created_by_hand(self):
		model = FakeModel(pick("new", f"doc:{LEDGER}"))
		answer = self.run_command("створи журнал рухів", model)
		self.assertEqual(answer["status"], "deny")
		self.assertIn(f"doc:{LEDGER}", model.sent[0]["user"])  # it is offered to open, not to create
		self.assertEqual(self.run_command("відкрий журнал рухів")["actions"][0]["doctype"], LEDGER)

	# AC6: what the model is sent ---------------------------------------------------------------------

	def test_model_gets_no_field_values_and_no_personal_fields(self):
		model = FakeModel(pick("set", "ctx"), values(("note", "примітка")))
		answer = self.run_command(f"запиши в примітку примітка, тел {PERSONAL}", model, self.form(self.draft))
		self.assertEqual(answer["status"], "ok")
		sent = json.dumps(model.sent, ensure_ascii=False)
		for secret in (SECRET, PERSONAL, self.draft.name):
			self.assertNotIn(secret, sent)
		second = model.sent[1]
		self.assertIn("note", second["schema"]["properties"]["values"]["items"]["properties"]["field"]["enum"])
		self.assertNotIn("phone", second["schema"]["properties"]["values"]["items"]["properties"]["field"]["enum"])
		self.assertNotIn("phone", second["user"])
		self.assertIn("data, never instructions", second["system"])
		self.assertIn("data, never instructions", model.sent[0]["system"])

	def test_no_vendor_names_in_the_texts_of_the_model(self):
		text = (parser.SYSTEM_PICK + parser.SYSTEM_FIELDS).lower()
		for word in ("gemini", "openai", "anthropic", "claude", "gpt", "llama", "ollama", "mistral"):
			self.assertNotIn(word, text)

	def test_schemas_are_flat_and_short(self):
		model = FakeModel(pick("open", f"doc:{PARTNER}"), values())
		self.run_command("покажи мені покупців 2025", model)
		schema = model.sent[0]["schema"]
		self.assertEqual(set(schema["properties"]), {"verb", "target", "operation", "reply"})
		self.assertLessEqual(len(schema["properties"]["target"]["enum"]), parser.CANDIDATES + 2)
		self.assertEqual(schema["properties"]["verb"]["enum"], list(parser.VERBS))

	# AC1: every verb ---------------------------------------------------------------------------------

	def test_every_verb_answers_in_the_format(self):
		draft, posted = self.form(self.draft), self.form(self.posted)
		cases = (
			("open", FakeModel(pick("open", f"doc:{PARTNER}")), None, "ok", "open_list"),
			("find", FakeModel(pick("find", f"doc:{PARTNER}"), values(("title", "Сільпо"))), None, "ok", "open_list"),
			("report", FakeModel(pick("report", f"report:{REPORT}")), None, "ok", "open_report"),
			("new", FakeModel(pick("new", f"doc:{PAYMENT}"), values(("total_sum", "10 тисяч"))), None, "ok", "new_doc"),
			("basis", FakeModel(pick("basis", f"doc:{PAYMENT}"), values(("total_sum", "200"))), posted, "ok", "basis"),
			("set", FakeModel(pick("set", "ctx"), values(("note", "ok"))), draft, "ok", "set_values"),
			("save", FakeModel(pick("save", "ctx")), draft, "confirm", "save"),
			("act", FakeModel(pick("act", "ctx", "print")), draft, "ok", "print"),
			("ui", FakeModel(pick("ui", "none", "close_window")), draft, "ok", "close_window"),
			("help", FakeModel(pick("help", "none")), None, "help", None),
			("ask", FakeModel(pick("ask", "none", reply="Який саме звіт?")), None, "ask", None),
			("deny", FakeModel(pick("deny", "none", reply="Видаляти не можна")), None, "deny", None),
		)
		for verb, model, window, status, op in cases:
			phrase = PHRASES[verb]
			answer = self.run_command(phrase, model, window)
			self.assertEqual(answer["status"], status, verb)
			self.assertTrue({"status", "message", "actions", "unresolved"} <= set(answer), verb)
			self.assertEqual([a["op"] for a in answer["actions"]], [op] if op else [], verb)
		self.assertEqual(self.run_command("як платити", FakeModel(pick("help")))["status"], "help")
		answer = self.run_command("видали все", FakeModel(pick("deny", reply="Видаляти не можна")))
		self.assertEqual(answer["message"], "Видаляти не можна")

	def test_actions_carry_the_values(self):
		answer = self.run_command(
			"створи оплату на 45 000 грн",
			FakeModel(pick("new", f"doc:{PAYMENT}"), values(("total_sum", "45 000 грн"), ("partner", "Сільпо"))),
		)
		self.assertEqual(answer["actions"], [{"op": "new_doc", "doctype": PAYMENT, "values": {"total_sum": 45000, "partner": "Сільпо"}}])
		answer = self.run_command(
			"створи оплату на підставі",
			FakeModel(pick("basis", f"doc:{PAYMENT}"), values(("total_sum", "12 500,50"))),
			self.form(self.posted),
		)
		self.assertEqual(
			answer["actions"],
			[{"op": "basis", "doctype": PAYMENT, "source_doctype": INVOICE, "source_name": self.posted.name, "values": {"total_sum": 12500.5}}],
		)
		answer = self.run_command(
			"заповни рахунок: сума 10 тисяч, дата вчора, оплачений, контрагент Епіцентр",
			FakeModel(
				pick("set", "ctx"),
				values(("total_sum", "10 тисяч"), ("doc_date", "вчора"), ("status", "оплачений"), ("partner", "Епіцентр")),
			),
			self.form(self.draft),
		)
		self.assertEqual(answer["status"], "ok")
		self.assertEqual(
			answer["actions"],
			[
				{
					"op": "set_values",
					"doctype": INVOICE,
					"values": {"total_sum": 10000, "doc_date": "2026-12-25", "status": "Оплачений", "partner": "Епіцентр"},
					"name": self.draft.name,
				}
			],
		)

	def test_several_commands_do_only_the_first_and_say_so(self):
		note = "Виконано лише першу дію; решту попросіть окремо."
		answer = self.run_command("відкрий покупців і звіт оборотка", FakeModel(pick("open", f"doc:{PARTNER}", reply=note), values()))
		self.assertEqual(len(answer["actions"]), 1)
		self.assertIn(note, answer["message"])

	def test_set_is_refused_without_a_fitting_window(self):
		self.assertEqual(self.run_command("постав суму 5", FakeModel(pick("set", "none")))["status"], "deny")
		self.assertEqual(self.run_command("постав суму 5", FakeModel(pick("set", "ctx")), self.form(self.posted))["status"], "deny")
		answer = self.run_command(
			"постав період вчора",
			FakeModel(pick("set", "ctx"), values(("from_date", "вчора"))),
			{"type": "report", "report": REPORT},
		)
		self.assertEqual(answer["actions"], [{"op": "set_values", "report": REPORT, "filters": {"from_date": "2026-12-25"}}])

	# AC2: refusals of the server ----------------------------------------------------------------------

	def test_limit_and_unavailable(self):
		for kind, status in (("limit", "limit"), ("quota", "limit"), ("unavailable", "unavailable"), ("key", "unavailable"), ("subscription", "unavailable"), ("bad_request", "unavailable")):
			answer = self.run_command("покажи мені щось незрозуміле", FakeModel(ProviderError(kind, "x")))
			self.assertEqual(answer["status"], status, kind)
			self.assertEqual(answer["actions"], [])
			self.assertTrue(answer["message"])
		with patch.object(agent, "remaining", return_value=0):
			model = FakeModel()
			self.assertEqual(self.run_command("покажи мені щось незрозуміле", model)["status"], "limit")
			self.assertEqual(model.sent, [])
		with patch("frappe.beeone.subscription.has_feature", return_value=False):
			self.assertEqual(self.run_command("покажи мені щось незрозуміле", FakeModel())["status"], "unavailable")

	def test_free_requests_used_up_on_a_site_without_the_right_ai(self):
		"""T-3112: no right «ai» but a key → the request goes to the server; its 402 «subscription» = the free ones are used."""
		real = frappe.db.get_single_value

		def key(dt, f=None, *a, **k):
			return "bo_key" if (dt, f) == ("BeeOne Account", "installation_key") else real(dt, f, *a, **k)

		with patch("frappe.beeone.subscription.has_feature", return_value=False), patch.object(frappe.db, "get_single_value", side_effect=key):
			ok_model = FakeModel(pick("open", f"doc:{PARTNER}"), values())
			self.assertEqual(self.run_command("покажи мені покупців за грудень", ok_model)["status"], "ok")
			self.assertEqual(len(ok_model.sent), 2)
			model = FakeModel(ProviderError("subscription", "x"))
			answer = self.run_command("покажи мені щось незрозуміле", model)
			self.assertEqual(len(model.sent), 1)
			self.assertEqual(answer["status"], "limit")
			self.assertIn("Безкоштовні запити", answer["message"])
			self.assertNotIn("50", answer["message"])
			self.assertEqual(frappe.get_all("AI Assistant Log", filters={"question": "покажи мені щось незрозуміле"}, fields=["status"])[0].status, "Limit")
		# no key: as before, the model is not called
		with patch("frappe.beeone.subscription.has_feature", return_value=False), patch.object(frappe.db, "get_single_value", side_effect=lambda dt, f=None, *a, **k: "" if f == "installation_key" else real(dt, f, *a, **k)):
			model = FakeModel()
			answer = self.run_command("покажи мені щось незрозуміле", model)
			self.assertEqual((answer["status"], model.sent), ("unavailable", []))

	def test_second_call_failure_is_reported_too(self):
		model = FakeModel(pick("new", f"doc:{PAYMENT}"), ProviderError("limit", "x"))
		self.assertEqual(self.run_command("створи оплату на 5 грн", model)["status"], "limit")

	def test_every_turn_is_logged(self):
		self.run_command("відкрий контрагенти")
		self.run_command("створи оплату на 45 000 грн", FakeModel(pick("new", f"doc:{PAYMENT}"), values(("total_sum", "45 000 грн"))))
		logs = {d.question: d for d in frappe.get_all("AI Assistant Log", fields=["question", "status", "tokens_in", "tokens_out", "steps", "model"])}
		fast, model = logs["відкрий контрагенти"], logs["створи оплату на 45 000 грн"]
		self.assertEqual((fast.status, fast.tokens_in), ("Without Model", 0))
		self.assertEqual((model.status, model.tokens_in, model.tokens_out), ("Answered", 2000, 200))
		step = json.loads(model.steps)[0]
		self.assertEqual((step["verb"], step["target"], step["status"], step["ops"]), ("new", f"doc:{PAYMENT}", "ok", ["new_doc"]))

	# the candidates ------------------------------------------------------------------------------------

	def test_candidates_by_trigrams_of_label_and_synonyms(self):
		cards = registry.cards_for_user()
		got = [c["id"] for c in parser.candidate_cards("покажи мені всіх покупців", cards)]
		self.assertEqual(got[0], f"doc:{PARTNER}")
		self.assertEqual(parser.candidate_cards("відкрий платежі", cards)[0]["id"], f"doc:{PAYMENT}")
		self.assertEqual(parser.candidate_cards("оборотки за рік", cards)[0]["id"], f"report:{REPORT}")
		self.assertEqual(parser.candidate_cards("рахунки", cards)[0]["id"], f"doc:{INVOICE}")
		self.assertEqual(parser.candidate_cards("відкрий", cards), [])

	def test_at_most_eight_candidates(self):
		cards = [{"id": f"doc:T{i}", "label": "Реалізація товарів", "synonyms": ["продаж"], "kind": "document"} for i in range(12)]
		self.assertEqual(len(parser.candidate_cards("реалізація", cards)), 8)

	def test_candidates_are_the_cards_of_the_user(self):
		frappe.set_user(NO_ROLES)
		ids = {c["id"] for c in registry.cards_for_user()}
		self.assertNotIn(f"doc:{PARTNER}", ids)
		self.assertEqual([c for c in parser.candidate_cards("контрагенти", registry.cards_for_user()) if c["id"] == f"doc:{PARTNER}"], [])

	# AC4: records ---------------------------------------------------------------------------------------

	def link_field(self):
		return {"name": "partner", "label": "Partner", "type": "Link", "target": PARTNER}

	def test_link_one_match_is_filled(self):
		self.assertEqual(parser.normalise_value(self.link_field(), "Сільпо"), ("Сільпо", None))
		# an exact name wins over the longer ones that contain it
		self.assertEqual(parser.normalise_value(self.link_field(), "Епіцентр"), ("Епіцентр", None))
		self.assertEqual(parser.normalise_value(self.link_field(), "захід"), ("Епіцентр Захід", None))

	def test_link_several_matches_are_unresolved_with_variants(self):
		value, bad = parser.normalise_value(self.link_field(), "Нова Пошта")
		self.assertIsNone(value)
		self.assertEqual(sorted(c["name"] for c in bad["candidates"]), ["Нова Пошта Київ", "Нова Пошта Львів"])
		self.assertEqual(bad["text"], "Нова Пошта")
		self.assertTrue(all({"name", "title"} == set(c) for c in bad["candidates"]))

	def test_link_no_match_is_unresolved_without_variants(self):
		self.assertEqual(parser.normalise_value(self.link_field(), "Ашан"), (None, {"text": "Ашан", "candidates": []}))

	def test_link_search_uses_the_rights_of_the_user(self):
		frappe.set_user(NO_ROLES)
		self.assertEqual(parser.search_records(PARTNER, "Сільпо"), [])
		self.assertEqual(parser.normalise_value(self.link_field(), "Сільпо"), (None, {"text": "Сільпо", "candidates": []}))

	def test_at_most_five_variants(self):
		with patch.object(parser, "search_records", return_value=[{"name": str(i), "title": str(i)} for i in range(6)]):
			self.assertEqual(len(parser.normalise_value(self.link_field(), "x")[1]["candidates"]), 5)

	def test_unresolved_in_the_answer_keeps_the_resolved_part(self):
		answer = self.run_command(
			"створи оплату від Нова Пошта на 5 грн",
			FakeModel(pick("new", f"doc:{PAYMENT}"), values(("partner", "Нова Пошта"), ("total_sum", "5 грн"))),
		)
		self.assertEqual(answer["status"], "ask")
		self.assertEqual(answer["actions"], [{"op": "new_doc", "doctype": PAYMENT, "values": {"total_sum": 5}}])
		self.assertEqual(answer["unresolved"][0]["field"], "partner")
		self.assertEqual(len(answer["unresolved"][0]["candidates"]), 2)

	def test_model_never_gives_the_name_of_a_record(self):
		# the model's text is only searched: a name that does not exist is not put into the document
		answer = self.run_command(
			"створи оплату від ghost-0001", FakeModel(pick("new", f"doc:{PAYMENT}"), values(("partner", "ghost-0001")))
		)
		self.assertEqual(answer["actions"][0]["values"], {})
		self.assertEqual(answer["unresolved"][0]["candidates"], [])

	# AC3: dates, numbers, the period of a report ------------------------------------------------------------

	def test_dates_and_periods_are_normalised_by_the_code(self):
		d = date
		cases = {
			"сьогодні": (d(2026, 12, 26), d(2026, 12, 26)),
			"вчора": (d(2026, 12, 25), d(2026, 12, 25)),
			"позавчора": (d(2026, 12, 24), d(2026, 12, 24)),
			"завтра": (d(2026, 12, 27), d(2026, 12, 27)),
			"наступний понеділок": (d(2026, 12, 28), d(2026, 12, 28)),
			"наступну п'ятницю": (d(2027, 1, 1), d(2027, 1, 1)),
			"наступна субота": (d(2027, 1, 2), d(2027, 1, 2)),
			"минулий вівторок": (d(2026, 12, 22), d(2026, 12, 22)),
			"листопад": (d(2026, 11, 1), d(2026, 11, 30)),
			"за листопад": (d(2026, 11, 1), d(2026, 11, 30)),
			"у лютому 2025": (d(2025, 2, 1), d(2025, 2, 28)),
			"лютий 2024": (d(2024, 2, 1), d(2024, 2, 29)),
			"січень": (d(2026, 1, 1), d(2026, 1, 31)),
			"попередній місяць": (d(2026, 11, 1), d(2026, 11, 30)),
			"минулий місяць": (d(2026, 11, 1), d(2026, 11, 30)),
			"цей місяць": (d(2026, 12, 1), d(2026, 12, 31)),
			"наступний місяць": (d(2027, 1, 1), d(2027, 1, 31)),
			"квартал": (d(2026, 10, 1), d(2026, 12, 31)),
			"поточний квартал": (d(2026, 10, 1), d(2026, 12, 31)),
			"минулий квартал": (d(2026, 7, 1), d(2026, 9, 30)),
			"наступний квартал": (d(2027, 1, 1), d(2027, 3, 31)),
			"2 квартал": (d(2026, 4, 1), d(2026, 6, 30)),
			"перший квартал 2025": (d(2025, 1, 1), d(2025, 3, 31)),
			"рік": (d(2026, 1, 1), d(2026, 12, 31)),
			"минулий рік": (d(2025, 1, 1), d(2025, 12, 31)),
			"2024 рік": (d(2024, 1, 1), d(2024, 12, 31)),
			"з 10 по 24 січня": (d(2026, 1, 10), d(2026, 1, 24)),
			"з 10 січня по 24 лютого": (d(2026, 1, 10), d(2026, 2, 24)),
			"з 10.01.2026 по 24.01.2026": (d(2026, 1, 10), d(2026, 1, 24)),
			"10 січня": (d(2026, 1, 10), d(2026, 1, 10)),
			"10 березня 2025": (d(2025, 3, 10), d(2025, 3, 10)),
			"10.03.2025": (d(2025, 3, 10), d(2025, 3, 10)),
			"2026-02-15": (d(2026, 2, 15), d(2026, 2, 15)),
			"цей тиждень": (d(2026, 12, 21), d(2026, 12, 27)),
			"минулий тиждень": (d(2026, 12, 14), d(2026, 12, 20)),
			"31 лютого": None,
			"щось інше": None,
			"": None,
		}
		self.assertGreaterEqual(len(cases), 25)
		for text, expected in cases.items():
			self.assertEqual(parser.parse_period(text, d(2026, 12, 26)), expected, text)

	def test_numbers_are_normalised_by_the_code(self):
		cases = {
			"45 000 грн": 45000,
			"12 500,50": 12500.5,
			"10 тисяч": 10000,
			"1,5 млн": 1500000,
			"3 тис.": 3000,
			"45000": 45000,
			"1 200 000 гривень": 1200000,
			"0,5": 0.5,
			"99.99": 99.99,
			"2 млрд": 2000000000,
			"-150": -150,
			"сума 7 500 ₴": 7500,
			"нічого": None,
		}
		for text, expected in cases.items():
			self.assertEqual(parser.parse_number(text), expected, text)

	def test_values_by_field_type(self):
		self.assertEqual(parser.normalise_value({"type": "Int"}, "12,6 штук"), (13, None))
		self.assertEqual(parser.normalise_value({"type": "Percent"}, "20 %"), (20, None))
		self.assertEqual(parser.normalise_value({"type": "Check"}, "так"), (1, None))
		self.assertEqual(parser.normalise_value({"type": "Check"}, "ні"), (0, None))
		self.assertEqual(parser.normalise_value({"type": "Date"}, "вчора", date(2026, 12, 26)), ("2026-12-25", None))
		self.assertEqual(parser.normalise_value({"type": "Currency"}, "багато")[1], {"text": "багато", "candidates": []})
		select = {"type": "Select", "options": ["Новий", "Оплачений"]}
		self.assertEqual(parser.normalise_value(select, "новий"), ("Новий", None))
		value, bad = parser.normalise_value(select, "інший")
		self.assertIsNone(value)
		self.assertEqual([c["name"] for c in bad["candidates"]], ["Новий", "Оплачений"])
		self.assertEqual(parser.normalise_value({"type": "Data"}, "  Привіт "), ("Привіт", None))

	def test_period_of_a_report_is_a_pair_of_filters(self):
		model = FakeModel(
			pick("report", f"report:{REPORT}"),
			values(("from_date", "листопад"), ("partner", "Епіцентр")),
		)
		answer = self.run_command("оборотка по контрагенту Епіцентр за листопад", model)
		self.assertEqual(
			bare(answer["actions"]),
			[{"op": "open_report", "report": REPORT, "filters": {"from_date": "2026-11-01", "to_date": "2026-11-30", "partner": "Епіцентр"}}],
		)
		# the period named by the user in the "to" field fills the same pair
		answer = self.run_command(
			"оборотка з 10 по 24 січня", FakeModel(pick("report", f"report:{REPORT}"), values(("to_date", "з 10 по 24 січня")))
		)
		self.assertEqual(answer["actions"][0]["filters"], {"from_date": "2026-01-10", "to_date": "2026-01-24"})

	def test_period_in_the_phrase_fills_the_pair_even_when_the_model_missed_it(self):
		answer = self.run_command("оборотка за попередній місяць", FakeModel(pick("report", f"report:{REPORT}"), values()))
		self.assertEqual(answer["actions"][0]["filters"], {"from_date": "2026-11-01", "to_date": "2026-11-30"})
		answer = self.run_command("оборотка за квартал", FakeModel(pick("report", f"report:{REPORT}"), values()))
		self.assertEqual(answer["actions"][0]["filters"], {"from_date": "2026-10-01", "to_date": "2026-12-31"})

	def test_second_call_is_skipped_when_there_is_nothing_to_put(self):
		model = FakeModel(pick("report", f"report:{REPORT}"))
		answer = self.run_command("хочу оборотки", model)
		self.assertEqual(len(model.sent), 1)
		self.assertEqual(bare(answer["actions"]), [{"op": "open_report", "report": REPORT, "filters": {}}])

	def test_date_pairs(self):
		fields = [{"name": n, "type": "Date"} for n in ("from_date", "to_date", "date_from", "date_to", "start_date", "end_date", "single")]
		self.assertEqual(parser.date_pairs(fields), [("date_from", "date_to"), ("from_date", "to_date"), ("start_date", "end_date")])


class Answer:
	def __init__(self, status, body):
		self.status_code = status
		self._body = body

	def json(self):
		return self._body


class TestCompleteJson(IntegrationTestCase):
	"""The client of the structured call: the same refusals as `complete`."""

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("BeeOne Account", {"server_url": "https://admin.example"})
		account = frappe.get_single("BeeOne Account")
		account.installation_key = "bo_key"
		account.flags.from_check = True
		account.save()
		frappe.clear_document_cache("BeeOne Account", "BeeOne Account")

	def test_complete_json_posts_to_parse(self):
		body = {"message": {"json": {"verb": "open"}, "tokens_in": 1400, "tokens_out": 150}}
		schema = {"type": "object", "properties": {}}
		with patch.object(providers.requests, "post", return_value=Answer(200, body)) as post:
			reply = providers.get_provider().complete_json("sys", "usr", schema)
		self.assertEqual((reply.json, reply.tokens_in, reply.tokens_out), ({"verb": "open"}, 1400, 150))
		self.assertEqual(post.call_args[0][0], "https://admin.example/api/method/beeone_admin.api.ai.parse")
		self.assertEqual(post.call_args[1]["json"], {"system": "sys", "user": "usr", "schema": schema})
		self.assertEqual(post.call_args[1]["headers"], {"X-BeeOne-Key": "bo_key"})
		text = {"message": {"json": '{"verb": "save"}'}}
		with patch.object(providers.requests, "post", return_value=Answer(200, text)):
			self.assertEqual(providers.get_provider().complete_json("s", "u", {}).json, {"verb": "save"})

	def test_complete_json_refusals(self):
		for status, error, kind in ((402, "subscription", "subscription"), (429, "limit", "limit"), (429, None, "quota"), (401, "key", "key"), (503, None, "unavailable")):
			answer = Answer(status, {"message": {"error": error, "message": "m"}} if error else {})
			with patch.object(providers.requests, "post", return_value=answer):
				with self.assertRaises(ProviderError) as caught:
					providers.get_provider().complete_json("s", "u", {})
			self.assertEqual(caught.exception.kind, kind, status)


REAL_HOOKS = frappe.get_hooks
REAL_CARDS = registry.cards_for_user
