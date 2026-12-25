# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

"""The registry of capabilities of the AI commands (frappe.beeone.ai.registry): cards from the metadata."""

import inspect
from unittest.mock import patch

import frappe
from frappe.beeone.ai import registry
from frappe.beeone.registers import meta as register_meta
from frappe.tests import IntegrationTestCase

MODULE = "frappe.tests.test_beeone_ai_registry"
ROW = "Beeone Reg Row"
DOC = "Beeone Reg Document"
CATALOG = "Beeone Reg Catalog"
LEDGER = "Beeone Reg Ledger"
PLAIN = "Beeone Reg Plain Settings"
REPORT = "Beeone Reg Report"
PAGE = "beeone-reg-page"
NO_ROLES = "beeone-ai-registry-noroles@example.com"
MANAGER = "System Manager"

REPORT_SCRIPT = """
// «filters» in a comment: filters: [{ fieldname: "ghost", fieldtype: "Data" }]
frappe.query_reports["Beeone Reg Report"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Beeone Reg Catalog", reqd: 1 },
		{ fieldname: "from_date", label: "From", fieldtype: "Date", default: frappe.datetime.get_today() },
		{
			fieldname: "mode", label: __("Mode"), fieldtype: "Select",
			options: [
				{ value: "", label: __("All") },
				{ value: "short", label: __("Short") },
				{ value: "long", label: __("Long") },
			],
		},
		{ fieldname: "kind", label: "Kind", fieldtype: "Select", options: "\\nfirst\\nsecond" },
	],
	onload(report) {
		report.set_query({ filters: [{ fieldname: "decoy", fieldtype: "Data" }] });
	},
};
"""


def _perm(**kw):
	return {"role": MANAGER, "read": 1, "write": 1, "create": 1, "report": 1, **kw}


def _doctype(name, fields, **kw):
	if not frappe.db.exists("DocType", name):
		frappe.get_doc(
			{"doctype": "DocType", "name": name, "module": "Beeone Core", "custom": 1, "fields": fields, **kw}
		).insert()


def cards_hook():
	return {
		f"doc:{CATALOG}": {"synonyms": ["partners", "clients"], "examples": ["open partners"]},
		f"doc:{PLAIN}": {"kind": "catalog"},
		f"doc:{DOC}": {"hidden": True},
		"doc:No Such Card": {"synonyms": ["ghost"]},
	}


def second_hook():
	return {f"doc:{CATALOG}": {"synonyms": ["clients", "buyers"]}}


def with_hooks(*paths):
	real = frappe.get_hooks
	return patch.object(
		frappe,
		"get_hooks",
		side_effect=lambda name=None, *a, **k: list(paths) if name == "beeone_ai_cards" else real(name, *a, **k),
	)


def by_id():
	return {c["id"]: c for c in registry.cards()}


