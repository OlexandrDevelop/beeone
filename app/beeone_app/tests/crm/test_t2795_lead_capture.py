# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2795: automatic intake of leads — the form of any site, the webhook, Facebook / Instagram Lead Ads, UTM, the glue of duplicates.

Source of truth: docs/crm/автоприйом-заявок.md. The endpoints are called as functions with a prepared request
(form_dict, headers, IP): the same code the web server runs.
"""

import csv
import json
import random
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import frappe

from beeone_app.crm import lead_capture as capture
from beeone_app.crm import lead_capture_embed as embed
from beeone_app.crm import lead_capture_meta as meta
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories import make
from beeone_app.tests.factories.counterparties import make_contact_info, make_counterparty
from beeone_app.tests.factories.crm import make_lead, make_lead_source
from beeone_app.tests.factories.payroll import make_working_employee

SITE = "https://shop.example.com"


def working_employee():
    from beeone_app.payroll.employee_history import refresh_current_fields

    employee = make_working_employee().name
    refresh_current_fields(employee)
    return employee


class Capture(BeeOneTestCase):
    module = "crm"

    def setUp(self):
        super().setUp()
        self.employee = working_employee()
        self.addCleanup(frappe.set_user, "Administrator")
        self.source = make_lead_source()
        self.ip = f"10.{random.randint(1, 250)}.{random.randint(1, 250)}.{random.randint(1, 250)}"
        # a phone and an e-mail of this test only: nothing a previous run could leave in the site matches them
        tail = "".join(random.choice("0123456789") for _i in range(7))
        self.digits = "38067" + tail
        self.phone = f"+38 067 {tail[:3]} {tail[3:5]} {tail[5:]}"
        self.phone_local = f"067-{tail[:3]}-{tail[3:5]}-{tail[5:]}"
        self.email = f"Ivan{tail}@Example.com"
        self.form = self.make_form()

    def new_phone(self):
        return "+380" + "".join(random.choice("0123456789") for _i in range(9))

    def make_user(self):
        email = f"mgr{random.randint(1, 10**8)}@example.com"
        frappe.get_doc({"doctype": "User", "email": email, "first_name": "Mgr", "last_name": "Test", "send_welcome_email": 0}).insert(ignore_permissions=True)
        return email

    def make_form(self, **values):
        data = {"doctype": "Lead Capture Form", "title": "Site", "source": self.source.name, "responsible": self.employee,
                "allowed_domains": "shop.example.com\n*.partner.org", "task_hours": 1}
        data.update(values)
        return frappe.get_doc(data).insert(ignore_permissions=True)

    def request(self, data, origin=None, headers=None, ip=None):
        # the endpoints are for guests: the session is «Guest» during the call, as on the site (set_user clears the form first)
        frappe.set_user("Guest")
        all_headers = dict(headers or {})
        if origin:
            all_headers["Origin"] = origin
        frappe.local.form_dict = frappe._dict(data)
        frappe.local.request = SimpleNamespace(headers=all_headers, remote_addr=ip or self.ip, method="POST")
        frappe.local.request_ip = ip or self.ip
        frappe.local.response = frappe._dict()
        frappe.local.allow_cors = None

    def post(self, data, origin=SITE, **kw):
        self.request(data, origin=origin, **kw)
        try:
            answer = capture.submit()
        finally:
            frappe.set_user("Administrator")
        return answer, frappe.local.response.get("http_status_code", 200)

    def data(self, **values):
        data = {"token": self.form.token, "name": "Іван Петренко", "phone": self.phone, "email": self.email}
        data.update(values)
        return data

    def logs(self, **filters):
        # of this test only: the requests come from its own IP (the journal of the site may hold other rows)
        filters.setdefault("ip_address", self.ip)
        return frappe.get_all(capture.LOG, filters=filters, fields=["name", "result", "reason", "lead", "channel", "form"],
                              order_by="creation")


class TestForm(Capture):
    """AC1: a form of any site makes a lead with source, responsible, UTM and the page; refusals."""

    def test_site_form_creates_lead_with_source_responsible_utm_and_page(self):
        answer, status = self.post(self.data(
            comment="Хочу прайс", utm_source="google", utm_medium="cpc", utm_campaign="spring", utm_term="шафи",
            utm_content="banner1", page_url="https://shop.example.com/catalog?utm_source=google",
            referrer="https://www.google.com/"))
        self.assertEqual(status, 200)
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["message"], self.form.thanks_text)
        lead = frappe.get_doc("Lead", self.logs()[0].lead)
        self.assertEqual((lead.source, lead.responsible, lead.status), (self.source.name, self.employee, "new"))
        self.assertEqual(lead.lead_name, "Іван Петренко")
        self.assertEqual((lead.utm_source, lead.utm_medium, lead.utm_campaign, lead.utm_term, lead.utm_content),
                         ("google", "cpc", "spring", "шафи", "banner1"))
        self.assertEqual(lead.landing_page, "https://shop.example.com/catalog?utm_source=google")
        self.assertEqual(lead.referrer, "https://www.google.com/")
        self.assertEqual((lead.capture_channel, lead.capture_form), ("form", self.form.name))
        self.assertEqual(lead.comment, "Хочу прайс")
        # the contacts are kept by the register: normalized phone, e-mail without case
        rows = frappe.get_all("Contact Info", filters={"owner_type": "lead", "owner": lead.name}, fields=["type", "presentation", "phone_digits"])
        self.assertIn(("phone", "+" + self.digits, self.digits), [(r.type, r.presentation, r.phone_digits) for r in rows])
        self.assertIn(("email", self.email.lower()), [(r.type, r.presentation) for r in rows])

    def test_cors_header_for_allowed_domain_only(self):
        self.post(self.data(), origin=SITE)
        self.assertEqual(frappe.local.allow_cors, [SITE])
        answer, status = self.post(self.data(phone=self.new_phone()), origin="https://evil.example.org")
        self.assertEqual((answer["ok"], status), (False, 403))
        self.assertIsNone(frappe.local.allow_cors)
        self.assertEqual(self.logs(result="rejected")[0].reason, "Домен не дозволено")

    def test_wildcard_domain_and_www(self):
        self.assertTrue(capture.domain_allowed("https://www.shop.example.com", "shop.example.com"))
        self.assertTrue(capture.domain_allowed("https://a.partner.org:8080", "*.partner.org"))
        self.assertFalse(capture.domain_allowed("https://partner.org", "*.partner.org"))
        self.assertFalse(capture.domain_allowed("https://notshop.example.com", "shop.example.com"))
        self.assertFalse(capture.domain_allowed("https://shop.example.com", ""))

    def test_referer_is_checked_when_there_is_no_origin(self):
        answer, status = self.post(self.data(), origin=None, headers={"Referer": "https://evil.example.org/page"})
        self.assertEqual((answer["ok"], status), (False, 403))

    def test_missing_wrong_and_inactive_token_are_rejected(self):
        answer, status = self.post(self.data(token=""))
        self.assertEqual((answer["ok"], status), (False, 401))
        answer, status = self.post(self.data(token="nope"))
        self.assertEqual(status, 401)
        self.form.db_set("is_active", 0)
        answer, status = self.post(self.data())
        self.assertEqual(status, 403)
        self.assertEqual(frappe.db.count("Lead", {"capture_form": self.form.name}), 0)

    def test_honeypot_rejects(self):
        answer, status = self.post(self.data(hp_url="http://spam.example"))
        self.assertEqual((answer["ok"], status), (False, 400))
        self.assertEqual(frappe.db.count("Lead", {"capture_form": self.form.name}), 0)
        self.assertEqual(self.logs(form=self.form.name, result="rejected")[0].reason, "Запит відхилено")

    def test_phone_or_email_is_required_and_validated(self):
        answer, status = self.post(self.data(phone="", email=""))
        self.assertEqual((status, answer["error"]), (422, "Вкажіть телефон або e-mail"))
        answer, status = self.post(self.data(phone="12"))
        self.assertEqual((status, answer["error"]), (422, "Невірний формат телефону"))
        answer, status = self.post(self.data(email="not-an-email"))
        self.assertEqual((status, answer["error"]), (422, "Невірний формат e-mail"))
        answer, status = self.post(self.data(phone="", email="only@example.com"))
        self.assertEqual(status, 200)
        self.assertEqual(len(self.logs(result="rejected")), 3)

    def test_rate_limit_by_ip_and_token(self):
        with mock.patch.object(capture, "IP_LIMIT", (2, 60)):
            statuses = [self.post(self.data(phone=f"+3805{self.digits[5:]}{i}"[:13]))[1] for i in range(4)]
        self.assertEqual(statuses, [200, 200, 429, 429])
        # a flood is one row of the journal, not one per request
        self.assertEqual(len([r for r in self.logs(result="rejected") if r.reason.startswith("Забагато")]), 1)
        other = self.make_form(title="Other")
        with mock.patch.object(capture, "TOKEN_LIMIT", (1, 60)):
            statuses = [self.post(self.data(token=other.token, phone=f"+3806{self.digits[5:]}{i}"[:13]))[1] for i in range(2)]
        self.assertEqual(statuses, [200, 429])

    def test_json_body_and_bearer_token_without_origin_is_a_webhook(self):
        answer, status = self.post({"name": "Zap", "phone": "0" + self.digits[3:], "message": "hi"}, origin=None,
                                   headers={"Authorization": "Bearer " + self.form.token})
        self.assertEqual(status, 200)
        lead = frappe.get_doc("Lead", self.logs()[0].lead)
        self.assertEqual((lead.capture_channel, lead.comment), ("webhook", "hi"))

    def test_redirect_only_to_an_allowed_domain(self):
        answer, status = self.post(self.data(redirect_to="https://shop.example.com/thanks"))
        self.assertEqual(frappe.local.response.get("type"), "redirect")
        self.assertEqual(frappe.local.response.get("location"), "https://shop.example.com/thanks")
        answer, status = self.post(self.data(phone=self.new_phone(), redirect_to="https://evil.example.org/x"))
        self.assertTrue(answer["ok"])
        self.assertNotIn("location", frappe.local.response)

    def test_embed_code_has_token_endpoint_honeypot_and_both_variants(self):
        script, html = embed.script_code(self.form.token), embed.html_code(self.form.token)
        for code in (script, html):
            self.assertIn(self.form.token, code)
            self.assertIn("beeone_app.crm.lead_capture.submit", code)
            self.assertIn(capture.HONEYPOT, code)
        self.assertIn("<script>", script)
        self.assertIn("utm_source", script)
        self.assertIn("location.href", script)
        self.assertIn('<form method="post"', html)
        self.assertNotIn("<script", html)
        self.form.reload()
        self.form.run_method("onload")
        self.assertIn(self.form.token, self.form.embed_script)

    def test_token_is_generated_and_domains_are_normalized(self):
        form = self.make_form(allowed_domains="HTTPS://Shop.Example.com/page, *.Partner.org:8080")
        self.assertTrue(form.token and form.token != self.form.token)
        self.assertEqual(form.allowed_domains, "shop.example.com\n*.partner.org")
        self.assertFalse(frappe.db.get_value("Lead Capture Form", form.name, "embed_script"))

    def test_round_robin_goes_through_working_employees(self):
        first, second = self.employee, working_employee()
        form = self.make_form(distribution="round_robin", responsible=None,
                              assignees=[{"employee": first}, {"employee": second}])
        picked = []
        for i in range(4):
            self.post(self.data(token=form.token, phone=f"+3809{self.digits[5:]}{i}"[:13], email=""))
            picked.append(frappe.db.get_value("Lead", self.logs()[-1].lead, "responsible"))
        self.assertEqual(picked, [first, second, first, second])

    def test_nobody_working_rejects_with_a_reason(self):
        form = self.make_form(responsible=self.employee)
        frappe.db.set_value("Employee", self.employee, "state", "dismissed")
        answer, status = self.post(self.data(token=form.token))
        self.assertEqual(status, 422)
        self.assertEqual(self.logs(result="rejected")[0].reason, "Відповідальний форми не працює або не вказаний")


class TestDuplicates(Capture):
    """AC2: a repeated request joins the open lead; a known client's request makes a lead linked to the counterparty."""

    def test_same_phone_in_another_format_adds_event_to_the_open_lead(self):
        self.post(self.data())
        lead = self.logs()[0].lead
        answer, status = self.post(self.data(phone=self.phone_local, email="", utm_source="fb", comment="ще раз"))
        self.assertEqual(status, 200)
        self.assertEqual(frappe.db.count("Lead", {"capture_form": self.form.name}), 1)
        log = self.logs()[1]
        self.assertEqual((log.result, log.lead), ("appended", lead))
        event = frappe.get_all("CRM Event", filters={"lead": lead}, fields=["subject", "event_kind", "direction", "state", "result", "responsible"])
        self.assertEqual(len(event), 1)
        self.assertEqual((event[0].subject, event[0].direction, event[0].state, event[0].responsible),
                         ("Повторна заявка", "incoming", "done", self.employee))
        self.assertIn("utm_source: fb", event[0].result)
        self.assertIn("ще раз", event[0].result)
        # the repeated request is not «work»: the lead stays «Новий», the activity is refreshed
        self.assertEqual(frappe.db.get_value("Lead", lead, "status"), "new")
        self.assertEqual(frappe.db.count("Task Entry", {"lead": lead}), 1)

    def test_same_email_in_other_case_joins_too(self):
        self.post(self.data(phone=""))
        self.post(self.data(phone="", email=self.email.upper()))
        self.assertEqual(frappe.db.count("Lead", {"capture_form": self.form.name}), 1)
        self.assertEqual([r.result for r in self.logs()], ["created", "appended"])

    def test_manual_lead_with_national_phone_is_found(self):
        lead = make_lead(main_phone=self.phone_local.replace("-", " "), main_email="").name
        self.post(self.data(email=""))
        self.assertEqual(self.logs()[0].result, "appended")
        self.assertEqual(self.logs()[0].lead, lead)

    def test_converted_or_lost_lead_does_not_block_a_new_one(self):
        self.post(self.data())
        first = self.logs()[0].lead
        frappe.db.set_value("Lead", first, {"status": "lost", "lost_reason": "x"})
        self.post(self.data())
        second = self.logs()[1]
        self.assertEqual(second.result, "created")
        self.assertNotEqual(second.lead, first)

    def test_repeat_notifies_the_responsible(self):
        user = self.make_user()
        frappe.db.set_value("Employee", self.employee, "user", user)
        self.post(self.data())
        before = frappe.db.count("Notification Log", {"for_user": user})
        self.post(self.data())
        notes = frappe.get_all("Notification Log", filters={"for_user": user}, fields=["subject"], order_by="creation")
        self.assertEqual(len(notes), before + 1)
        self.assertTrue(notes[-1].subject.startswith("Повторна заявка"))

    def test_known_counterparty_makes_a_lead_with_the_link(self):
        counterparty = make_counterparty().name
        cp_digits = "38044" + self.digits[5:]
        make_contact_info("counterparty", counterparty, kind="work_phone", presentation="+" + cp_digits,
                          phone_digits=cp_digits)
        answer, status = self.post(self.data(phone="0" + cp_digits[3:]))
        self.assertEqual(status, 200)
        lead = frappe.get_doc("Lead", self.logs()[0].lead)
        self.assertEqual((lead.counterparty, lead.existing_client, lead.status), (counterparty, 1, "new"))
        # «Перетворити»: the lead of an existing client takes its counterparty, not a second one
        before = frappe.db.count("Counterparty")
        self.assertEqual(lead.convert_to_counterparty(), counterparty)
        self.assertEqual(frappe.db.count("Counterparty"), before)
        self.assertEqual(frappe.db.get_value("Lead", lead.name, "status"), "converted")

    def test_counterparty_is_found_by_the_contact_person_email(self):
        counterparty = make_counterparty().name
        person = make("Contact Person", counterparty=counterparty).name
        make_contact_info("contact_person", person, kind="email", type="email", presentation="Boss@Example.com",
                          phone_digits="", phone_country_code="", phone_area_code="", phone_number="")
        self.post(self.data(phone="", email="boss@example.com"))
        self.assertEqual(frappe.db.get_value("Lead", self.logs()[0].lead, "counterparty"), counterparty)

    def test_new_contact_makes_a_plain_lead(self):
        self.post(self.data())
        lead = frappe.get_doc("Lead", self.logs()[0].lead)
        self.assertEqual((lead.existing_client, lead.counterparty), (0, None))


