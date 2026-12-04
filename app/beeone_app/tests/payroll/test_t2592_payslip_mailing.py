"""T-2592 source contract: docs/зарплата/звіт-розрахунковий-листок.md, «Надсилання працівникам поштою».

The letters go into the real mail queue of the site (Email Queue) and are read back from it; the PDF is the real one.
"""

import email
from unittest.mock import patch

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.counterparties.contact_info import set_contact_info
from beeone_app.payroll import payslip_mailing as m
from beeone_app.payroll.report.payslip import payslip_print
from beeone_app.tests.base import HiveFirmTestCase

PERIOD = "2026-03-01"


def _worker(organization, last_name, email_address=None):
    import random

    from beeone_app.tests.factories.payroll import make_employee, make_individual, make_individual_document

    person = make_individual(last_name=last_name,
                             documents=[make_individual_document(number=str(random.randint(100000, 999999)))]).name
    return make_employee(organization=organization, individual=person, email=email_address).name


def _letters(log_names):
    """{reference_name: (recipients, message)} of the mail queue for the journal rows."""
    out = {}
    for q in frappe.get_all("Email Queue", filters={"reference_doctype": m.MAILING, "reference_name": ["in", log_names]},
                            fields=["name", "reference_name", "message"]):
        recipients = frappe.get_all("Email Queue Recipient", filters={"parent": q.name}, pluck="recipient")
        out[q.reference_name] = (recipients, email.message_from_string(q.message))
    return out


def _pdfs(message):
    return [(part.get_filename(), part.get_payload(decode=True)) for part in message.walk()
            if part.get_content_type() == "application/pdf"]


def _body(message):
    return "".join(part.get_payload(decode=True).decode() for part in message.walk() if part.get_content_type() == "text/html")


