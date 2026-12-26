# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Режим ФОП T17: канал Telegram (бот BeeOne / власний бот), прив'язка, send, виправлення R1 на accounting-settings."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
import requests

from beeone_app.company import fop_mode, fop_telegram
from beeone_app.company.page.accounting_settings import accounting_settings
from beeone_app.company.settings import clear_settings_cache
from beeone_app.core.desk import beeone_sections
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.company.test_fop_mode import fop
from beeone_app.tests.factories.company import make_organization, make_user

TOKEN = "123456:SECRET-TOKEN-VALUE"
PREMIUM = "ФОП"


def fop_mode_premium():
    from beeone_app.company import fop_mode

    return fop_mode.fop_premium()


def reply(status=200, body=None):
    response = MagicMock()
    response.status_code = status
    response.ok = status < 400
    response.json.return_value = body if body is not None else {}
    return response


class TelegramCase(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(clear_settings_cache)
        self.user = make_user().name

    def cloud(self, plan=PREMIUM, feature=True, key="site-key"):
        """Хмарний сайт із тарифом, ключем і ознакою telegram (адмінку замокано)."""
        from frappe.beeone import plan_limits, subscription

        account = SimpleNamespace(server_url=None)
        for p in (
            patch.dict(frappe.conf, {"beeone_cloud": 1}),
            patch.object(plan_limits, "plan_name", return_value=plan),
            patch.object(subscription, "has_feature", return_value=feature),
            patch.object(fop_telegram, "_account", return_value=(account, key)),
        ):
            p.start()
            self.addCleanup(p.stop)

    def own_bot(self):
        fop_telegram._store(TOKEN, "my_bot", "hook-secret")
        self.addCleanup(clear_settings_cache)

    def post(self, *replies, error=None):
        mock = patch.object(fop_telegram.requests, "post", side_effect=error, return_value=replies[0] if replies else None)
        started = mock.start()
        self.addCleanup(mock.stop)
        return started

    def webhook(self, text, chat=777, secret="hook-secret"):
        headers = {"X-Telegram-Bot-Api-Secret-Token": secret}
        frappe.local.response = frappe._dict()
        with patch.object(frappe, "get_request_header", side_effect=lambda k, d=None: headers.get(k, d)):
            with patch.dict(frappe.form_dict, {"message": {"chat": {"id": chat}, "text": text}}):
                return fop_telegram.webhook()


class TestBeeOneChannel(TelegramCase):
    def test_link_sends_key_and_ref(self):
        self.cloud()
        post = self.post(reply(200, {"message": {"url": "https://t.me/beeone_bot?start=abc", "expires_in": 900}}))
        frappe.set_user(self.user)
        self.addCleanup(frappe.set_user, "Administrator")
        out = fop_telegram.link()
        self.assertEqual(out["url"], "https://t.me/beeone_bot?start=abc")
        self.assertEqual(out["channel"], "beeone")
        self.assertTrue(out["qr"].startswith("data:image/png"))
        args, kwargs = post.call_args
        self.assertTrue(args[0].endswith("/api/method/beeone_admin.api.telegram.link"))
        self.assertEqual(kwargs["headers"], {"X-BeeOne-Key": "site-key"})
        self.assertEqual(kwargs["timeout"], 20)
        ref = frappe.db.get_default("beeone_telegram_ref", parent=self.user)
        self.assertEqual(kwargs["json"], {"user_ref": ref})
        self.assertEqual(len(ref), 32)
        self.assertEqual(fop_telegram.user_ref(self.user), ref)

    def test_free_plan_has_telegram(self):
        """2026-12-15: Telegram is in every plan, also the free «ФОП»."""
        self.cloud(plan="ФОП")
        self.assertTrue(fop_mode_premium())

    def test_errors_of_admin(self):
        self.cloud()
        self.post(reply(402, {"message": {"error": "subscription", "message": "x"}}))
        frappe.set_user(self.user)
        self.addCleanup(frappe.set_user, "Administrator")
        with self.assertRaises(frappe.ValidationError):
            fop_telegram.link()
        self.assertFalse(fop_telegram.send(self.user, "текст"))

    def test_no_channel_without_feature(self):
        self.cloud(feature=False)
        self.assertIsNone(fop_telegram.channel())
        self.cloud(key=None)
        self.assertIsNone(fop_telegram.channel())

    def test_send_through_beeone(self):
        self.cloud()
        post = self.post(reply(200, {"message": {"ok": True}}))
        self.assertTrue(fop_telegram.send(self.user, "x" * 5000, url="/app/fop-taxes"))
        payload = post.call_args.kwargs["json"]
        self.assertEqual(len(payload["text"]), 3500)
        self.assertTrue(payload["url"].startswith("http"))
        post.return_value = reply(404, {"message": {"error": "not_linked"}})
        self.assertFalse(fop_telegram.send(self.user, "текст"))


class TestOwnBot(TelegramCase):
    def link_code(self):
        self.own_bot()
        frappe.set_user(self.user)
        try:
            url = fop_telegram.link()["url"]
        finally:
            frappe.set_user("Administrator")
        self.assertTrue(url.startswith("https://t.me/my_bot?start="))
        return url.split("start=")[1]

    def test_wrong_secret_is_403(self):
        self.own_bot()
        self.post(reply(200, {"ok": True}))
        self.webhook("/start abc", secret="wrong")
        self.assertEqual(frappe.local.response["http_status_code"], 403)
        self.webhook("/start abc", secret="")
        self.assertEqual(frappe.local.response["http_status_code"], 403)

    def test_start_binds_once(self):
        code = self.link_code()
        other = make_user().name
        post = self.post(reply(200, {"ok": True}))
        self.assertEqual(self.webhook(f"/start {code}"), {"ok": True})
        self.assertEqual(frappe.db.get_default("beeone_telegram_chat", parent=self.user), "777")
        self.assertIsNone(frappe.db.get_default("beeone_telegram_chat", parent=other))
        # the code works once: another chat with the same code changes nothing
        self.webhook(f"/start {code}", chat=888)
        self.assertEqual(frappe.db.get_default("beeone_telegram_chat", parent=self.user), "777")
        self.assertEqual(post.call_args.kwargs["json"]["chat_id"], "888")

    def test_stop_removes_chat(self):
        code = self.link_code()
        self.post(reply(200, {"ok": True}))
        self.webhook(f"/start {code}")
        self.webhook("/stop")
        self.assertIsNone(frappe.db.get_default("beeone_telegram_chat", parent=self.user))

    def test_send_own_and_403_unlinks(self):
        code = self.link_code()
        post = self.post(reply(200, {"ok": True}))
        self.webhook(f"/start {code}")
        self.assertEqual(fop_telegram.channel(), "own")
        self.assertTrue(fop_telegram.send(self.user, "Привіт", url="/app/fop-taxes"))
        args, kwargs = post.call_args
        self.assertEqual(args[0], f"https://api.telegram.org/bot{TOKEN}/sendMessage")
        self.assertEqual(kwargs["json"]["chat_id"], "777")
        self.assertIn("http", kwargs["json"]["text"])
        post.return_value = reply(403, {"ok": False})
        self.assertFalse(fop_telegram.send(self.user, "Привіт"))
        self.assertIsNone(frappe.db.get_default("beeone_telegram_chat", parent=self.user))
        self.assertFalse(frappe.get_all("Error Log", {"error": ["like", "%SECRET-TOKEN%"]}))

    def test_send_never_raises_and_logs_without_token(self):
        code = self.link_code()
        post = self.post(reply(200, {"ok": True}))
        self.webhook(f"/start {code}")
        post.side_effect = requests.ConnectionError(f"https://api.telegram.org/bot{TOKEN}/sendMessage")
        self.assertFalse(fop_telegram.send(self.user, "Привіт"))
        post.side_effect = RuntimeError(TOKEN)
        self.assertFalse(fop_telegram.send(self.user, "Привіт"))
        for log in frappe.get_all("Error Log", fields=["error", "method"], limit=20):
            self.assertNotIn("SECRET-TOKEN", (log.error or "") + (log.method or ""))

    def test_set_own_bot(self):
        post = self.post(reply(200, {"ok": True, "result": {"username": "my_bot"}}))
        out = fop_telegram.set_own_bot(TOKEN)
        self.assertEqual(out, {"username": "my_bot"})
        calls = [c.args[0].rsplit("/", 1)[1] for c in post.call_args_list]
        self.assertEqual(calls, ["getMe", "setWebhook"])
        hook = post.call_args.kwargs["json"]
        self.assertTrue(hook["url"].endswith("/api/method/beeone_app.company.fop_telegram.webhook"))
        self.assertTrue(hook["secret_token"])
        self.assertEqual(fop_telegram._own_token(), TOKEN)
        self.assertEqual(fop_telegram.channel(), "own")

    def test_rejected_token_is_not_in_message(self):
        self.post(reply(401, {"ok": False}))
        with self.assertRaises(frappe.ValidationError) as ctx:
            fop_telegram.set_own_bot(TOKEN)
        self.assertIn("Telegram відхилив токен", str(ctx.exception))
        self.assertNotIn("SECRET-TOKEN", str(ctx.exception))
        self.assertEqual(fop_telegram._own_token(), "")

    def test_only_admin_sets_bot(self):
        post = self.post(reply(200, {"ok": True, "result": {"username": "b"}}))
        with self.as_user(["Керівник"]):
            with self.assertRaises(frappe.PermissionError):
                fop_telegram.set_own_bot(TOKEN)
        post.assert_not_called()


class TestCloudSite(TelegramCase):
    def test_own_bot_refused_in_cloud(self):
        self.cloud()
        post = self.post(reply(200, {"ok": True, "result": {"username": "b"}}))
        with self.assertRaises(frappe.PermissionError):
            fop_telegram.set_own_bot(TOKEN)
        post.assert_not_called()
        self.assertEqual(fop_telegram.channel(), "beeone")

    def test_cloud_ignores_stored_own_token_and_hides_block(self):
        fop_telegram._store(TOKEN, "my_bot", "hook-secret")
        self.cloud()
        self.assertEqual(fop_telegram.channel(), "beeone")
        self.assertFalse(self.state_of()["can_manage_bot"])
        self.post(reply(200, {"ok": True}))
        self.webhook("/start abc")
        self.assertEqual(frappe.local.response["http_status_code"], 403)

    def test_demo_site_hides_own_bot_block(self):
        # T-3116 D7: the demo site is a hosted one: «сайт на вашому сервері» and @BotFather are not for its visitor
        self.assertTrue(self.state_of()["can_manage_bot"])
        with patch.dict(frappe.conf, {"beeone_demo_mode": 1}):
            state = self.state_of()
            self.assertFalse(state["can_manage_bot"])
            self.assertTrue(state["cloud"])
            with self.assertRaises(frappe.PermissionError):
                fop_telegram.set_own_bot(TOKEN)

    def state_of(self):
        with patch.object(fop_telegram, "_beeone", return_value={"linked": False}):
            return fop_telegram.state()

    def test_own_bot_block_for_self_hosted_admin(self):
        self.assertTrue(self.state_of()["can_manage_bot"])

    def test_menu_has_notifications(self):
        frappe.db.set_single_value("BeeOne Settings", "use_fop_mode", 1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        settings = [s for s in beeone_sections() if s["label"] == "Налаштування"][0]
        targets = {c["target"] for c in settings["commands"]}
        self.assertIn("fop-notifications", targets)


class TestSimpleModeCheckbox(BeeOneTestCase):
    """R1 з T-2881: чекбокс «Простий режим ФОП» іде через fop_mode.set_mode."""

    def setUp(self):
        super().setUp()
        self.addCleanup(clear_settings_cache)

    def save(self, org, value=1):
        frappe.db.set_single_value("BeeOne Settings", "default_organization", org)
        clear_settings_cache()
        return accounting_settings.save({"use_fop_mode": value}, confirmed=1)

    def test_legal_entity_refused(self):
        org = fop(kind="legal_entity")
        with self.assertRaises(frappe.ValidationError) as ctx:
            self.save(org)
        self.assertIn(fop_mode.NOT_ELIGIBLE, str(ctx.exception))
        self.assertFalse(fop_mode.is_fop_mode())

    def test_fop_enable_remembers_options_and_disable_restores(self):
        org = fop()
        frappe.db.set_single_value("BeeOne Settings", "use_crm", 1)
        clear_settings_cache()
        with patch.object(fop_mode, "enable", wraps=fop_mode.enable) as enable:
            result = self.save(org)
        enable.assert_called_once()
        self.assertTrue(result["saved"])
        self.assertTrue(fop_mode.is_fop_mode())
        self.assertEqual(frappe.db.get_single_value("BeeOne Settings", "use_crm"), 0)
        self.assertIn('"use_crm": 1', frappe.db.get_default(fop_mode.SAVED_KEY))
        self.save(org, 0)
        self.assertFalse(fop_mode.is_fop_mode())
        self.assertEqual(frappe.db.get_single_value("BeeOne Settings", "use_crm"), 1)


class TestFreePlanTexts(BeeOneTestCase):
    """T-3101: the free plan «ФОП» has the Telegram reminders; no text names the plan «Преміум» that does not exist."""

    def test_free_plan_is_allowed_and_the_refusal_names_no_premium_plan(self):
        with patch("beeone_app.company.fop_mode.fop_premium", return_value=True):
            self.assertIsNone(fop_telegram._require_premium())
        self.assertNotIn("Преміум", fop_telegram.NOT_PREMIUM)
        self.assertNotIn("Преміум", fop_telegram.KIND_MESSAGES["subscription"])
        with patch("beeone_app.company.fop_mode.fop_premium", return_value=False), patch.object(fop_telegram, "fop_premium", return_value=False):
            with self.assertRaises(frappe.PermissionError):
                fop_telegram._require_premium()
