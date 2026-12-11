# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2812: Facebook / Instagram Lead Ads through the one Meta app of BeeOne — «Підключити Facebook», the lead handed over
by the admin (signed with Ed25519), «Відключити»; the own-keys mode «live» and the emulator are unchanged.

Source of truth: docs/crm/автоприйом-заявок.md («Підключення через BeeOne»). The admin is replaced by a fake
`admin_post` and by a test signing key (the public half takes the place of the key built into the platform).
"""

import base64
import json
from types import SimpleNamespace
from unittest import mock

import frappe
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from frappe.beeone import subscription
from frappe.utils import add_to_date, now_datetime

from beeone_app.crm import lead_capture as capture
from beeone_app.crm import lead_capture_meta as meta
from beeone_app.crm.doctype.meta_lead_ads_settings import meta_lead_ads_settings as card
from beeone_app.tests.crm.test_t2795_lead_capture import Capture
from beeone_app.tests.factories.crm import make_lead

PRIVATE = Ed25519PrivateKey.generate()
PUBLIC = base64.b64encode(PRIVATE.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
ADMIN = "https://admin.test"


def admin_sign(payload, key=PRIVATE):
    return base64.b64encode(key.sign(subscription.canonical(payload))).decode()


class FakeAdmin:
    """The admin of BeeOne as the site sees it: the calls it got, the pages it knows for this site."""

    def __init__(self):
        self.calls, self.pages, self.status = [], [], {}

    def __call__(self, url, body, headers):
        method = url.rsplit(".", 1)[-1]
        self.calls.append((method, url, body, headers))
        if self.status.get(method):
            return self.status[method], {}
        if method == "start":
            return 200, {"url": "https://www.facebook.com/v24.0/dialog/oauth?state=x"}
        if method == "pages":
            return 200, {"pages": self.pages}
        return 200, {"ok": True}


class Central(Capture):
    def setUp(self):
        super().setUp()
        self.admin = FakeAdmin()
        for target, name, value in ((meta, "admin_post", self.admin), (meta, "admin_key", lambda: ("bo_key", ADMIN)),
                                    (subscription, "PUBLIC_KEY", PUBLIC)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.instance_id = frappe.db.get_single_value("BeeOne Account", "instance_id")
        self.page_id = str(frappe.utils.random_string(12))
        self.connection = self.make_connection(page_id=self.page_id, page_name="Baumax", connected_on=now_datetime())

    def make_connection(self, **values):
        data = {"doctype": "Meta Lead Ads Settings", "title": "FB central", "source": self.source.name,
                "responsible": self.employee, "mode": "central", "task_hours": 1,
                "field_map": [{"incoming": "question", "target": "comment"}]}
        data.update(values)
        return frappe.get_doc(data).insert(ignore_permissions=True)

    def graph_lead(self, leadgen_id, **values):
        data = {"id": leadgen_id, "platform": "ig", "campaign_name": "Зима", "adset_name": "Київ", "ad_name": "Банер",
                "field_data": [{"name": "full_name", "values": ["Марія Коваль"]},
                               {"name": "phone_number", "values": [self.new_phone()]},
                               {"name": "question", "values": ["Доставка?"]}]}
        data.update(values)
        return data

    def payload(self, leadgen_id=None, page_id=None, **values):
        leadgen_id = leadgen_id or "lg" + frappe.utils.random_string(10)
        data = {"instance_id": self.instance_id, "page_id": page_id or self.page_id, "leadgen_id": leadgen_id,
                "lead": self.graph_lead(leadgen_id), "issued_at": now_datetime().strftime("%Y-%m-%d %H:%M:%S")}
        data.update(values)
        return data

    def deliver(self, payload, signature=None):
        body = json.dumps({"payload": payload, "signature": signature if signature is not None else admin_sign(payload)}).encode()
        frappe.set_user("Guest")
        frappe.local.form_dict = frappe._dict()
        frappe.local.request = SimpleNamespace(headers={}, remote_addr=self.ip, method="POST", get_data=lambda: body)
        frappe.local.request_ip = self.ip
        frappe.local.response = frappe._dict()
        try:
            answer = meta.central_delivery()
        finally:
            frappe.set_user("Administrator")
        return answer, frappe.local.response.get("http_status_code", 200)


class TestCentralDelivery(Central):
    """AC3: the lead handed over by the admin goes through the same intake: duplicates, distribution, journal."""

    def test_signed_lead_of_the_connected_page_makes_a_lead(self):
        payload = self.payload()
        answer, status = self.deliver(payload)
        self.assertEqual((answer["ok"], status), (True, 200))
        self.assertEqual(answer["results"][0]["result"], "created")
        lead = frappe.get_doc("Lead", answer["results"][0]["lead"])
        self.assertEqual((lead.lead_name, lead.source, lead.responsible, lead.capture_channel),
                         ("Марія Коваль", self.source.name, self.employee, "meta"))
        self.assertEqual((lead.utm_source, lead.utm_medium, lead.utm_campaign, lead.utm_term, lead.utm_content),
                         ("instagram", "lead_ads", "Зима", "Київ", "Банер"))
        self.assertIn("Доставка?", lead.comment)
        log = frappe.get_all(capture.LOG, filters={"external_id": payload["leadgen_id"]},
                             fields=["result", "lead", "meta_connection", "channel"])
        self.assertEqual([(r.result, r.lead, r.meta_connection, r.channel) for r in log],
                         [("created", lead.name, self.connection.name, "meta")])
        self.assertEqual(frappe.db.count("Task Entry", {"lead": lead.name}), 1)

    def test_redelivery_is_not_taken_twice_and_a_known_phone_joins_the_open_lead(self):
        payload = self.payload()
        self.deliver(payload)
        answer, status = self.deliver(payload)
        self.assertEqual((answer["results"][0]["result"], status), ("duplicate_delivery", 200))
        lead = make_lead(main_phone="+" + self.digits, main_email="").name
        payload = self.payload(lead=self.graph_lead("x", field_data=[{"name": "phone_number", "values": ["0" + self.digits[3:]]}]))
        answer, _status = self.deliver(payload)
        self.assertEqual((answer["results"][0]["result"], answer["results"][0]["lead"]), ("appended", lead))

    def test_round_robin_of_the_connection_is_used(self):
        from beeone_app.tests.crm.test_t2795_lead_capture import working_employee

        second = working_employee()
        self.connection.update({"distribution": "round_robin", "responsible": None,
                                "assignees": [{"employee": self.employee}, {"employee": second}]})
        self.connection.save(ignore_permissions=True)
        owners = [frappe.db.get_value("Lead", self.deliver(self.payload())[0]["results"][0]["lead"], "responsible") for _i in range(2)]
        self.assertEqual(sorted(owners), sorted([self.employee, second]))

    def test_a_wrong_signature_another_installation_or_an_old_request_is_refused(self):
        other = Ed25519PrivateKey.generate()
        cases = [
            (self.payload(), "bm90LWEtc2lnbmF0dXJl"),
            (self.payload(), ""),
            (self.payload(), None, other),
            (self.payload(issued_at=add_to_date(now_datetime(), minutes=-30).strftime("%Y-%m-%d %H:%M:%S")), None),
        ]
        if self.instance_id:
            cases.append((self.payload(instance_id="someone-else"), None))
        else:
            # a site that knows its installation compares it with the one the admin signed
            frappe.db.set_single_value("BeeOne Account", "instance_id", "this-site")
            frappe.clear_document_cache("BeeOne Account", "BeeOne Account")
            cases.append((self.payload(instance_id="someone-else"), None))
        for case in cases:
            payload, signature = case[0], case[1]
            if signature is None:
                signature = admin_sign(payload, case[2] if len(case) > 2 else PRIVATE)
            answer, status = self.deliver(payload, signature)
            self.assertEqual((answer["ok"], status), (False, 403), case)
        self.assertEqual(frappe.db.count("Lead", {"source": self.source.name}), 0)
        reasons = {r.reason for r in self.logs(channel="meta")}
        self.assertEqual(reasons, {meta.ADMIN_SIGNATURE})

    def test_an_unknown_page_is_refused_and_logged(self):
        # a central connection without a page (not connected yet) takes nothing: it does not mean «every page»
        self.make_connection(title="Not connected")
        answer, status = self.deliver(self.payload(page_id="404404"))
        self.assertEqual((answer["ok"], status), (False, 404))
        self.assertEqual(self.logs(channel="meta")[-1].reason, "Сторінку не підключено")
        # an inactive connection does not take its page either
        self.connection.db_set("is_active", 0)
        answer, status = self.deliver(self.payload())
        self.assertEqual(status, 404)
        self.assertEqual(frappe.db.count("Lead", {"source": self.source.name}), 0)

    def test_the_webhook_of_meta_itself_does_not_take_a_central_connection(self):
        # the central card keeps no app secret: a request signed with an empty secret is refused as before
        body = meta.delivery_body(meta.emulator_register(), self.page_id)
        frappe.set_user("Guest")
        frappe.local.form_dict = frappe._dict()
        frappe.local.request = SimpleNamespace(headers={meta.SIGNATURE_HEADER: meta.sign("", body)}, remote_addr=self.ip,
                                               method="POST", get_data=lambda: body)
        frappe.local.response = frappe._dict()
        try:
            answer = meta.webhook()
        finally:
            frappe.set_user("Administrator")
        self.assertEqual((answer["ok"], frappe.local.response["http_status_code"]), (False, 403))


class TestConnectCard(Central):
    """AC1: «Підключити Facebook» → the page chosen in the admin → «Підключено»; «Відключити»; no key typed."""

    def test_connect_start_asks_the_admin_with_the_key_and_the_address_of_the_card(self):
        fresh = self.make_connection(title="New")
        answer = card.connect_start(fresh.name)
        self.assertTrue(answer["url"].startswith("https://www.facebook.com/"))
        method, url, body, headers = self.admin.calls[-1]
        self.assertEqual((method, url), ("start", ADMIN + "/api/method/beeone_admin.api.meta.start"))
        self.assertEqual(headers, {subscription.KEY_HEADER: "bo_key"})
        self.assertEqual(body["connection"], fresh.name)
        self.assertTrue(body["return_url"].endswith("/desk/meta-lead-ads-settings/" + frappe.utils.quote(fresh.name)))

    def test_connect_finish_keeps_the_page_the_admin_confirms(self):
        fresh = self.make_connection(title="New")
        page = self.page_id + "2"
        self.admin.pages = [{"page_id": page, "page_name": "Baumax Kyiv", "connected_on": "2026-12-11 10:00:00"}]
        card.connect_finish(fresh.name, page)
        fresh.reload()
        self.assertEqual((fresh.mode, fresh.page_id, fresh.page_name, str(fresh.connected_on), fresh.is_active),
                         ("central", page, "Baumax Kyiv", "2026-12-11 10:00:00", 1))
        # the address of the browser is not trusted: a page the admin does not confirm is refused
        with self.assertRaises(frappe.ValidationError):
            card.connect_finish(fresh.name, "999")
        # one page belongs to one card of the site
        other = self.make_connection(title="Other")
        with self.assertRaises(frappe.ValidationError):
            card.connect_finish(other.name, page)

    def test_an_emulator_card_turns_central_with_connect(self):
        emu = self.make_connection(title="Emu", mode="emulator")
        self.admin.pages = [{"page_id": self.page_id + "7", "page_name": "P", "connected_on": "2026-12-11 10:00:00"}]
        card.connect_finish(emu.name, self.page_id + "7")
        self.assertEqual(frappe.db.get_value("Meta Lead Ads Settings", emu.name, "mode"), "central")

    def test_disconnect_asks_the_admin_and_clears_the_page(self):
        card.disconnect(self.connection.name)
        self.assertEqual(self.admin.calls[-1][0], "disconnect")
        self.assertEqual(self.admin.calls[-1][2], {"page_id": self.page_id})
        self.connection.reload()
        self.assertEqual((self.connection.mode, self.connection.page_id, self.connection.page_name, self.connection.connected_on),
                         ("central", None, None, None))
        answer, status = self.deliver(self.payload())
        self.assertEqual(status, 404)

    def test_disconnect_of_a_page_the_admin_no_longer_has_clears_the_card_too(self):
        self.admin.status["disconnect"] = 404
        card.disconnect(self.connection.name)
        self.assertIsNone(frappe.db.get_value("Meta Lead Ads Settings", self.connection.name, "page_id"))

    def test_a_refusal_of_the_admin_is_shown(self):
        self.admin.status["start"] = 401
        with self.assertRaises(meta.AdminError):
            card.connect_start(self.connection.name)
        self.admin.status["disconnect"] = 503
        with self.assertRaises(meta.AdminError):
            card.disconnect(self.connection.name)
        self.assertEqual(frappe.db.get_value("Meta Lead Ads Settings", self.connection.name, "page_id"), self.page_id)

    def test_central_needs_no_secret_but_the_installation_key(self):
        self.assertFalse(self.connection.get_password("app_secret", raise_exception=False))
        with mock.patch.object(meta, "admin_key", lambda: (None, ADMIN)):
            with self.assertRaises(frappe.ValidationError):
                self.make_connection(title="No key")
            self.assertFalse(meta.central_available())

    def test_the_card_tells_the_form_whether_central_is_available(self):
        doc = frappe.get_doc("Meta Lead Ads Settings", self.connection.name)
        doc.run_method("onload")
        self.assertTrue(doc.get_onload().get("central_available"))

    def test_send_test_lead_works_in_central_mode(self):
        answer = card.send_test_lead(self.connection.name)
        self.assertEqual(answer["results"][0]["result"], "created")
        self.assertEqual(frappe.db.get_value("Lead", answer["results"][0]["lead"], "source"), self.source.name)


class TestUnchanged(Central):
    """AC4: the own-keys mode «live» and the emulator work as before."""

    def test_live_still_requires_its_secrets_and_fetches_through_the_graph_api(self):
        with self.assertRaises(frappe.ValidationError):
            frappe.get_doc({"doctype": "Meta Lead Ads Settings", "title": "L", "source": self.source.name,
                            "responsible": self.employee, "mode": "live"}).insert(ignore_permissions=True)
        frappe.get_doc({"doctype": "Meta Lead Ads Settings", "title": "Live", "source": self.source.name,
                        "responsible": self.employee, "mode": "live", "page_id": "4242", "app_secret": "own",
                        "verify_token": "v", "page_access_token": "PAT", "task_hours": 1}).insert(ignore_permissions=True)
        body = json.dumps({"object": "page", "entry": [{"id": "4242", "changes": [{"field": "leadgen", "value": {
            "leadgen_id": "l1", "page_id": "4242"}}]}]}).encode()
        frappe.set_user("Guest")
        frappe.local.request = SimpleNamespace(headers={meta.SIGNATURE_HEADER: meta.sign("own", body)}, remote_addr=self.ip,
                                               method="POST", get_data=lambda: body)
        frappe.local.response = frappe._dict()
        try:
            with mock.patch.object(meta, "graph_get", return_value=self.graph_lead("l1")) as get:
                answer = meta.webhook()
        finally:
            frappe.set_user("Administrator")
        self.assertEqual(answer["results"][0]["result"], "created")
        self.assertEqual(get.call_args.args[1]["access_token"], "PAT")

    def test_emulator_test_lead_still_goes_through_the_signed_webhook(self):
        emu = self.make_connection(title="Emu", mode="emulator", page_id=None, page_name=None, connected_on=None)
        self.assertTrue(emu.get_password("app_secret"))
        answer = card.send_test_lead(emu.name)
        self.assertEqual(answer["results"][0]["result"], "created")

    def test_connect_is_refused_for_a_live_card(self):
        live = frappe.get_doc({"doctype": "Meta Lead Ads Settings", "title": "Live", "source": self.source.name,
                               "responsible": self.employee, "mode": "live", "app_secret": "own", "verify_token": "v",
                               "page_access_token": "PAT", "task_hours": 1}).insert(ignore_permissions=True)
        with self.assertRaises(frappe.ValidationError):
            card.connect_start(live.name)
        self.assertEqual(self.admin.calls, [])


class TestSchema(Central):
    """The new fields and the option «central» on a populated site: a reload keeps every card, a repeat changes nothing."""

    def test_reload_keeps_the_cards_and_is_repeatable(self):
        live = frappe.get_doc({"doctype": "Meta Lead Ads Settings", "title": "Live", "source": self.source.name,
                               "responsible": self.employee, "mode": "live", "page_id": "4242", "app_secret": "own",
                               "verify_token": "v", "page_access_token": "PAT", "task_hours": 1}).insert(ignore_permissions=True)
        fields = ["title", "mode", "page_id", "page_name", "connected_on", "source", "responsible", "is_active"]
        before = {n: frappe.db.get_value("Meta Lead Ads Settings", n, fields, as_dict=True) for n in (live.name, self.connection.name)}
        for _i in range(2):
            frappe.reload_doctype("Meta Lead Ads Settings", force=True)
        after = {n: frappe.db.get_value("Meta Lead Ads Settings", n, fields, as_dict=True) for n in before}
        self.assertEqual(after, before)
        self.assertEqual(frappe.get_doc("Meta Lead Ads Settings", live.name).get_password("page_access_token"), "PAT")

    def test_new_names_are_translated(self):
        import csv
        from pathlib import Path

        path = Path(capture.__file__).resolve().parent / "translations" / "uk.csv"
        with path.open(encoding="utf-8") as stream:
            translated = {row[0] for row in csv.reader(stream) if len(row) >= 2 and row[1]}
        labels = {f.label for f in frappe.get_meta("Meta Lead Ads Settings").fields if f.label}
        description = frappe.get_meta("Meta Lead Ads Settings").get_field("mode").description
        js = ["Connect Facebook", "Disconnect", "Connected: {0} (since {1})", "Not connected: press «Connect Facebook»",
              "Facebook page connected", "The login of Facebook was cancelled", "central"]
        self.assertEqual([x for x in [*sorted(labels), description, *js] if x not in translated], [])
