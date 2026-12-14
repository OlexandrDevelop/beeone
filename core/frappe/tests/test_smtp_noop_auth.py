# License: MIT. See LICENSE
import smtplib
import textwrap
from unittest.mock import patch

import frappe
from frappe.email.smtp import SMTPServer
from frappe.tests import IntegrationTestCase


class FakeBrevoSMTP:
	"""SMTP server that drops the authentication on EHLO after login (like Brevo); NOOP keeps it."""

	instances: list = []
	drop_auth_on_mail = 0  # make the next N MAIL commands fail with 502 regardless of NOOP

	def __init__(self, host, port, timeout=None):
		self.authed = False
		self.noops = 0
		self.sent = []
		self.esmtp_features = {}
		self.ehlos = 0
		self.ehlos_after_login = 0
		FakeBrevoSMTP.instances.append(self)

	def ehlo(self):
		self.ehlos += 1
		if self.authed:
			self.ehlos_after_login += 1
		self.authed = False
		return (250, b"ok")

	def starttls(self):
		return (220, b"ok")

	def has_extn(self, name):
		return False

	def login(self, user, password):
		self.authed = True
		return (235, b"Authentication succeeded")

	def noop(self):
		self.noops += 1
		return (250, b"OK")

	def close(self):
		pass

	def quit(self):
		pass

	def sendmail(self, from_addr, to_addrs, msg, mail_options=(), rcpt_options=()):
		if FakeBrevoSMTP.drop_auth_on_mail:
			FakeBrevoSMTP.drop_auth_on_mail -= 1
			self.authed = False
		if not self.authed:
			raise smtplib.SMTPSenderRefused(502, b"5.7.0 Please authenticate first", from_addr)
		self.sent.append(to_addrs)
		return {}


ACCOUNT = "_T2854 Brevo Account"


def make_account():
	if frappe.db.exists("Email Account", ACCOUNT):
		return
	frappe.get_doc(
		doctype="Email Account",
		email_account_name=ACCOUNT,
		email_id="t2854@example.com",
		password="pwd",
		enable_outgoing=1,
		smtp_server="smtp.example.com",
		smtp_port=587,
		use_tls=1,
		login_id="u",
		always_use_account_email_id_as_sender=0,
	).insert(ignore_permissions=True)


def make_queue(n):
	doc = frappe.new_doc(
		"Email Queue",
		sender="Test <test@example.com>",
		show_as_cc="",
		email_account=ACCOUNT,
		message=textwrap.dedent(
			f"""\
		MIME-Version: 1.0
		Content-Type: text/plain; charset="utf-8"
		Message-Id: {frappe.generate_hash()}
		Subject: Hi {n}
		From: Test <test@example.com>
		To: <!--recipient-->

		Hello
		"""
		),
		status="Not Sent",
		priority=1,
		recipients=[{"recipient": f"r{n}@example.com"}],
	)
	return doc.insert()


class TestSMTPNoopAuth(IntegrationTestCase):
	def setUp(self):
		make_account()
		FakeBrevoSMTP.instances = []
		FakeBrevoSMTP.drop_auth_on_mail = 0
		frappe.flags.testing_email = True
		self.addCleanup(setattr, frappe.flags, "testing_email", False)
		p = patch("frappe.email.smtp.smtplib.SMTP", FakeBrevoSMTP)
		p.start()
		self.addCleanup(p.stop)
		self.server = SMTPServer("smtp.example.com", login="u", password="p", port=587, use_tls=1)

	def test_no_ehlo_after_login_by_default_and_mail_sent(self):
		s1 = self.server.session
		self.assertEqual(s1.ehlos_after_login, 0)
		self.assertTrue(s1.authed)
		doc = make_queue(7)
		doc.send(smtp_server_instance=self.server, force_send=True)
		self.assertEqual(frappe.db.get_value("Email Queue", doc.name, "status"), "Sent")
		self.assertEqual(len(FakeBrevoSMTP.instances), 1)

	def test_ehlo_after_auth_opt_in(self):
		with patch.object(frappe.local, "conf", frappe._dict(frappe.conf, smtp_ehlo_after_auth=1)):
			s1 = SMTPServer("smtp.example.com", login="u", password="p", port=587, use_tls=1).session
		self.assertEqual(s1.ehlos_after_login, 1)

	def test_legacy_no_ehlo_key_wins(self):
		conf = frappe._dict(frappe.conf, smtp_ehlo_after_auth=1, smtp_no_ehlo_after_auth=1)
		with patch.object(frappe.local, "conf", conf):
			s1 = SMTPServer("smtp.example.com", login="u", password="p", port=587, use_tls=1).session
		self.assertEqual(s1.ehlos_after_login, 0)

	def test_session_not_probed_right_after_login(self):
		s1 = self.server.session
		self.assertIs(self.server.session, s1)
		self.assertEqual(s1.noops, 0)
		self.assertEqual(len(FakeBrevoSMTP.instances), 1)

	def test_noop_after_idle(self):
		s1 = self.server.session
		self.server._last_activity -= 120
		self.assertIs(self.server.session, s1)
		self.assertEqual(s1.noops, 1)

	def test_queue_sends_several_mails_in_one_session(self):
		for n in range(3):
			doc = make_queue(n)
			doc.send(smtp_server_instance=self.server, force_send=True)
			self.assertEqual(frappe.db.get_value("Email Queue", doc.name, "status"), "Sent")
		self.assertEqual(len(FakeBrevoSMTP.instances), 1)
		self.assertEqual(len(FakeBrevoSMTP.instances[0].sent), 3)

	def test_reconnect_once_on_authenticate_error(self):
		doc = make_queue(1)
		self.server.session  # connect
		FakeBrevoSMTP.drop_auth_on_mail = 1
		doc.send(smtp_server_instance=self.server, force_send=True)
		self.assertEqual(frappe.db.get_value("Email Queue", doc.name, "status"), "Sent")
		self.assertEqual(len(FakeBrevoSMTP.instances), 2)
		self.assertEqual(FakeBrevoSMTP.instances[1].sent, ["r1@example.com"])

	def test_reconnect_only_once(self):
		doc = make_queue(2)
		FakeBrevoSMTP.drop_auth_on_mail = 5
		with self.assertRaises(smtplib.SMTPSenderRefused):
			doc.send(smtp_server_instance=self.server, force_send=True)
		self.assertEqual(len(FakeBrevoSMTP.instances), 2)