class TestPayslipMailing(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(clear_settings_cache)
        # the site has no outgoing mailbox here: muted mail gives the dummy account, the letters still go to the queue
        muted = frappe.flags.mute_emails
        frappe.flags.mute_emails = True
        self.addCleanup(setattr, frappe.flags, "mute_emails", muted)
        # the outgoing account is cached for the request
        frappe.local.outgoing_email_account = {}
        self.addCleanup(setattr, frappe.local, "outgoing_email_account", {})
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.payroll import make_earning_deduction_kind, make_payroll_register_row

        self.org = make_organization().name
        # card e-mail, the individual's contact-info e-mail, no e-mail
        self.a = _worker(self.org, "Абрамчук", "abramchuk.t2592@example.com")
        self.b = _worker(self.org, "Бондар")
        individual = frappe.db.get_value("Employee", self.b, "individual")
        set_contact_info("individual", individual, [{"kind": "email", "presentation": "bondar.t2592@example.com"}])
        self.c = _worker(self.org, "Вовк")
        self.kinds = {}
        for employee, amount in ((self.a, 11111.11), (self.b, 22222.22), (self.c, 33333.33)):
            kind = make_earning_deduction_kind(title=f"Оклад T2592 {amount:.0f}", calc_order=10).name
            self.kinds[employee] = kind
            make_payroll_register_row(organization=self.org, employee=employee, earning_kind=kind, amount=amount)

    def send(self, **kwargs):
        """send_payslips with the HTML of every PDF captured (the real PDF is still made)."""
        pages, real = [], payslip_print.to_pdf

        def spy(html, page_size=payslip_print.DEFAULT_PAGE_SIZE):
            pages.append(html)
            return real(html, page_size)

        with patch.object(payslip_print, "to_pdf", side_effect=spy):
            result = m.send_payslips(self.org, PERIOD, **kwargs)
        return result, pages

    def logs(self):
        return frappe.get_all(m.MAILING, filters={"organization": self.org}, fields=["*"], order_by="creation")

    def test_ac1_one_action_queues_every_employee_only_the_own_pdf(self):
        result, pages = self.send()
        self.assertEqual(result["sent"], 2)
        self.assertEqual(result["errors"], [])
        self.assertEqual([e["employee"] for e in result["without_email"]], [self.c])
        logs = self.logs()
        self.assertEqual({(r.employee, r.email, r.status) for r in logs}, {
            (self.a, "abramchuk.t2592@example.com", "queued"), (self.b, "bondar.t2592@example.com", "queued")})
        letters = _letters([r.name for r in logs])
        self.assertEqual(len(letters), 2)
        for log in logs:
            recipients, message = letters[log.name]
            # one recipient, no copies: the letter of one employee goes to that employee only
            self.assertEqual(recipients, [log.email])
            self.assertFalse(message.get("Cc"))
            number = frappe.db.get_value("Employee", log.employee, "employee_number")
            pdfs = _pdfs(message)
            self.assertEqual([name for name, _ in pdfs], [f"payslip_2026-03_{number}.pdf"])
            self.assertTrue(pdfs[0][1].startswith(b"%PDF"))
            self.assertIn("Розрахунковий листок за березень 2026", str(email.header.make_header(
                email.header.decode_header(message["Subject"]))))
            self.assertEqual(frappe.db.get_value("Email Queue", log.email_queue, "reference_name"), log.name)
        # each PDF holds the own sheet only: the own kind, never the kinds of the others
        self.assertEqual(len(pages), 2)
        titles = {e: frappe.db.get_value("Earning Deduction Kind", k, "title") for e, k in self.kinds.items()}
        own = {self.a: pages[0], self.b: pages[1]} if titles[self.a] in pages[0] else {self.a: pages[1], self.b: pages[0]}
        for employee, html in own.items():
            self.assertIn(titles[employee], html)
            self.assertIn(frappe.db.get_value("Employee", employee, "employee_number"), html)
            for other in {self.a, self.b, self.c} - {employee}:
                self.assertNotIn(titles[other], html)
                self.assertNotIn(frappe.db.get_value("Employee", other, "employee_number"), html)
        # nor the letter text
        body_a = _body(letters[next(r.name for r in logs if r.employee == self.a)][1])
        self.assertIn("Абрамчук", body_a)
        self.assertNotIn("Бондар", body_a)

    def test_ac1_resend_to_one_employee(self):
        self.send()
        result, pages = self.send(employees=[self.b])
        self.assertEqual((result["sent"], len(pages), result["without_email"]), (1, 1, []))
        logs = self.logs()
        self.assertEqual([r.employee for r in logs].count(self.b), 2)
        self.assertEqual([r.employee for r in logs].count(self.a), 1)
        last = logs[-1]
        recipients, _ = _letters([last.name])[last.name]
        self.assertEqual(recipients, ["bondar.t2592@example.com"])
        # a JSON list from the form is the same
        self.assertEqual(m.send_payslips(self.org, PERIOD, frappe.as_json([self.a]))["sent"], 1)

    def test_ac1_an_address_of_several_persons_is_not_used(self):
        frappe.db.set_value("Employee", self.c, "email", "ABRAMCHUK.t2592@example.com")
        result, pages = self.send()
        self.assertEqual(result["sent"], 1)
        self.assertEqual({e["employee"] for e in result["errors"]}, {self.a, self.c})
        self.assertEqual(len(pages), 1)
        errors = [r for r in self.logs() if r.status == "error"]
        self.assertEqual(len(errors), 2)
        self.assertTrue(all("кількох осіб" in r.error and not r.email_queue for r in errors))
        self.assertFalse(frappe.db.exists("Email Queue", {"reference_doctype": m.MAILING,
                                                          "reference_name": ["in", [r.name for r in errors]]}))

    def test_ac1_card_email_wins_over_the_individual(self):
        frappe.db.set_value("Employee", self.b, "email", "bondar.card.t2592@example.com")
        self.assertEqual(m.employee_email(self.b), "bondar.card.t2592@example.com")
        frappe.db.set_value("Employee", self.b, "email", None)
        self.assertEqual(m.employee_email(self.b), "bondar.t2592@example.com")
        self.assertEqual(m.employee_email(self.c), "")

    def test_ac1_posted_accrual_sends_its_employees(self):
        from beeone_app.tests.factories.payroll import add_accrual_row, make_payroll_accrual

        frappe.db.set_single_value("BeeOne Settings", "use_payroll", 1)
        clear_settings_cache()
        doc = make_payroll_accrual(organization=self.org, pay_period=PERIOD, posting_date="2026-03-31")
        add_accrual_row(doc, self.a, self.kinds[self.a], 11111.11)
        doc.flags.ignore_validate = True
        doc.save()
        self.assertFrappeError(lambda: m.send_for_accrual(doc.name), "після проведення")
        frappe.db.set_value("Payroll Accrual", doc.name, "docstatus", 1)
        result = m.send_for_accrual(doc.name)
        self.assertEqual((result["sent"], result["without_email"]), (1, []))
        self.assertEqual([r.employee for r in self.logs()], [self.a])

    def test_ac2_without_email_and_the_journal_for_the_accountant(self):
        self.send()
        logs = {r.employee: r for r in self.logs()}
        frappe.db.set_value("Email Queue", logs[self.a].email_queue, {"status": "Error", "error": "550 mailbox unavailable"})
        frappe.db.set_value("Email Queue", logs[self.b].email_queue, "status", "Sent")
        with self.as_user(["Бухгалтер"]):
            journal = m.journal(self.org, PERIOD)
            self.assertTrue(journal["can_send"])
        self.assertEqual([e["employee"] for e in journal["without_email"]], [self.c])
        rows = {r.employee: r for r in journal["rows"]}
        self.assertEqual((rows[self.a].status, rows[self.a].error, rows[self.a].email),
                         ("error", "550 mailbox unavailable", "abramchuk.t2592@example.com"))
        self.assertEqual(rows[self.b].status, "sent")
        self.assertTrue(rows[self.a].sent_on and rows[self.a].sent_by)
        self.assertIn("Абрамчук", rows[self.a].title)
        # the journal is written by the sending only
        with self.assertRaises(frappe.ValidationError):
            frappe.get_doc({"doctype": m.MAILING, "organization": self.org, "pay_period": PERIOD, "employee": self.a,
                            "sent_on": frappe.utils.now_datetime()}).insert(ignore_permissions=True)

    def test_ac2_rights(self):
        with self.as_user(["Співробітник"]):
            with self.assertRaises(frappe.PermissionError):
                m.journal(self.org, PERIOD)
            with self.assertRaises(frappe.PermissionError):
                m.send_payslips(self.org, PERIOD)
        with self.as_user(["Кадровик"]):
            self.assertFalse(m.journal(self.org, PERIOD)["can_send"])
            with self.assertRaises(frappe.PermissionError):
                m.send_payslips(self.org, PERIOD)

    def test_no_outgoing_mailbox_stops_the_action(self):
        frappe.flags.mute_emails = False
        frappe.local.outgoing_email_account = {}
        if m._outgoing_account():
            self.skipTest("the site has an outgoing mailbox")
        self.assertFrappeError(lambda: m.send_payslips(self.org, PERIOD), "вихідну поштову скриньку")
        self.assertEqual(self.logs(), [])
