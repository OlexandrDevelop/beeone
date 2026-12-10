# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2791: the mobile interface of the manager (/m) — docs/компанія/мобільний-застосунок-керівника.md.

The shell is the core's (`frappe.beeone.mobile`: manifest, service worker, devices, Web Push), the screens are the app's
(`beeone_app.mobile`). The screens take their figures from the functions of the desktop widgets, so the tests compare
them with those functions; the approvals go through the commands of the payment request with its rights; the push is
checked up to the encrypted request (the network is replaced), and a demo site sends nothing outwards.
"""

import base64
import json
from unittest.mock import patch

import frappe
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from frappe.beeone import demo_mode
from frappe.beeone.mobile import api, push, shell
from frappe.utils import add_days, getdate, nowdate

from beeone_app.company.dashboard import widgets_money
from beeone_app.desk_widgets import common, debts, payments, sales
from beeone_app.mobile import events, screens
from beeone_app.money.cash_forecast import alerts
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_cash_box, make_currency, make_organization, make_user
from beeone_app.tests.factories.counterparties import make_counterparty
from beeone_app.tests.factories.money import make_cash_flow_item, post_cash_balance, post_payment_calendar
from beeone_app.tests.factories.payroll import make_employee


def blocks_of(data, kind):
    return [b for b in data["blocks"] if b["type"] == kind]


def browser_keys():
    """A browser subscription: the key pair and the secret it would send."""
    key = ec.generate_private_key(ec.SECP256R1())
    secret = b"0123456789abcdef"
    return key, {"endpoint": "https://push.example.test/send/abc", "keys": {"p256dh": push.b64e(push._point(key.public_key())), "auth": push.b64e(secret)}}


def decrypt(body: bytes, key, secret: bytes) -> bytes:
    """What the browser does with the body of a message (RFC 8291)."""
    salt, sender = body[:16], body[21:21 + body[20]]
    sealed = body[21 + body[20]:]
    shared = key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender))
    prk = HKDF(hashes.SHA256(), 32, secret, b"WebPush: info\0" + push._point(key.public_key()) + sender).derive(shared)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\0").derive(prk)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\0").derive(prk)
    return AESGCM(cek).decrypt(nonce, sealed, None).rstrip(b"\x02")


class MobileCase(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.today = getdate(nowdate())
        self.org = make_organization().name
        self.uah = make_currency("UAH").name
        self.addCleanup(frappe.set_user, "Administrator")


class TestShell(MobileCase):
    def test_manifest_and_service_worker_are_served(self):
        manifest = shell.file_response("/m/manifest.webmanifest")
        self.assertEqual(manifest.mimetype, "application/manifest+json")
        data = json.loads(manifest.get_data())
        self.assertEqual((data["display"], data["start_url"], data["scope"]), ("standalone", "/m", "/m"))
        self.assertTrue({"192x192", "512x512"} <= {i["sizes"] for i in data["icons"]})
        worker = shell.file_response("/m/sw.js")
        self.assertEqual(worker.mimetype, "application/javascript")
        self.assertEqual(worker.headers["Service-Worker-Allowed"], "/m")
        self.assertIn("addEventListener(\"push\"", worker.get_data(as_text=True))
        self.assertIsNone(shell.file_response("/m/other"))

    def test_the_hook_is_registered_before_the_demo_hook(self):
        hooks = frappe.get_hooks("before_request")
        self.assertLess(hooks.index("frappe.beeone.mobile.shell.before_request"), hooks.index("frappe.beeone.demo_mode.before_request"))

    def test_bottom_bar_screens(self):
        boot = api.bootstrap()
        tabs = [s["tab"] for s in boot["screens"]]
        for tab in ("today", "money", "sales", "approvals"):
            self.assertIn(tab, tabs)
        self.assertEqual(boot["vapid_key"], push.public_key())
        self.assertIn("today", [s["id"] for s in boot["screens"]])
        self.assertEqual({e["id"] for e in boot["events"]}, {"payment_received", "cash_gap", "approval_needed"})

    def test_the_shell_files_exist(self):
        html = frappe.get_app_path("frappe", "www", "m", "index.html")
        text = open(html, encoding="utf-8").read()
        self.assertIn("/m/manifest.webmanifest", text)
        self.assertIn("apple-mobile-web-app-capable", text)

    def test_screen_needs_the_right(self):
        user = make_user(roles=["Ініціатор"]).name
        frappe.set_user(user)
        self.assertNotIn("sales", [s["id"] for s in api.visible_screens()])
        with self.assertRaises(frappe.PermissionError):
            api.screen("sales")


class TestScreens(MobileCase):
    def setUp(self):
        super().setUp()
        self.box = make_cash_box(organization=self.org).name
        post_cash_balance(self.org, "cash", self.box, self.uah, 1000, kind="receipt")
        self.partner = make_counterparty()
        post_payment_calendar(self.org, "PAY-1", add_days(self.today, 3), direction="payment", amount_currency=5000, counterparty=self.partner.name)

    def test_today_matches_the_widgets(self):
        data = screens.today()
        kpis = blocks_of(data, "kpi")
        self.assertEqual(kpis[0]["value"], float(widgets_money.compute_cash({})["value"]))
        plan = payments.payment_plan({})
        gap = kpis[1]
        self.assertEqual(gap["tone"], "bad")  # 1000 on the box, 5000 to pay in 3 days
        self.assertEqual(gap["value"], plan["first_gap"]["shortfall"])
        self.assertIn(frappe.utils.formatdate(plan["first_gap"]["date"]), gap["label"])
        sales_kpi = blocks_of(data, "kpis")[0]["items"][0]
        self.assertEqual(sales_kpi["value"], sales.totals({}, self.today, self.today)["revenue"])

    def test_money_matches_the_payment_plan(self):
        data = screens.money()
        plan = payments.payment_plan({"days": 30})
        chart = blocks_of(data, "chart")[0]
        self.assertEqual(len(chart["series"][0]["values"]), 30)
        self.assertEqual(chart["series"][0]["values"], plan["forecast"])
        accounts = next(b for b in blocks_of(data, "list") if b["title"] == "Рахунки й каси")
        self.assertIn(1000.0, [i["value"] for i in accounts["items"]])
        payments_list = next(b for b in blocks_of(data, "list") if b["title"] == "Ближчі платежі")
        self.assertEqual([i["value"] for i in payments_list["items"]], [5000.0])

    def test_no_gap_without_payments(self):
        frappe.db.delete("Payment Calendar", {"organization": self.org})
        with patch.object(payments, "payment_plan", return_value={**payments.payment_plan({}), "first_gap": None}):
            kpis = blocks_of(screens.today(), "kpi")
        self.assertEqual(kpis[1]["tone"], "ok")

    def test_sales_screen_periods(self):
        for period in ("day", "week", "month"):
            data = screens.sales_screen({"period": period})
            self.assertEqual(blocks_of(data, "switch")[0]["value"], period)
            start, end = screens._sales_range(period)
            revenue = blocks_of(data, "kpi")[0]["value"]
            self.assertEqual(revenue, sales.totals({}, start, end)["revenue"])
        self.assertEqual(blocks_of(screens.sales_screen({"period": "x"}), "switch")[0]["value"], "month")

    def test_debts_screen_matches_the_widget(self):
        data = screens.debts_screen()
        widget = debts.debts({})
        items = blocks_of(data, "kpis")[0]["items"]
        self.assertEqual(items[0]["value"], widget["receivables"]["total"])
        self.assertEqual(items[1]["value"], widget["receivables"]["overdue"])


class TestApprovals(MobileCase):
    def setUp(self):
        super().setUp()
        self.partner = make_counterparty()
        self.box = make_cash_box(organization=self.org)
        employee = make_employee(organization=self.org)
        from beeone_app.tests.factories.counterparties import make_counterparty_contract

        self.contract = make_counterparty_contract(counterparty=self.partner.name, organization=self.org)
        self.values = {
            "doctype": "Payment Request", "organization": self.org, "requester": employee.name, "counterparty": self.partner.name,
            "contract": self.contract.name, "cash_kind": "cash", "cash_box": self.box.name, "currency": self.uah,
            "exchange_rate": 1, "exchange_multiplicity": 1, "cash_flow_item": make_cash_flow_item(direction="payment").name,
            "posting_date": str(self.today), "document_amount": 1200, "payment_date": str(add_days(self.today, 2)), "payment_purpose": "Оплата за товар",
        }

    def request(self, state="pending"):
        doc = frappe.get_doc({**self.values, "approval_state": "draft"}).insert(ignore_permissions=True)
        if state == "pending":
            doc.flags.approval_command = True
            doc.approval_state = "pending"
            doc.save(ignore_permissions=True)
        return doc

    def test_pending_request_is_listed_with_the_rights(self):
        doc = self.request()
        block = blocks_of(screens.approvals(), "approvals")[0]
        item = next(i for i in block["items"] if i["name"] == doc.name)
        self.assertEqual((item["amount"], item["subtitle"]), (1200.0, "Оплата за товар"))
        self.assertTrue(block["can_decide"])  # Administrator holds the role of the head
        draft = self.request(state="draft")
        self.assertNotIn(draft.name, [i["name"] for i in blocks_of(screens.approvals(), "approvals")[0]["items"]])

    def test_head_approves_with_a_comment(self):
        doc = self.request()
        result = screens.approve(doc.name, "Погоджую")
        self.assertEqual(result["approval_state"], "approved")
        stored = frappe.db.get_value("Payment Request", doc.name, ["approval_state", "approved_by"], as_dict=True)
        self.assertEqual((stored.approval_state, stored.approved_by), ("approved", "Administrator"))
        self.assertTrue(frappe.db.exists("Comment", {"reference_doctype": "Payment Request", "reference_name": doc.name, "content": "Погоджую"}))

    def test_head_rejects_only_with_a_reason(self):
        doc = self.request()
        with self.assertRaises(frappe.ValidationError):
            screens.reject(doc.name, " ")
        self.assertEqual(frappe.db.get_value("Payment Request", doc.name, "approval_state"), "pending")
        result = screens.reject(doc.name, "Немає бюджету")
        self.assertEqual(result["approval_state"], "rejected")
        self.assertEqual(frappe.db.get_value("Payment Request", doc.name, "rejection_reason"), "Немає бюджету")

    def test_non_head_cannot_decide(self):
        doc = self.request()
        user = make_user(roles=["Ініціатор"]).name
        frappe.set_user(user)
        self.assertFalse(screens.can_decide())
        with self.assertRaises(frappe.PermissionError):
            screens.approve(doc.name)
        with self.assertRaises(frappe.PermissionError):
            screens.reject(doc.name, "ні")
        frappe.set_user("Administrator")
        self.assertEqual(frappe.db.get_value("Payment Request", doc.name, "approval_state"), "pending")


class TestPush(MobileCase):
    def setUp(self):
        super().setUp()
        self.user = make_user(roles=["Керівник"]).name
        self.other = make_user().name
        self.key, self.subscription = browser_keys()
        frappe.set_user(self.user)

    def register(self, **values):
        return api.register_device(self.subscription, "Android", **values)

    def test_subscription_is_saved_once_and_can_be_revoked(self):
        first = self.register()
        self.assertEqual(self.register()["name"], first["name"])
        devices = api.devices()
        self.assertEqual([d["label"] for d in devices], ["Android"])
        self.assertEqual(set(devices[0]["events"]), {"payment_received", "cash_gap", "approval_needed"})
        api.set_events(first["name"], ["cash_gap", "unknown"])
        self.assertEqual(api.devices()[0]["events"], ["cash_gap"])
        self.assertEqual(api.revoke_device(first["name"])["revoked"], first["name"])
        self.assertEqual(api.devices(), [])

    def test_revoking_a_device_ends_its_session(self):
        import hashlib

        sid = frappe.generate_hash(length=40)
        frappe.db.sql("""insert into "tabSessions" (sessiondata, user, ipaddress, lastupdate, device, status, sid)
            values ('{}', %s, '127.0.0.1', now(), 'desktop', 'Active', %s)""", (self.user, sid))
        name = self.register()["name"]
        frappe.db.set_value("Mobile Device", name, "session_hash", hashlib.sha256(sid.encode()).hexdigest())
        self.assertEqual(api.revoke_device(name)["sessions_ended"], 1)
        self.assertFalse(frappe.db.sql("""select 1 from "tabSessions" where sid = %s""", sid))

    def test_user_touches_only_their_devices(self):
        name = self.register()["name"]
        frappe.set_user(self.other)
        with self.assertRaises(frappe.PermissionError):
            api.revoke_device(name)
        with self.assertRaises(frappe.PermissionError):
            api.set_events(name, [])

    def test_wrong_subscription_is_refused(self):
        with self.assertRaises(frappe.ValidationError):
            api.register_device({"endpoint": "http://x", "keys": {"p256dh": "a", "auth": "b"}})
        with self.assertRaises(frappe.ValidationError):
            api.register_device({"endpoint": "https://x"})

    def test_message_is_encrypted_for_the_browser_and_signed(self):
        self.register()
        sent = []
        with patch.object(push, "_post", side_effect=lambda endpoint, body, headers: sent.append((endpoint, body, headers)) or 201):
            result = push.notify("cash_gap", [self.user], "Касовий розрив", "з 12.12", "/m#money")
        self.assertEqual(result, {"devices": 1, "skipped": None})
        endpoint, body, headers = sent[0]
        self.assertEqual(endpoint, self.subscription["endpoint"])
        message = json.loads(decrypt(body, self.key, b"0123456789abcdef"))
        self.assertEqual((message["title"], message["event"], message["url"]), ("Касовий розрив", "cash_gap", "/m#money"))
        self.assertEqual(headers["Content-Encoding"], "aes128gcm")
        self.assertTrue(headers["Authorization"].startswith("vapid t="))
        self.assertIn("k=" + push.public_key(), headers["Authorization"])

    def test_only_devices_with_the_event_get_it(self):
        name = self.register()["name"]
        api.set_events(name, ["approval_needed"])
        with patch.object(push, "_post", return_value=201) as post:
            self.assertEqual(push.notify("payment_received", [self.user], "x")["skipped"], "no devices")
            self.assertEqual(push.notify("approval_needed", [self.user], "x")["devices"], 1)
        self.assertEqual(post.call_count, 1)

    def test_gone_subscription_removes_the_device(self):
        self.register()
        with patch.object(push, "_post", return_value=410):
            push.notify("cash_gap", [self.user], "x")
        self.assertEqual(api.devices(), [])

    def test_demo_mode_sends_nothing_outwards(self):
        self.register()
        with patch.object(demo_mode, "enabled", return_value=True), patch.object(push, "_post") as post:
            self.assertEqual(push.notify("cash_gap", [self.user], "x"), {"devices": 0, "skipped": "demo"})
            self.assertEqual(push.deliver([d["name"] for d in api.devices()], {"title": "x"}), {"sent": 0, "removed": 0, "failed": 0})
            self.assertEqual(api.register_device(self.subscription, "x"), {"demo": 1, "name": None})
        post.assert_not_called()

    def test_payment_received_event(self):
        self.register()
        doc = frappe.get_doc({"doctype": "Bank Receipt", "operation_kind": "customer_payment", "organization": self.org, "document_amount": 500,
                              "currency": self.uah, "counterparty": make_counterparty().name})
        with patch.object(push, "notify") as notify, patch("beeone_app.money.cash_forecast.alerts.responsible_users", return_value=[self.user]):
            events.on_payment_received(doc)
            events.on_payment_received(frappe.get_doc({**doc.as_dict(), "operation_kind": "other"}))
        notify.assert_called_once()
        self.assertEqual(notify.call_args.args[:2], ("payment_received", [self.user]))
        self.assertIn("500.00", notify.call_args.args[3])

    def test_cash_gap_alert_goes_to_the_devices(self):
        frappe.set_user("Administrator")
        with patch.object(events, "on_cash_gap") as sent, patch.object(alerts.summary, "first_gap", return_value={
                "date": self.today, "shortfall": 10, "min_balance": -10, "min_date": self.today, "gaps": 1}), \
                patch.object(alerts, "responsible_users", return_value=[self.user]), \
                patch.object(alerts, "get_settings", return_value=frappe._dict(alert_enabled=1, alert_days=30)):
            created = alerts.check_cash_gaps(self.today)
        self.assertGreaterEqual(created, 1)  # one alert per organization of the site, each one goes to the devices too
        self.assertEqual(sent.call_count, created)
        self.assertEqual(sent.call_args.args[0], self.user)

    def test_approval_needed_event_skips_the_author(self):
        doc = frappe._dict(approval_state="pending", owner=self.user, counterparty=None, document_amount=10, currency="UAH",
                           has_value_changed=lambda f: True)
        with patch.object(push, "notify") as notify:
            events.on_approval_needed(doc)
        users = notify.call_args.args[1]
        self.assertNotIn(self.user, users)
