# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2890: mode «ФОП» — an invoice and an act for a client from one screen (docs/фоп/режим-фоп.md §6.5).

`beeone_app.sales.fop_invoice`: the invoice is posted from the data of the screen, its print form carries the QR of the
NBU with the whole amount, the link opens for a guest only with the key of this invoice, the act repeats the client and
the rows, a Bank Receipt with the number of the invoice in its purpose makes it «Оплачений» and puts the income in the
book, the email with the PDF goes to the queue.
"""

from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.money.bank_exchange import create_documents, recognize
from beeone_app.sales import fop_act, fop_invoice
from beeone_app.sales.doctype.sales_invoice_for_payment import sales_invoice_for_payment_status as status
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_bank_account, make_organization
from beeone_app.tests.factories.money import make_bank_statement_line
from beeone_app.tests.reports.dataset import make_report_policy

INVOICE = "Sales Invoice for Payment"
EMAIL = "client-t2890@example.com"
CLIENT_CODE = "32855961"  # a valid ЄДРПОУ


class TestFopInvoice(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(clear_settings_cache)
        self.addCleanup(frappe.set_user, "Administrator")
        self.org = make_organization(legal_entity_kind="individual_entrepreneur").name
        make_report_policy(organization=self.org, tax_system="simplified_3", vat_payer=0, ssc_self_payer=1,
                           single_tax_rate=5, ssc_base_kind="minimum")
        self.account = make_bank_account(owner=self.org).name
        frappe.db.set_single_value("BeeOne Settings", "default_organization", self.org)
        # a site of a sole proprietor without VAT: the money documents take «Без ПДВ» by default (see the handoff of T-2890)
        frappe.db.set_single_value("BeeOne Settings", "default_vat_rate", fop_invoice._no_vat_rate())
        clear_settings_cache()

    def data(self, **values):
        data = {
            "new_counterparty": {"name": "ТОВ Замовник", "code": CLIENT_CODE, "email": EMAIL},
            "rows": [{"service": "Консультація", "qty": 3, "price": 5000}],
            "currency": frappe.db.get_value("Bank Account", self.account, "currency"),
            "no_vat": 1,
        }
        data.update(values)
        return data

    def invoice(self, **values):
        return frappe.get_doc(INVOICE, fop_invoice.create_invoice(self.data(**values))["name"])

    # ------------------------------------------------------------------ the invoice and its QR

    def test_invoice_is_posted_and_its_qr_has_the_whole_amount(self):
        invoice = self.invoice()
        self.assertEqual((invoice.docstatus, invoice.document_amount, invoice.vat_amount, invoice.bank_account),
                         (1, 15000, 0, self.account))
        self.assertEqual([(r.qty, r.price, r.amount) for r in invoice.services], [(3, 5000, 15000)])
        self.assertEqual(frappe.db.get_value("Counterparty", invoice.counterparty, ["edrpou", "main_email", "is_customer"]),
                         (CLIENT_CODE, EMAIL, 1))
        import pyqrcode

        payloads = []
        real = pyqrcode.create

        def spy(data, *args, **kwargs):
            payloads.append(data)
            return real(data, *args, **kwargs)

        with patch("pyqrcode.create", side_effect=spy):
            html = frappe.get_print(INVOICE, invoice.name, print_format=fop_invoice.PRINT_FORMAT, doc=invoice)
        self.assertIn("<img", html)
        self.assertEqual(len(payloads), 1)
        self.assertIn("UAH15000.00", payloads[0].split("\n"))

    def test_the_client_is_found_by_the_code_and_reused(self):
        first = self.invoice()
        found = fop_invoice.find_counterparties(CLIENT_CODE)
        self.assertEqual([c.name for c in found], [first.counterparty])
        second = self.invoice(new_counterparty=None, counterparty=first.counterparty)
        self.assertEqual((second.counterparty, second.contract), (first.counterparty, first.contract))
        self.assertEqual(fop_invoice.find_counterparties("0000000"), [])

    def test_a_row_without_quantity_or_a_missing_account_is_refused(self):
        with self.assertRaises(frappe.ValidationError):
            fop_invoice.create_invoice(self.data(rows=[{"service": "Х", "qty": 0, "price": 10}]))
        frappe.db.set_value("Bank Account", self.account, "is_closed", 1)
        with self.assertRaises(frappe.ValidationError):
            fop_invoice.create_invoice(self.data())

    # ------------------------------------------------------------------ the link

    def request(self, url):
        from frappe.website.serve import get_response_without_exception_handling as get_response

        query = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        frappe.set_user("Guest")
        frappe.local.form_dict = frappe._dict(query)
        try:
            return get_response("printview").status_code
        except frappe.PermissionError:
            return 403
        finally:
            frappe.set_user("Administrator")

    def test_link_opens_for_a_guest_only_with_the_key_of_this_invoice(self):
        invoice, other = self.invoice(), self.invoice()
        url = fop_invoice.share_link(invoice.name)
        self.assertIn("/printview?", url)
        self.assertEqual(200, self.request(url))
        key = parse_qs(urlparse(url).query)["key"][0]
        self.assertNotEqual(200, self.request(url.replace(f"key={key}", "key=")))
        self.assertNotEqual(200, self.request(url.replace(f"name={invoice.name}", f"name={other.name}")))
        expires = frappe.db.get_value("Document Share Key", {"key": key}, "expires_on")
        self.assertEqual(str(expires), str(frappe.utils.add_days(frappe.utils.nowdate(), fop_invoice.LINK_DAYS)))

    # ------------------------------------------------------------------ the act

    def test_act_repeats_the_client_and_the_rows(self):
        invoice = self.invoice(rows=[{"service": "Консультація", "qty": 3, "price": 5000},
                                     {"service": "Аудит", "qty": 1, "price": 700}])
        act = frappe.get_doc("Service Act", fop_invoice.create_act(invoice.name)["name"])
        self.assertEqual((act.docstatus, act.counterparty, act.contract, act.organization, act.currency),
                         (1, invoice.counterparty, invoice.contract, invoice.organization, invoice.currency))
        self.assertEqual([(r.item, r.qty, r.price, r.amount) for r in act.services],
                         [(r.item, r.qty, r.price, r.amount) for r in invoice.services])
        self.assertEqual(act.document_amount, invoice.document_amount)

    def test_the_act_button_returns_the_posted_act_to_show_and_to_find_in_my_acts(self):
        """T-3100: «Акт» on an invoice of 3 × 5 000 + 700 = 15 700 ₴: the act is posted, shown with the number and the sum,
        is in «Мої акти», and its movements are the debt of the client and the revenue of 15 700."""
        invoice = self.invoice(rows=[{"service": "Консультація", "qty": 3, "price": 5000}, {"service": "Аудит", "qty": 1, "price": 700}])
        state = fop_act.from_invoice(invoice.name)
        self.assertEqual((state["kind"], state["status"], state["docstatus"], state["amount"], state["currency"]),
                         ("act", "Складено", 1, 15700.0, invoice.currency))
        self.assertEqual([(r["qty"], r["price"]) for r in state["rows"]], [(3.0, 5000.0), (1.0, 700.0)])
        self.assertTrue(state["number"])
        mine = {r["name"]: r for r in fop_act.get_acts()}
        self.assertEqual((mine[state["name"]]["amount"], mine[state["name"]]["status"]), (15700.0, "Складено"))
        # a sole proprietor on the single tax keeps no double-entry ledger (the income is taxed on receipt, п. 292.1 ПКУ):
        # the act moves the registers «Розрахунки з покупцями» (debt of the client +15 700) and «Доходи і витрати» (revenue 15 700)
        debt = frappe.get_all("Customer Settlements", filters={"registrar": state["name"]}, fields=["amount"])
        self.assertEqual(sum(row.amount for row in debt), 15700.0)
        revenue = frappe.get_all("Income Expense", filters={"registrar": state["name"]}, fields=["income"])
        self.assertEqual(sum(row.income for row in revenue), 15700.0)
        # the act is not an income of the tax book: it appears there only with the money received
        self.assertFalse(frappe.db.exists("Tax Book Entry", {"organization": invoice.organization, "source_document": state["name"]}))

    # ------------------------------------------------------------------ the payment

    def test_bank_receipt_with_the_number_pays_the_invoice_and_puts_the_income_in_the_book(self):
        invoice = self.invoice()
        self.assertEqual(status.list_statuses([invoice.name])[invoice.name]["status"], status.NOT_PAID)
        line = make_bank_statement_line(
            bank_account=self.account, amount=15000, operation_date=frappe.utils.nowdate(),
            counterparty=invoice.counterparty, payment_purpose=f"Оплата за рахунок № {invoice.name} за послуги")
        self.assertEqual(recognize.recognize_line(line.name), "matched")
        result = create_documents.create_documents([line.name], auto_post=True)
        self.assertEqual(result["errors"], 0, result["error_rows"])
        receipt = frappe.get_doc("Bank Receipt", result["documents"][0])
        self.assertEqual((receipt.docstatus, receipt.payment_details[0].invoice), (1, invoice.name))
        self.assertEqual(status.list_statuses([invoice.name])[invoice.name]["status"], status.PAID)
        entries = frappe.get_all("Tax Book Entry", filters={"source_document": receipt.name},
                                 fields=["entry_kind", "amount", "organization"])
        self.assertEqual([(e.entry_kind, e.amount, e.organization) for e in entries], [("income", 15000, self.org)])

    # ------------------------------------------------------------------ the email

    def test_email_with_the_pdf_goes_to_the_queue_of_the_client(self):
        invoice = self.invoice()
        with patch("frappe.utils.pdf.get_pdf", return_value=b"%PDF-1.4 test"):
            self.assertEqual(fop_invoice.send_invoice(invoice.name), {"recipient": EMAIL})
        queue = frappe.get_all("Email Queue", filters={"reference_doctype": INVOICE, "reference_name": invoice.name},
                               fields=["name", "status"])
        self.assertEqual(len(queue), 1)
        self.assertEqual(queue[0].status, "Not Sent")
        self.assertEqual(frappe.get_all("Email Queue Recipient", filters={"parent": queue[0].name}, pluck="recipient"), [EMAIL])
        message = frappe.db.get_value("Email Queue", queue[0].name, "message")
        self.assertIn(".pdf", message)

    def test_email_without_an_address_is_refused(self):
        invoice = self.invoice(new_counterparty={"name": "Без пошти", "code": "", "email": ""})
        with self.assertRaises(frappe.ValidationError):
            fop_invoice.send_invoice(invoice.name)