class TestAIRegistry(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		_doctype(
			ROW,
			[
				{"fieldname": "item", "fieldtype": "Data", "label": "Item", "reqd": 1},
				{"fieldname": "qty", "fieldtype": "Float", "label": "Qty"},
			],
			istable=1,
		)
		_doctype(
			CATALOG,
			[
				{"fieldname": "title", "fieldtype": "Data", "label": "Title", "reqd": 1},
				{"fieldname": "status", "fieldtype": "Select", "label": "Status", "options": "\nopen\nclosed"},
			],
			permissions=[_perm()],
		)
		_doctype(
			DOC,
			[
				{"fieldname": "main", "fieldtype": "Section Break"},
				{"fieldname": "partner", "fieldtype": "Link", "label": "Partner", "options": CATALOG, "reqd": 1},
				{"fieldname": "total", "fieldtype": "Currency", "label": "Total", "read_only": 1},
				{"fieldname": "secret", "fieldtype": "Data", "label": "Secret", "hidden": 1},
				{"fieldname": "note", "fieldtype": "Small Text", "label": "Note"},
				{"fieldname": "rows", "fieldtype": "Table", "label": "Rows", "options": ROW},
			],
			is_submittable=1,
			permissions=[_perm(submit=1)],
		)
		_doctype(
			LEDGER,
			[
				{"fieldname": "item", "fieldtype": "Data", "label": "Item"},
				{"fieldname": "qty", "fieldtype": "Float", "label": "Qty"},
			],
			permissions=[_perm()],
		)
		_doctype(PLAIN, [{"fieldname": "limit", "fieldtype": "Int", "label": "Limit"}], issingle=1, permissions=[_perm()])
		if not frappe.db.exists("Register", LEDGER):
			frappe.get_doc(
				{
					"doctype": "Register",
					"name": LEDGER,
					"register_doctype": LEDGER,
					"register_kind": "Information: Plain",
					"fields": [
						{"doctype": "Register Field", "fieldname": "item", "role": "Dimension"},
						{"doctype": "Register Field", "fieldname": "qty", "role": "Resource"},
					],
				}
			).insert()
		register_meta.clear_cache()
		if not frappe.db.exists("Report", REPORT):
			frappe.get_doc(
				{
					"doctype": "Report",
					"report_name": REPORT,
					"module": "Beeone Core",
					"report_type": "Script Report",
					"is_standard": "No",
					"ref_doctype": CATALOG,
					"javascript": REPORT_SCRIPT,
					"roles": [{"role": MANAGER}],
				}
			).insert()
		if not frappe.db.exists("Page", PAGE):
			frappe.get_doc(
				{
					"doctype": "Page",
					"page_name": PAGE,
					"title": "Beeone Reg Page",
					"module": "Beeone Core",
					"standard": "No",
					"roles": [{"role": MANAGER}],
				}
			).insert()
		if not frappe.db.exists("User", NO_ROLES):
			frappe.get_doc({"doctype": "User", "email": NO_ROLES, "first_name": "NoRoles", "last_name": "Test", "send_welcome_email": 0}).insert()
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.db.rollback()
		frappe.delete_doc("Register", LEDGER, force=True)
		frappe.delete_doc("Report", REPORT, force=True)
		frappe.delete_doc("Page", PAGE, force=True)
		frappe.delete_doc("User", NO_ROLES, force=True)
		for name in (DOC, CATALOG, LEDGER, PLAIN, ROW):
			frappe.delete_doc("DocType", name, force=True)
		frappe.db.commit()
		register_meta.clear_cache()
		frappe.cache.delete_value(f"{registry.CACHE_KEY}:{frappe.local.lang}")
		super().tearDownClass()

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.cache.delete_value(f"{registry.CACHE_KEY}:{frappe.local.lang}")

	# AC1 ---------------------------------------------------------------------------------------------

	def test_cards_of_every_kind(self):
		cards = by_id()
		self.assertEqual(cards[f"doc:{DOC}"]["kind"], "document")
		self.assertEqual(cards[f"doc:{CATALOG}"]["kind"], "catalog")
		self.assertEqual(cards[f"doc:{PLAIN}"]["kind"], "settings")
		self.assertEqual(cards[f"report:{REPORT}"]["kind"], "report")
		self.assertEqual(cards[f"page:{PAGE}"]["kind"], "page")
		self.assertEqual(cards[f"page:{PAGE}"]["label"], "Beeone Reg Page")
		self.assertEqual(cards[f"page:{PAGE}"]["module"], "Beeone Core")

	def test_document_card_format(self):
		card = by_id()[f"doc:{DOC}"]
		self.assertEqual(
			set(card), {"id", "kind", "name", "label", "synonyms", "module", "submittable", "fields", "tables", "filters"}
		)
		self.assertTrue(card["submittable"])
		self.assertEqual(card["name"], DOC)
		self.assertEqual(card["synonyms"], [])
		self.assertEqual(card["filters"], [])
		# no layout (main), no read-only (total), no hidden (secret), no table field (rows) in the header
		self.assertEqual(
			card["fields"],
			[
				{"name": "partner", "label": "Partner", "type": "Link", "target": CATALOG, "required": True},
				{"name": "note", "label": "Note", "type": "Small Text"},
			],
		)
		self.assertEqual(
			card["tables"],
			[
				{
					"name": "rows",
					"label": "Rows",
					"row": ROW,
					"fields": [
						{"name": "item", "label": "Item", "type": "Data", "required": True},
						{"name": "qty", "label": "Qty", "type": "Float"},
					],
				}
			],
		)

	def test_select_options_and_not_submittable(self):
		card = by_id()[f"doc:{CATALOG}"]
		self.assertFalse(card["submittable"])
		self.assertEqual(
			card["fields"][1], {"name": "status", "label": "Status", "type": "Select", "options": ["open", "closed"]}
		)

	def test_child_doctype_has_no_card_only_tables(self):
		cards = by_id()
		self.assertNotIn(f"doc:{ROW}", cards)
		self.assertEqual([t["row"] for t in cards[f"doc:{DOC}"]["tables"]], [ROW])
		child = frappe.get_all("DocType", filters={"istable": 1, "module": "Beeone Core"}, pluck="name")
		self.assertIn(ROW, child)
		self.assertFalse([c for c in cards.values() if c["name"] in child])

	def test_report_card_has_filters_from_script(self):
		card = by_id()[f"report:{REPORT}"]
		self.assertEqual(card["fields"], [])
		self.assertEqual(
			card["filters"],
			[
				{"name": "company", "label": "Company", "type": "Link", "target": CATALOG, "required": True},
				{"name": "from_date", "label": "From", "type": "Date"},
				{"name": "mode", "label": "Mode", "type": "Select", "options": ["short", "long"]},
				{"name": "kind", "label": "Kind", "type": "Select", "options": ["first", "second"]},
			],
		)

	def test_documents_of_other_kinds_have_no_filters(self):
		for card in registry.cards():
			if not card["id"].startswith("report:"):
				self.assertEqual(card["filters"], [], card["id"])

	def test_cards_of_the_apps_are_there(self):
		cards = by_id()
		self.assertIn("doc:Register", cards)
		self.assertEqual(cards["doc:Register"]["module"], "Beeone Core")
		# system modules of the framework are not offered
		self.assertNotIn("doc:User", cards)
		self.assertNotIn("doc:DocType", cards)

	# AC2 ---------------------------------------------------------------------------------------------

	def test_register_kind_comes_from_register_meta_not_the_name(self):
		cards = by_id()
		# the name has nothing of a register; the Register record makes it one
		self.assertEqual(cards[f"doc:{LEDGER}"]["kind"], "register")
		self.assertIn(LEDGER, register_meta.register_doctypes())
		# a plain catalog of the same shape is a catalog
		self.assertEqual(cards[f"doc:{CATALOG}"]["kind"], "catalog")

	def test_register_kind_follows_the_register_record(self):
		with patch.object(registry, "register_doctypes", return_value={}):
			frappe.cache.delete_value(f"{registry.CACHE_KEY}:{frappe.local.lang}")
			self.assertEqual(by_id()[f"doc:{LEDGER}"]["kind"], "catalog")

	# AC3 ---------------------------------------------------------------------------------------------

	def test_cards_for_user_without_roles(self):
		ids = {c["id"] for c in registry.cards_for_user(NO_ROLES)}
		for card_id in (f"doc:{DOC}", f"doc:{CATALOG}", f"doc:{LEDGER}", f"doc:{PLAIN}", f"report:{REPORT}", f"page:{PAGE}"):
			self.assertIn(card_id, by_id())
			self.assertNotIn(card_id, ids)

	def test_cards_for_user_with_rights(self):
		ids = {c["id"] for c in registry.cards_for_user("Administrator")}
		for card_id in (f"doc:{DOC}", f"doc:{CATALOG}", f"doc:{LEDGER}", f"doc:{PLAIN}", f"report:{REPORT}", f"page:{PAGE}"):
			self.assertIn(card_id, ids)

	def test_cards_for_user_defaults_to_session_user(self):
		frappe.set_user(NO_ROLES)
		ids = {c["id"] for c in registry.cards_for_user()}
		self.assertNotIn(f"doc:{CATALOG}", ids)

	def test_report_needs_its_roles_even_when_doctype_is_readable(self):
		user = "beeone-ai-registry-doc@example.com"
		if not frappe.db.exists("User", user):
			frappe.get_doc(
				{"doctype": "User", "email": user, "first_name": "Doc", "last_name": "Test", "send_welcome_email": 0, "roles": [{"role": "Desk User"}]}
			).insert()
		# a role with read on the catalog but not among the roles of the report
		with patch.object(frappe, "has_permission", return_value=True):
			ids = {c["id"] for c in registry.cards_for_user(user)}
		self.assertIn(f"doc:{CATALOG}", ids)
		self.assertNotIn(f"report:{REPORT}", ids)
		self.assertNotIn(f"page:{PAGE}", ids)
		frappe.delete_doc("User", user, force=True)

	def test_card_by_id(self):
		self.assertEqual(registry.card(f"doc:{DOC}")["name"], DOC)
		self.assertEqual(registry.card(f"report:{REPORT}")["kind"], "report")
		self.assertIsNone(registry.card("doc:No Such Card"))

	# AC4 ---------------------------------------------------------------------------------------------

	def test_hook_adds_synonyms_changes_kind_and_hides(self):
		with with_hooks(f"{MODULE}.cards_hook", f"{MODULE}.second_hook"):
			cards = by_id()
		self.assertEqual(cards[f"doc:{CATALOG}"]["synonyms"], ["partners", "clients", "buyers"])
		self.assertEqual(cards[f"doc:{CATALOG}"]["examples"], ["open partners"])
		self.assertEqual(cards[f"doc:{PLAIN}"]["kind"], "catalog")
		self.assertNotIn(f"doc:{DOC}", cards)
		self.assertNotIn("doc:No Such Card", cards)
		# the cache keeps the cards as they are: without the hook everything is back
		cards = by_id()
		self.assertEqual(cards[f"doc:{CATALOG}"]["synonyms"], [])
		self.assertEqual(cards[f"doc:{PLAIN}"]["kind"], "settings")
		self.assertIn(f"doc:{DOC}", cards)

	def test_hidden_card_is_not_for_user_and_not_found(self):
		with with_hooks(f"{MODULE}.cards_hook"):
			self.assertIsNone(registry.card(f"doc:{DOC}"))
			self.assertNotIn(f"doc:{DOC}", {c["id"] for c in registry.cards_for_user("Administrator")})

	def test_hook_with_unknown_kind_keeps_the_kind(self):
		bad = lambda: {f"doc:{CATALOG}": {"kind": "nonsense"}}  # noqa: E731
		with patch.object(frappe, "get_attr", return_value=bad), with_hooks("x.y"):
			self.assertEqual(by_id()[f"doc:{CATALOG}"]["kind"], "catalog")

	# AC5 ---------------------------------------------------------------------------------------------

	def test_cache_is_per_language_and_dropped_by_clear_cache(self):
		lang = frappe.local.lang
		registry.cards()
		self.assertTrue(frappe.cache.get_value(f"{registry.CACHE_KEY}:{lang}"))
		try:
			frappe.local.lang = "de"
			registry.cards()
			self.assertTrue(frappe.cache.get_value(f"{registry.CACHE_KEY}:de"))
		finally:
			frappe.local.lang = lang
		frappe.clear_cache()
		self.assertIsNone(frappe.cache.get_value(f"{registry.CACHE_KEY}:{lang}"))
		self.assertIsNone(frappe.cache.get_value(f"{registry.CACHE_KEY}:de"))

	def test_migrate_clears_the_cache(self):
		import frappe.migrate

		self.assertIn("frappe.clear_cache()", inspect.getsource(frappe.migrate))

	def test_core_code_has_no_names_of_apps_or_model_vendors(self):
		source = inspect.getsource(registry).lower()
		for word in ("gemini", "openai", "anthropic", "claude", "ollama", "llama", "gpt", "customer order", "trial balance"):
			self.assertNotIn(word, source)

	# parser of the script of a report ----------------------------------------------------------------

	def test_script_parser_ignores_comments_and_nested_filters(self):
		source = registry._filters_source(registry._strip_comments(REPORT_SCRIPT))
		names = [registry._js_object(item)["fieldname"] for item in registry._split(source)]
		self.assertEqual(names, ["company", "from_date", "mode", "kind"])
		self.assertIsNone(registry._filters_source("frappe.query_reports['A'] = {};"))
