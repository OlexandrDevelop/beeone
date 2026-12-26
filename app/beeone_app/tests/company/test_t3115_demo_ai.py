# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3115: the AI assistant on the demo sites (docs/адміністрування/демо-сайт.md, ai-помічник.md): its methods are not
refused by the demo mode, outgoing HTTP is open to the BeeOne server only, the phone has an entry to the assistant and
the menu «Ще» of the sole-proprietor mode closes. No model is called (the HTTP adapter is mocked)."""

from pathlib import Path
from unittest.mock import patch

import frappe
import requests
from frappe.beeone import demo_mode

from beeone_app.tests.base import BeeOneTestCase

APP = Path(__file__).resolve().parents[2]
CORE = Path(frappe.__file__).resolve().parent
AI = ("frappe.beeone.ai.api.ask", "frappe.beeone.ai.api.command", "frappe.beeone.ai.api.bootstrap",
	"frappe.beeone.ai.api.run_check")


def answer(*args, **kwargs):
	"""A canned answer of the server instead of the network (no model is called)."""
	r = requests.Response()
	r.status_code = 200
	r._content = b"{}"
	r.url = "https://stub.invalid/"
	return r


class TestDemoAi(BeeOneTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		demo_mode.ensure_store()
		self.user = f"demo-{frappe.generate_hash(length=8)}@example.com"
		frappe.get_doc({"doctype": "User", "email": self.user, "first_name": "Демо", "last_name": "ШІ",
			"send_welcome_email": 0}).insert(ignore_permissions=True)
		frappe.local.beeone_demo_options = None
		self.addCleanup(setattr, frappe.local, "beeone_demo_options", None)
		self.addCleanup(frappe.set_user, "Administrator")
		self.addCleanup(frappe.flags.pop, "beeone_demo_offline", None)
		self.addCleanup(frappe.flags.pop, "mute_emails", None)
		p = patch.dict(frappe.local.conf, {"beeone_demo_mode": 1, "beeone_demo_user": self.user})
		p.start()
		self.addCleanup(p.stop)

	# ------------------------------------------------------------------ AC1

	def test_ai_methods_are_not_refused_in_demo(self):
		frappe.set_user(self.user)
		for name in AI:
			fn = frappe.get_attr(name)
			frappe.is_whitelisted(fn)  # no DemoRestrictedError
		# what stays closed: the subscription (key of the installation)
		with self.assertRaises(demo_mode.DemoRestrictedError):
			frappe.is_whitelisted(frappe.get_attr("frappe.beeone.subscription.connect"))

	def test_http_only_to_beeone_server(self):
		demo_mode.before_job()
		with patch("requests.adapters.HTTPAdapter.send", side_effect=answer) as send:
			requests.post("https://admin.beeone.tech/api/method/ai", json={}, timeout=1)
			self.assertEqual(send.call_count, 1)
			for url in ("https://example.org/", "https://admin.beeone.tech.evil.example/", "https://api.monobank.ua/x"):
				with self.assertRaises(demo_mode.DemoRestrictedError, msg=url):
					requests.get(url, timeout=1)
			self.assertEqual(send.call_count, 1)

	def test_http_follows_server_url_of_the_account(self):
		demo_mode.before_job()
		with patch("requests.adapters.HTTPAdapter.send", side_effect=answer) as send, \
				patch.object(frappe.db, "get_single_value", return_value="https://cloud.example.net/"):
			requests.get("https://cloud.example.net/api/x", timeout=1)
			self.assertEqual(send.call_count, 1)
			with self.assertRaises(demo_mode.DemoRestrictedError):
				requests.get("https://admin.beeone.tech/api/x", timeout=1)

	def test_ai_button_is_not_hidden_on_demo(self):
		scss = (CORE / "public/scss/beeone/shell/_shell.scss").read_text(encoding="utf-8")
		self.assertNotIn("bo-demo-site", scss)
		self.assertNotIn("bo-demo-site", (CORE / "public/js/beeone/shell/panel.js").read_text(encoding="utf-8"))
		self.assertNotIn("frappe.beeone.ai.*", demo_mode.BLOCKED_METHODS)

	# ------------------------------------------------------------------ AC3, AC4 (the sources of the client code)

	def test_phone_has_an_assistant_button_and_full_screen_chat(self):
		panel = (CORE / "public/js/beeone/shell/panel.js").read_text(encoding="utf-8")
		self.assertIn('class="bo-ai-fab" data-act="assistant"', panel)
		scss = (CORE / "public/scss/beeone/shell/_assistant.scss").read_text(encoding="utf-8")
		self.assertIn("body.bo-compact .bo-ai-fab {", scss)
		self.assertIn("body.bo-compact .bo-ai {\n\tposition: fixed;\n\tinset: 0;", scss)
		# the five tabs of the mode are the same
		js = (APP / "public/js/beeone_fop_desk.js").read_text(encoding="utf-8")
		for key in ("home", "fop-income", "fop-invoice", "fop-taxes", "more"):
			self.assertIn(f'["{key}",', js)

	def test_more_tab_closes_the_menu(self):
		js = (APP / "public/js/beeone_fop_desk.js").read_text(encoding="utf-8")
		self.assertIn('nav.addEventListener("mousedown"', js)  # the state before the shell closes the menu
		self.assertIn("beeone.shell.close_panel()", js)
		css = (APP / "public/css/beeone_fop_desk.css").read_text(encoding="utf-8")
		self.assertIn("body.bo-fop-desk.bo-compact #bo-panel { bottom: var(--bo-tabs-h", css)