class TestReaction(Capture):
    """AC5: the notification and the task «Зв'язатися із заявником»; every request is in the journal."""

    def test_notification_and_task_with_a_deadline(self):
        user = self.make_user()
        frappe.db.set_value("Employee", self.employee, "user", user)
        form = self.make_form(task_hours=3)
        self.post(self.data(token=form.token))
        lead = self.logs()[0].lead
        task = frappe.get_all("Task Entry", filters={"lead": lead}, fields=["subject", "assignee", "state", "due_date", "posting_date", "priority"])[0]
        self.assertEqual((task.subject, task.assignee, task.state), ("Зв'язатися із заявником: Іван Петренко", self.employee, "new"))
        self.assertEqual((frappe.utils.get_datetime(task.due_date) - frappe.utils.get_datetime(task.posting_date)).total_seconds(), 3 * 3600)
        note = frappe.get_all("Notification Log", filters={"for_user": user, "document_name": lead}, fields=["subject"])
        self.assertEqual(len(note), 1)
        self.assertTrue(note[0].subject.startswith("Нова заявка"))

    def test_every_request_is_in_the_journal_with_result_and_without_the_token(self):
        self.post(self.data())
        self.post(self.data())
        self.post(self.data(hp_url="x"))
        self.post(self.data(token="bad"))
        rows = self.logs()
        self.assertEqual([r.result for r in rows], ["created", "appended", "rejected", "rejected"])
        self.assertEqual(rows[0].form, self.form.name)
        raw = frappe.db.get_value(capture.LOG, rows[0].name, "raw_data")
        self.assertIn("Іван Петренко", raw)
        self.assertNotIn(self.form.token, raw)
        self.assertEqual(frappe.db.get_value(capture.LOG, rows[0].name, "ip_address"), self.ip)
        self.assertEqual(frappe.db.get_value(capture.LOG, rows[0].name, "origin"), SITE)

    def test_the_journal_is_read_only_for_the_desk(self):
        permissions = frappe.get_meta(capture.LOG).permissions
        self.assertTrue(permissions)
        for row in permissions:
            self.assertEqual((row.read, row.write, row.create, row.delete), (1, 0, 0, 0), row.role)


