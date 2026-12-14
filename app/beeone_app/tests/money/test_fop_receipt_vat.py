"""T-2893: the VAT rate and the income in the book of a Bank Receipt of a sole proprietor who is not a VAT payer.

The rate of the contract / order stays first; then «Без ПДВ» for a non-payer (policy on the date of the document); else
the constant. The income of a non-payer is all the money received (ПКУ п. 292.1); a payer's income is net of VAT.
T-2895: the Cash Receipt writes the book like the Bank Receipt (docs/звітність/регістр-книга-обліку.md).
"""
from unittest.mock import patch

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.money.bank_exchange import create_documents, recognize
from beeone_app.money.doctype.cash_payment.cash_payment_form import default_vat_rate
from beeone_app.money.doctype.cash_receipt import cash_receipt
from beeone_app.sales import fop_invoice
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_bank_account, make_cash_box, make_organization
from beeone_app.tests.factories.money import make_bank_statement_line, make_cash_receipt
from beeone_app.tests.reports.dataset import make_report_policy

CLIENT_CODE = "32855961"  # a valid ЄДРПОУ


class TestFopReceiptVat(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(clear_settings_cache)
        self.addCleanup(frappe.set_user, "Administrator")

    def site(self, vat_payer):
        self.org = make_organization(legal_entity_kind="individual_entrepreneur").name
        frappe.db.set_value("Organization", self.org, "vat_number", "123456789012")
        make_report_policy(organization=self.org, tax_system="simplified_3", vat_payer=vat_payer, ssc_self_payer=1,
                           single_tax_rate=5, ssc_base_kind="minimum", vat_return_periodicity="month" if vat_payer else None)
        self.account = make_bank_account(owner=self.org).name
        frappe.db.set_single_value("BeeOne Settings", "default_organization", self.org)
        frappe.db.set_single_value("BeeOne Settings", "default_vat_rate", "vat_20")
        clear_settings_cache()

    def paid_receipt(self, no_vat):
        invoice = frappe.get_doc("Sales Invoice for Payment", fop_invoice.create_invoice({
            "new_counterparty": {"name": "ТОВ Замовник", "code": CLIENT_CODE, "email": "t2893@example.com"},
            "rows": [{"service": "Консультація", "qty": 3, "price": 5000}],
            "currency": frappe.db.get_value("Bank Account", self.account, "currency"),
            "no_vat": no_vat,
        })["name"])
        line = make_bank_statement_line(
            bank_account=self.account, amount=15000, operation_date=frappe.utils.nowdate(),
            counterparty=invoice.counterparty, payment_purpose=f"Оплата за рахунок № {invoice.name} за послуги")
        self.assertEqual(recognize.recognize_line(line.name), "matched")
        result = create_documents.create_documents([line.name], auto_post=True)
        self.assertEqual(result["errors"], 0, result["error_rows"])
        return frappe.get_doc("Bank Receipt", result["documents"][0])

    def income(self, receipt):
        return frappe.get_all("Tax Book Entry", filters={"source_document": receipt.name},
                              fields=["entry_kind", "amount", "organization"])

    def test_non_payer_receipt_has_no_vat_and_the_whole_amount_is_income(self):
        self.site(vat_payer=0)
        receipt = self.paid_receipt(no_vat=1)
        row = receipt.payment_details[0]
        self.assertEqual((receipt.docstatus, row.vat_rate, row.vat_amount), (1, "vat_exempt", 0))
        self.assertEqual([(e.entry_kind, e.amount, e.organization) for e in self.income(receipt)],
                         [("income", 15000, self.org)])

    def test_non_payer_income_is_not_reduced_even_by_a_vat_amount_on_the_row(self):
        self.site(vat_payer=0)
        receipt = self.paid_receipt(no_vat=1)
        receipt.payment_details[0].vat_amount = 2500
        self.assertEqual(receipt.tax_book_movements()[0]["amount"], 15000)

    def test_payer_keeps_the_constant_rate_and_the_income_net_of_vat(self):
        self.site(vat_payer=1)
        receipt = self.paid_receipt(no_vat=0)
        row = receipt.payment_details[0]
        self.assertEqual((row.vat_rate, row.vat_amount), ("vat_20", 2500))
        self.assertEqual([e.amount for e in self.income(receipt)], [12500])

    def test_default_rate_by_the_policy_and_the_contract_rate_first(self):
        self.site(vat_payer=0)
        doc = frappe._dict(organization=self.org, posting_date=frappe.utils.nowdate())
        row = frappe._dict(contract=None)
        self.assertEqual(default_vat_rate(row, doc), "vat_exempt")
        real = frappe.db.get_value

        def contract_rate(doctype, *args, **kwargs):
            if doctype == "Counterparty Contract" and "vat_rate" in args:
                return "vat_7"
            return real(doctype, *args, **kwargs)

        with patch("frappe.get_meta") as meta, patch.object(frappe.db, "get_value", side_effect=contract_rate):
            meta.return_value.has_field.return_value = True
            self.assertEqual(default_vat_rate(frappe._dict(contract="X"), doc), "vat_7")
        self.site(vat_payer=1)
        doc = frappe._dict(organization=self.org, posting_date=frappe.utils.nowdate())
        self.assertEqual(default_vat_rate(row, doc), "vat_20")

    def test_cash_receipt_writes_the_tax_book_like_the_bank_receipt(self):
        self.assertTrue(hasattr(cash_receipt.CashReceipt, "tax_book_movements"))
        self.site(vat_payer=0)
        box = make_cash_box(organization=self.org).name
        receipt = make_cash_receipt(organization=self.org, cash_box=box, posting_date=frappe.utils.nowdate(), document_amount=100)
        self.assertEqual([(r["entry_kind"], r["amount"]) for r in receipt.tax_book_movements()], [("income", 100)])
        other = make_cash_receipt(organization=self.org, cash_box=box, posting_date=frappe.utils.nowdate(), kind="other")
        self.assertEqual(other.tax_book_movements(), [])  # «other» without the item owner_contribution is not in the book
