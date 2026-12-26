# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2780: the demo site (docs/адміністрування/демо-сайт.md) — the entry without login only in demo mode, the server
refuses the forbidden actions, the reset gives fresh demo data, `setup-demo` prepares the site.

The mechanism is the core's (`frappe.beeone.demo_mode`), the app plugs in with `beeone_demo_site` (company/demo_site.py).
The demo mode is the site_config flag: the tests put it into `frappe.local.conf` for the test only. The commits of the
reset are switched off, so the rollback of the test removes everything it made.
"""

import secrets
from unittest.mock import MagicMock, patch

import frappe
from frappe.beeone import demo_mode
from frappe.utils import get_first_day, getdate, nowdate
from werkzeug.exceptions import HTTPException, TooManyRequests
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

from beeone_app.company import demo_site, first_run
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_edrpou, make_iban


class TestDemoSite(BeeOneTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		demo_mode.ensure_store()
		self.user = f"demo-{frappe.generate_hash(length=8)}@example.com"
		frappe.get_doc({"doctype": "User", "email": self.user, "first_name": "Демо", "last_name": "Тест",
			"send_welcome_email": 0}).insert(ignore_permissions=True)
		frappe.local.beeone_demo_options = None
		self.addCleanup(setattr, frappe.local, "beeone_demo_options", None)
		self.addCleanup(frappe.set_user, "Administrator")
		self.addCleanup(frappe.flags.pop, "beeone_demo_offline", None)
		self.addCleanup(frappe.flags.pop, "mute_emails", None)

	def demo(self, **conf):
		"""Demo mode on for this test (the site_config flag)."""
		p = patch.dict(frappe.local.conf, {"beeone_demo_mode": 1, "beeone_demo_user": self.user, **conf})
		p.start()
		self.addCleanup(p.stop)

	def request(self, path, method="GET"):
		path, _, query = path.partition("?")
		saved = {k: getattr(frappe.local, k, None) for k in ("request", "login_manager", "request_ip", "form_dict")}
		self.addCleanup(lambda: [setattr(frappe.local, k, v) for k, v in saved.items()])
		frappe.local.request = Request(EnvironBuilder(path=path, method=method, query_string=query).get_environ())
		frappe.local.form_dict = frappe._dict()
		frappe.local.request_ip = f"203.0.113.{secrets.randbelow(250)}-{frappe.generate_hash(length=6)}"
		frappe.local.login_manager = MagicMock()
		return frappe.local.login_manager

	def assert_redirect(self, path, location):
		manager = self.request(path)
		with patch.object(frappe.db, "commit"), self.assertRaises(HTTPException) as raised:
			demo_mode.before_request()
		self.assertEqual(raised.exception.get_response().status_code, 302)
		self.assertEqual(raised.exception.get_response().headers["Location"], location)
		return manager

	# ------------------------------------------------------------------ AC1: entry without login

	def test_entry_without_login_only_in_demo_mode(self):
		frappe.set_user("Guest")
		# no flag: a guest on / and /login is not logged in, nothing is redirected
		for path in ("/", "/login", "/demo", "/desk"):
			manager = self.request(path)
			demo_mode.before_request()
			manager.login_as.assert_not_called()
		self.demo()
		for path in ("/", "/login", "/demo", "/desk"):
			manager = self.assert_redirect(path, "/desk")
			manager.login_as.assert_called_once_with(self.user)
		# a deeper page keeps its address
		manager = self.assert_redirect("/desk/sales-shipment?x=1", "/desk/sales-shipment?x=1")
		manager.login_as.assert_called_once_with(self.user)
		# the login form of the administrator, the API and the assets: no login
		for path in ("/login?demo=0", "/api/method/ping", "/assets/frappe/x.js"):
			manager = self.request(path)
			demo_mode.before_request()
			manager.login_as.assert_not_called()
		# the demo user on the entry pages goes to the desk
		frappe.set_user(self.user)
		self.assert_redirect("/login", "/desk").login_as.assert_not_called()

	def test_entry_is_limited_per_ip(self):
		frappe.set_user("Guest")
		self.demo(beeone_demo_limits={"login": [2, 600]})
		self.request("/")
		ip = frappe.local.request_ip
		for _attempt in range(2):
			manager = self.request("/")
			frappe.local.request_ip = ip
			with patch.object(frappe.db, "commit"), self.assertRaises(HTTPException):
				demo_mode.before_request()
		self.request("/")
		frappe.local.request_ip = ip
		with self.assertRaises(TooManyRequests):
			demo_mode.before_request()

	def test_disabled_demo_user_is_not_logged_in(self):
		frappe.set_user("Guest")
		self.demo()
		frappe.db.set_value("User", self.user, "enabled", 0)
		manager = self.request("/")
		demo_mode.before_request()
		manager.login_as.assert_not_called()

	# ------------------------------------------------------------------ AC2: the server refuses

	def test_server_refuses_forbidden_actions(self):
		methods = [
			"frappe.core.doctype.user.user.update_password",  # password
			"frappe.core.doctype.user.user.generate_keys",  # API keys
			"frappe.desk.page.backups.backups.schedule_files_backup",  # backups
			"frappe.core.doctype.communication.email.make",  # email
			"frappe.core.doctype.sms_settings.sms_settings.send_sms",  # SMS
			"beeone_app.tax_reporting.e_filing.sign_and_send",  # e-reporting and the signature
			"beeone_app.tax_reporting.page.regulated_reporting.regulated_reporting.send_to_dps",
			"beeone_app.money.bank_statement.fetch_from_bank",  # the bank
			"beeone_app.money.doctype.payment_order.payment_order.send_to_bank",
			"beeone_app.tax_reporting.medoc_export.export_document",  # M.E.Doc
			"beeone_app.retail.fiscalization.fiscalize",  # PRRO
			"beeone_app.crm.mailing_service.send",  # mailings: Telegram, Viber
		]
		methods = [m for m in methods if self.whitelisted(m)]
		self.assertGreaterEqual(len(methods), 10, methods)
		frappe.set_user(self.user)
		for name in methods:  # no flag: the demo checks do not act
			frappe.is_whitelisted(frappe.get_attr(name))
		self.demo()
		for name in methods:
			with self.assertRaises(demo_mode.DemoRestrictedError, msg=name):
				frappe.is_whitelisted(frappe.get_attr(name))
		# an ordinary method of the accounting stays open
		frappe.is_whitelisted(frappe.get_attr("frappe.desk.reportview.get"))

	def whitelisted(self, name):
		try:
			return frappe.get_attr(name) in frappe.whitelisted
		except Exception:
			return False

	def test_server_refuses_users_settings_and_integrations(self):
		self.demo()
		frappe.set_user(self.user)
		user = frappe.get_doc("User", self.user)
		user.new_password = "Інший-пароль-12345"
		with self.assertRaises(demo_mode.DemoRestrictedError):
			user.save(ignore_permissions=True)  # the password, also with the rights
		for doctype in ("System Settings", "AI Assistant Settings", "BeeOne Account"):
			doc = frappe.get_single(doctype)
			with self.assertRaises(demo_mode.DemoRestrictedError, msg=doctype):
				doc.save(ignore_permissions=True)
		# «Налаштування обліку»: its controller checks the rights first; the demo hook refuses also with the rights
		for doctype in ("BeeOne Settings", "Exchange Rule", "Fiscal Device Setting", "Signed Document", "OneC Sync Packet"):
			with self.assertRaises(demo_mode.DemoRestrictedError, msg=doctype):
				demo_mode.check_doc(frappe.new_doc(doctype), "validate")
		with self.assertRaises(demo_mode.DemoRestrictedError):
			frappe.get_doc({"doctype": "Role", "role_name": "Демо " + frappe.generate_hash(length=6)}).insert(
				ignore_permissions=True)
		with self.assertRaises(demo_mode.DemoRestrictedError):
			frappe.get_doc({"doctype": "Access Profile", "profile_name": "Демо " + frappe.generate_hash(length=6),
				"roles": [{"role": "Бухгалтер-обліковець"}]}).insert(ignore_permissions=True)
		# the organization is not deleted (the hook of on_trash; an organization with documents is kept by its links too)
		with self.assertRaises(demo_mode.DemoRestrictedError):
			demo_mode.check_doc(frappe.new_doc("Organization"), "on_trash")
		self.assertIn("frappe.beeone.demo_mode.check_doc", frappe.get_hooks("doc_events")["*"]["on_trash"])
		# Administrator (the reset, the console) is not restricted
		frappe.set_user("Administrator")
		frappe.get_single("System Settings").save()

	def test_mail_http_and_files_are_off(self):
		import requests

		self.demo()
		demo_mode.before_job()
		self.assertTrue(frappe.are_emails_muted())
		with patch("requests.adapters.HTTPAdapter.send") as send, self.assertRaises(demo_mode.DemoRestrictedError):
			requests.get("https://example.org/api/method/ping", timeout=1)
		send.assert_not_called()
		frappe.set_user(self.user)
		big = frappe.get_doc({"doctype": "File", "file_name": "big.csv", "content": b"0" * (3 * 1024 * 1024),
			"is_private": 1})
		with self.assertRaises(demo_mode.DemoRestrictedError):
			big.insert(ignore_permissions=True)
		with self.assertRaises(demo_mode.DemoRestrictedError):
			frappe.get_doc({"doctype": "File", "file_name": "run.exe", "content": b"MZ", "is_private": 1}).insert(
				ignore_permissions=True)
		small = frappe.get_doc({"doctype": "File", "file_name": "act.csv", "content": b"a,b\n1,2\n", "is_private": 1})
		small.insert(ignore_permissions=True)
		self.assertIn(("File", small.name), demo_mode.created_records())

	def test_banner_only_in_demo_mode(self):
		boot = frappe._dict()
		demo_mode.extend_bootinfo(boot)
		self.assertNotIn("beeone_demo", boot)
		self.demo()
		demo_mode.extend_bootinfo(boot)
		self.assertEqual(boot.beeone_demo["signup_url"], "https://beeone.tech/")

	def test_site_config_signup_url_wins_over_the_app(self):
		# T-3116 D5: the site config (fop.beeone.tech: https://beeone.tech/fop/) beats the SIGNUP_URL of the app
		self.demo()
		with patch.dict(frappe.conf, {"beeone_demo_signup_url": "https://beeone.tech/fop/"}):
			boot = frappe._dict()
			demo_mode.extend_bootinfo(boot)
		self.assertEqual(boot.beeone_demo["signup_url"], "https://beeone.tech/fop/")

	# ------------------------------------------------------------------ AC3: the reset

	def _unique_demo(self):
		code = make_edrpou(secrets.randbelow(2_000_000))
		tag = frappe.generate_hash(length=6)
		# the shared site has posted documents: its start of accounting stays
		return {"title": f"ТОВ Демо {tag}", "code": code, "warehouse": f"Склад {tag}", "department": f"Офіс {tag}",
			"iban": make_iban("300001", secrets.randbelow(10**19)),
			"accounting_start_date": str(frappe.db.get_single_value("BeeOne Settings", "accounting_start_date")
				or get_first_day(nowdate()))}

	def test_reset_deletes_visitor_records_and_gives_fresh_demo(self):
		self.demo()
		patches = [patch.object(first_run, "_empty", return_value=True), patch.object(frappe.db, "commit"),
			patch("beeone_app.hooks.run_after_migrate"), patch.object(frappe, "clear_cache"),
			patch.dict(first_run.DEMO, self._unique_demo())]
		for p in patches:
			p.start()
			self.addCleanup(p.stop)
		# a visitor writes a note and a counterparty
		frappe.set_user(self.user)
		todo = frappe.get_doc({"doctype": "ToDo", "description": "Запис відвідувача"}).insert(ignore_permissions=True)
		counterparty = frappe.get_doc({"doctype": "Counterparty", "counterparty_name": "Контрагент відвідувача " +
			frappe.generate_hash(length=6), "counterparty_kind": "legal_entity", "is_customer": 1}).insert(
			ignore_permissions=True)
		self.assertIn(("ToDo", todo.name), demo_mode.created_records())
		frappe.set_user("Administrator")
		result = demo_mode.reset(scale="small")
		self.assertFalse(frappe.db.exists("ToDo", todo.name))
		# (its number may be taken by a counterparty of the new demo data)
		self.assertFalse(frappe.db.exists("Counterparty", {"counterparty_name": counterparty.counterparty_name}))
		self.assertEqual(result["visitors"]["failed"], 0)
		self.assertEqual(demo_mode.created_records(), [])
		check = result["demo"]["beeone_app"]["check"]
		self.assertTrue(check["ok"], check)
		org = result["demo"]["beeone_app"]["organization"]
		self.assertIn(first_run.DEMO_TAG, frappe.db.get_value("Organization", org, "_user_tags") or "")
		# the dates of the documents are of the current month, not later than today
		dates = frappe.get_all("Sales Shipment", filters={"organization": org, "docstatus": 1}, pluck="posting_date")
		self.assertEqual(len(dates), 3)
		for day in dates:
			self.assertTrue(getdate(get_first_day(nowdate())) <= getdate(day) <= getdate(nowdate()), day)
		self.assertFalse(frappe.cache.get_value(demo_mode.RESETTING_KEY))

	# ------------------------------------------------------------------ T-3096: the desk of the shared demo user

	WINDOW = {"windows": [{"key": "List/ToDo", "route": ["List", "ToDo"], "x": 10, "y": 10, "w": 800, "h": 500}]}

	def stored(self):
		from frappe.beeone import shell

		t = frappe.qb.Table("__UserSettings")
		return frappe.qb.from_(t).select(t.data).where((t.user == self.user) & (t.doctype == shell.SETTINGS_KEY)).run()

	def store(self):
		from frappe.beeone import db, shell

		db.upsert("__UserSettings", ["user", "doctype"], ["data"],
			[((self.user, shell.SETTINGS_KEY), (frappe.as_json({"windows": self.WINDOW["windows"]}),))], add=False)

	def test_demo_desk_is_not_shared_between_visitors(self):
		"""AC1/AC2: a visitor saves a window, the next visitor gets the start desk: no windows, 6 widgets of the app."""
		from frappe.beeone import shell

		self.demo()
		frappe.set_user(self.user)
		saved = shell.save_layout(self.WINDOW)
		self.assertEqual(len(saved["windows"]), 1)  # the visitor gets his own desk back
		self.assertFalse(self.stored())
		for layout in (shell.get_saved_layout(), shell.get_layout(self.user)):
			self.assertEqual(layout["windows"], [])
			self.assertEqual([w["type"] for w in layout["widgets"]], [w["type"] for w in demo_site.DESK_WIDGETS])
			self.assertGreaterEqual(len(layout["widgets"]), 3)
		# even a desk written to the table earlier (before the mode) is not shown
		self.store()
		self.assertTrue(self.stored())
		self.assertEqual(shell.get_saved_layout()["windows"], [])
		self.assertEqual(shell.reset_layout()["windows"], [])
		self.assertEqual(frappe.get_attr("frappe.beeone.demo_mode.extend_bootinfo")(b := frappe._dict()), None)
		self.assertEqual(b.beeone_demo["local_layout"], 1)

	def test_demo_reset_returns_start_desk(self):
		"""AC3: the nightly reset deletes the saved desk of the demo user."""
		from frappe.beeone import shell

		self.store()
		self.assertTrue(self.stored())
		self.demo()
		demo_mode.reset_layout()
		self.assertFalse(self.stored())
		self.assertEqual(shell.get_layout(self.user)["windows"], [])

	def test_other_users_and_normal_site_keep_their_layout(self):
		"""AC4: no demo mode, or another user in demo mode: the layout is saved as before."""
		from frappe.beeone import shell

		frappe.set_user(self.user)
		shell.save_layout(self.WINDOW)
		self.assertEqual(len(shell.get_saved_layout()["windows"]), 1)
		self.demo(beeone_demo_user="someone-else@example.com")
		shell.save_layout({"windows": []})
		self.assertEqual(shell.get_saved_layout()["windows"], [])
		self.assertFalse(demo_mode.shared_user())

	def test_reset_only_in_demo_mode(self):
		with self.assertRaises(frappe.ValidationError):
			demo_mode.reset()
		with patch.object(frappe, "enqueue") as enqueue:
			demo_mode.nightly_reset()
			enqueue.assert_not_called()
			self.demo()
			demo_mode.nightly_reset()
			enqueue.assert_called_once()
			self.assertEqual(enqueue.call_args.args[0], "frappe.beeone.demo_mode.run_reset_job")
		jobs = frappe.get_hooks("scheduler_events")["cron"]["0 3 * * *"]
		self.assertIn("frappe.beeone.demo_mode.nightly_reset", jobs)

	def test_medium_volume_posts_documents_up_to_today(self):
		"""The scale of the demo site: documents of the whole period, posted, the stock never below zero."""
		patches = [patch.object(first_run, "_empty", return_value=True), patch.object(frappe.db, "commit"),
			patch("beeone_app.hooks.run_after_migrate")]
		for p in patches:
			p.start()
			self.addCleanup(p.stop)
		values = {**first_run.DEMO, **self._unique_demo()}
		demo = first_run._Demo(first_run._create(first_run.validate(values)))
		demo.catalogs()
		start = frappe.utils.add_days(nowdate(), -6)
		volume = demo_site.generate_volume(demo, {"items": 4, "suppliers": 1, "customers": 2, "shipments": [1, 2],
			"lines": [1, 2], "receipt_every": 2}, 7, start)
		kinds = {d["doctype"] for d in volume}
		self.assertTrue({"Purchase Receipt", "Sales Shipment"} <= kinds, kinds)
		for d in volume:
			doc = frappe.db.get_value(d["doctype"], d["name"], ["docstatus", "posting_date"], as_dict=True)
			self.assertEqual(doc.docstatus, 1, d)
			self.assertTrue(getdate(start) <= getdate(doc.posting_date) <= getdate(nowdate()), d)
		self.assertEqual(demo.documents, [])  # the documents of the base demo are not mixed with the volume

	# ------------------------------------------------------------------ AC4: setup-demo

	def test_setup_demo_prepares_the_site(self):
		from frappe.beeone import setup as first_run_screen

		written = {}
		with patch("frappe.installer.update_site_config", side_effect=lambda k, v: written.__setitem__(k, v)), \
			patch.object(demo_mode, "reset", return_value={"demo": {}, "visitors": {}}) as reset, \
			patch.object(frappe.db, "commit"), patch.dict(frappe.local.conf, {}):
			result = demo_mode.setup_demo(scale="medium", email=self.user)
		reset.assert_called_once_with(scale="medium")
		self.assertEqual((written["beeone_demo_mode"], written["beeone_demo_user"], written["mute_emails"]),
			(1, self.user, 1))
		self.assertEqual(result["user"], self.user)
		self.assertTrue(first_run_screen.get_state()["first_run_done"])
		user = frappe.get_doc("User", self.user)
		self.assertTrue(user.enabled)
		self.assertGreaterEqual(user.simultaneous_sessions, 100)
		roles = set(frappe.get_roles(self.user))
		self.assertIn("Бухгалтер-обліковець", roles)
		self.assertIn("Менеджер з продажу", roles)
		self.assertNotIn("System Manager", roles)
		self.assertIn(self.user, [r.user for r in frappe.get_doc("Access Group", demo_site.GROUP).users])

	def test_demo_site_hook_is_plugged_in(self):
		options = demo_mode.site_options()
		self.assertEqual(options["user"]["email"], "demo@beeone.tech")
		self.assertEqual(options["scale"], "medium")
		self.assertIn("medium", frappe.get_attr("beeone_app.company.first_run.demo_provider")()["scales"])
		self.assertIn("Access Group", options["blocked_doctypes"])
		self.assertIn("Organization", options["blocked_delete"])