class TestWebhook(Capture):
    """AC3: the webhook takes any names of fields by the mapping of the form."""

    def test_mapping_of_arbitrary_names(self):
        form = self.make_form(field_map=[
            {"incoming": "Клієнт", "target": "name"}, {"incoming": "tel_no", "target": "phone"},
            {"incoming": "mail_addr", "target": "email"}, {"incoming": "wish", "target": "comment"},
            {"incoming": "campaign", "target": "utm_campaign"}, {"incoming": "src", "target": "utm_source"},
            {"incoming": "from_page", "target": "page_url"}])
        answer, status = self.post({"token": form.token, "клієнт": "Олена", "TEL_NO": "0" + self.digits[3:], "mail_addr": "o@example.com",
                                    "wish": "Дзвінок після 18", "campaign": "black", "src": "tilda", "from_page": "https://shop.example.com/x",
                                    "extra_field": "keep me"}, origin=None)
        self.assertEqual(status, 200)
        lead = frappe.get_doc("Lead", self.logs()[0].lead)
        self.assertEqual((lead.lead_name, lead.utm_campaign, lead.utm_source, lead.landing_page),
                         ("Олена", "black", "tilda", "https://shop.example.com/x"))
        self.assertIn("Дзвінок після 18", lead.comment)
        self.assertIn("extra_field: keep me", lead.comment)
        phone = frappe.get_all("Contact Info", filters={"owner_type": "lead", "owner": lead.name, "type": "phone"}, pluck="phone_digits")
        self.assertEqual(phone, [self.digits])

    def test_nested_json_and_first_last_name_without_a_mapping(self):
        self.post({"token": self.form.token, "contact": {"first_name": "Петро", "last_name": "Сидоренко"},
                   "phone_number": self.new_phone()}, origin=None)
        self.assertEqual(frappe.db.get_value("Lead", self.logs()[0].lead, "lead_name"), "Петро Сидоренко")
        self.post({"token": self.form.token, "first_name": "Марко", "last_name": "Бондар", "phone": self.new_phone()}, origin=None)
        self.assertEqual(frappe.db.get_value("Lead", self.logs()[1].lead, "lead_name"), "Марко Бондар")

    def test_company_makes_a_company_lead(self):
        self.post({"token": self.form.token, "company": "ТОВ Ромашка", "name": "Анна", "email": "a@romashka.ua"}, origin=None)
        lead = frappe.get_doc("Lead", self.logs()[0].lead)
        self.assertEqual((lead.lead_name, lead.is_company, lead.contact_name), ("ТОВ Ромашка", 1, "Анна"))

    def test_duplicate_mapping_is_refused(self):
        with self.assertRaises(frappe.ValidationError):
            self.make_form(field_map=[{"incoming": "a", "target": "name"}, {"incoming": "A", "target": "phone"}])


class TestMeta(Capture):
    """AC4: Lead Ads — the verification of the webhook, the signature, a lead through the emulator and a fake Graph API."""

    def setUp(self):
        super().setUp()
        self.connection = frappe.get_doc({
            "doctype": "Meta Lead Ads Settings", "title": "FB", "source": self.source.name, "responsible": self.employee,
            "mode": "emulator", "verify_token": "verify-me", "app_secret": "s3cret", "task_hours": 1,
            "field_map": [{"incoming": "question", "target": "comment"}]}).insert(ignore_permissions=True)

    def get_request(self, **form):
        frappe.set_user("Guest")
        frappe.local.form_dict = frappe._dict(form)
        frappe.local.request = SimpleNamespace(headers={}, remote_addr=self.ip, method="GET")
        frappe.local.request_ip = self.ip
        frappe.local.response = frappe._dict()
        try:
            return meta.webhook()
        finally:
            frappe.set_user("Administrator")

    def post_request(self, body, signature):
        frappe.set_user("Guest")
        frappe.local.form_dict = frappe._dict()
        frappe.local.request = SimpleNamespace(headers={meta.SIGNATURE_HEADER: signature}, remote_addr=self.ip, method="POST",
                                               get_data=lambda: body)
        frappe.local.request_ip = self.ip
        frappe.local.response = frappe._dict()
        try:
            answer = meta.webhook()
        finally:
            frappe.set_user("Administrator")
        return answer, frappe.local.response.get("http_status_code", 200)

    def test_verification_returns_the_challenge_for_the_right_token_only(self):
        self.assertIsNone(self.get_request(**{"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "1158201444"}))
        self.assertEqual(frappe.local.response["filecontent"], "1158201444")
        self.assertEqual(frappe.local.response["content_type"], "text/plain")
        answer = self.get_request(**{"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "1"})
        self.assertEqual((answer["ok"], frappe.local.response["http_status_code"]), (False, 403))
        self.get_request(**{"hub.mode": "unsubscribe", "hub.verify_token": "verify-me", "hub.challenge": "1"})
        self.assertEqual(frappe.local.response["http_status_code"], 403)

    def test_signature_check(self):
        self.assertTrue(meta.signature_valid("k", b"{}", meta.sign("k", b"{}")))
        self.assertFalse(meta.signature_valid("k", b"{}", meta.sign("other", b"{}")))
        self.assertFalse(meta.signature_valid("k", b"{}", ""))
        self.assertFalse(meta.signature_valid("", b"{}", meta.sign("", b"{}")))

    def test_bad_signature_is_refused_and_logged_and_takes_no_lead(self):
        leadgen = meta.emulator_register()
        body = meta.delivery_body(leadgen)
        for header in ("", "sha256=deadbeef", meta.sign("other", body)):
            answer, status = self.post_request(body, header)
            self.assertEqual((answer["ok"], status), (False, 403))
        self.assertEqual(frappe.db.count("Lead", {"source": self.source.name}), 0)
        self.assertEqual(self.logs(channel="meta")[0].reason, "Невірний підпис вебхука")

    def test_emulator_makes_a_lead_with_the_fields_of_the_meta_form(self):
        leadgen = meta.emulator_register({"full_name": "Оксана Мельник", "phone_number": self.new_phone(),
                                          "email": "oksana@example.com", "question": "Скільки коштує?"}, platform="ig")
        body = meta.delivery_body(leadgen)
        answer, status = self.post_request(body, meta.sign("s3cret", body))
        self.assertEqual((answer["ok"], status), (True, 200))
        self.assertEqual(answer["results"][0]["result"], "created")
        lead = frappe.get_doc("Lead", answer["results"][0]["lead"])
        self.assertEqual((lead.lead_name, lead.source, lead.responsible, lead.capture_channel),
                         ("Оксана Мельник", self.source.name, self.employee, "meta"))
        self.assertEqual((lead.utm_source, lead.utm_medium, lead.utm_campaign), ("instagram", "lead_ads", "Emulator campaign"))
        self.assertIn("Скільки коштує?", lead.comment)
        log = self.logs(channel="meta")[0]
        self.assertEqual((log.result, log.lead), ("created", lead.name))
        self.assertEqual(frappe.db.get_value(capture.LOG, log.name, "external_id"), leadgen)
        self.assertEqual(frappe.db.count("Task Entry", {"lead": lead.name}), 1)

    def test_redelivery_of_the_same_lead_is_not_taken_twice(self):
        leadgen = meta.emulator_register()
        body = meta.delivery_body(leadgen)
        signature = meta.sign("s3cret", body)
        self.post_request(body, signature)
        answer, _status = self.post_request(body, signature)
        self.assertEqual(answer["results"][0]["result"], "duplicate_delivery")
        self.assertEqual(len(self.logs(channel="meta")), 1)

    def test_meta_lead_with_a_known_phone_joins_the_open_lead(self):
        lead = make_lead(main_phone="+" + self.digits, main_email="").name
        leadgen = meta.emulator_register({"full_name": "X", "phone_number": "0" + self.digits[3:]})
        body = meta.delivery_body(leadgen)
        answer, _status = self.post_request(body, meta.sign("s3cret", body))
        self.assertEqual((answer["results"][0]["result"], answer["results"][0]["lead"]), ("appended", lead))

    def test_send_test_lead_command(self):
        from beeone_app.crm.doctype.meta_lead_ads_settings.meta_lead_ads_settings import send_test_lead

        answer = send_test_lead(self.connection.name)
        self.assertEqual(answer["results"][0]["result"], "created")

    def test_emulator_gets_its_own_secrets_and_live_requires_them(self):
        connection = frappe.get_doc({"doctype": "Meta Lead Ads Settings", "title": "E", "source": self.source.name,
                                     "responsible": self.employee, "mode": "emulator"}).insert(ignore_permissions=True)
        self.assertTrue(connection.get_password("app_secret"))
        with self.assertRaises(frappe.ValidationError):
            frappe.get_doc({"doctype": "Meta Lead Ads Settings", "title": "L", "source": self.source.name,
                            "responsible": self.employee, "mode": "live"}).insert(ignore_permissions=True)

    def test_secrets_are_passwords(self):
        fields = {f.fieldname: f.fieldtype for f in frappe.get_meta("Meta Lead Ads Settings").fields}
        self.assertEqual([fields[n] for n in ("app_secret", "verify_token", "page_access_token")], ["Password"] * 3)
        self.assertNotEqual(frappe.db.get_value("Meta Lead Ads Settings", self.connection.name, "app_secret"), "s3cret")

    def test_live_mode_fetches_the_lead_from_the_graph_api(self):
        frappe.get_doc({
            "doctype": "Meta Lead Ads Settings", "title": "Live", "source": self.source.name, "responsible": self.employee,
            "mode": "live", "page_id": "777", "app_secret": "live-secret", "verify_token": "v", "page_access_token": "PAT",
            "task_hours": 1}).insert(ignore_permissions=True)
        graph = {"id": "555", "platform": "fb", "campaign_name": "Camp", "field_data": [
            {"name": "full_name", "values": ["Іра Жук"]}, {"name": "phone_number", "values": [self.new_phone()]}]}
        body = json.dumps({"object": "page", "entry": [{"id": "777", "changes": [{"field": "leadgen", "value": {
            "leadgen_id": "555", "page_id": "777"}}]}]}).encode()
        with mock.patch.object(meta, "graph_get", return_value=graph) as get:
            answer, status = self.post_request(body, meta.sign("live-secret", body))
        self.assertEqual(status, 200)
        url, params = get.call_args.args
        self.assertEqual(url, "https://graph.facebook.com/v21.0/555")
        self.assertEqual(params["access_token"], "PAT")
        self.assertIn("appsecret_proof", params)
        lead = frappe.get_doc("Lead", answer["results"][0]["lead"])
        self.assertEqual((lead.lead_name, lead.utm_campaign), ("Іра Жук", "Camp"))
        # a page of another connection is not taken
        other = json.dumps({"object": "page", "entry": [{"id": "999", "changes": [{"field": "leadgen", "value": {"leadgen_id": "556"}}]}]}).encode()
        with mock.patch.object(meta, "graph_get", return_value=graph):
            answer, _status = self.post_request(other, meta.sign("live-secret", other))
        self.assertEqual(answer["results"][0]["result"], "rejected")
        self.assertEqual(self.logs(channel="meta")[-1].reason, "Сторінку не підключено")

    def test_graph_failure_is_logged_and_asks_meta_to_retry(self):
        frappe.get_doc({
            "doctype": "Meta Lead Ads Settings", "title": "Live", "source": self.source.name, "responsible": self.employee,
            "mode": "live", "app_secret": "live-secret", "verify_token": "v", "page_access_token": "PAT",
            "task_hours": 1}).insert(ignore_permissions=True)
        body = json.dumps({"object": "page", "entry": [{"id": "1", "changes": [{"field": "leadgen", "value": {"leadgen_id": "9"}}]}]}).encode()
        with mock.patch.object(meta, "graph_get", side_effect=meta.MetaError("Invalid OAuth access token")):
            answer, status = self.post_request(body, meta.sign("live-secret", body))
        self.assertEqual((answer["ok"], status), (False, 502))
        log = self.logs(channel="meta")[0]
        self.assertEqual(log.result, "rejected")
        self.assertIn("Invalid OAuth access token", log.reason)


class TestSchema(Capture):
    """The migration of the new fields on a populated site: the existing leads keep their data, a repeat changes nothing."""

    def test_reload_of_lead_keeps_data_and_is_repeatable(self):
        lead = make_lead(main_phone="+" + self.digits, comment="before").name
        before = frappe.db.get_value("Lead", lead, ["lead_name", "comment", "source", "status", "creation"], as_dict=True)
        for _i in range(2):
            frappe.reload_doctype("Lead", force=True)
        self.assertEqual(frappe.db.get_value("Lead", lead, ["lead_name", "comment", "source", "status", "creation"], as_dict=True), before)
        row = frappe.db.get_value("Lead", lead, ["existing_client", "utm_source", "capture_channel"], as_dict=True)
        self.assertEqual((row.existing_client, row.utm_source, row.capture_channel or None), (0, None, None))
        phones = frappe.get_all("Contact Info", filters={"owner_type": "lead", "owner": lead, "type": "phone"}, pluck="phone_digits")
        self.assertEqual(phones, [self.digits])

    def test_new_names_are_translated(self):
        path = Path(capture.__file__).resolve().parent / "translations" / "uk.csv"
        with path.open(encoding="utf-8") as stream:
            translated = {row[0] for row in csv.reader(stream) if len(row) >= 2 and row[1]}
        names = ["Lead Capture Form", "Lead Capture Log", "Meta Lead Ads Settings", "Lead Capture Assignee", "Lead Capture Field Map"]
        for doctype in names:
            meta_ = frappe.get_meta(doctype)
            labels = {f.label for f in meta_.fields if f.label}
            self.assertEqual([x for x in [doctype, *sorted(labels)] if x not in translated], [], doctype)
        lead_labels = {f.label for f in frappe.get_meta("Lead").fields if f.fieldname in (
            "origin_section", "capture_channel", "capture_form", "existing_client", "utm_source", "utm_medium", "utm_campaign",
            "utm_term", "utm_content", "landing_page", "referrer")}
        self.assertEqual([x for x in sorted(lead_labels) if x not in translated], [])
