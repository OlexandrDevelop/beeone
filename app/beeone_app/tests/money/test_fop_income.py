# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2895: the feed «Доходи» of mode «ФОП» (docs/фоп/режим-фоп.md §6.2): income / not income, «Це оплата від клієнта?»,
the manual income, the foreign currency at the rate of the day (ПКУ п. 292.15), the Cash Receipt in the tax book."""

import frappe
from frappe.utils import today

from beeone_app.company.settings import clear_settings_cache
from beeone_app.money import fop_income
from beeone_app.money.doctype.cash_receipt import cash_receipt
from beeone_app.sales import fop_invoice
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import enable_options, make_bank_account, make_cash_box, make_currency, make_currency_rate, make_organization
from beeone_app.tests.factories.money import make_bank_receipt, make_bank_statement_line
from beeone_app.tests.reports.dataset import make_report_policy

CODE = "32855961"  # a valid ЄДРПОУ
LINE = "Bank Statement Line"


class TestFopIncome(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(clear_settings_cache)
        self.addCleanup(frappe.set_user, "Administrator")
        self.org = make_organization(legal_entity_kind="individual_entrepreneur").name
        make_report_policy(organization=self.org, tax_system="simplified_3", vat_payer=0, ssc_self_payer=1,
                           single_tax_rate=5, ssc_base_kind="minimum")
        self.account = make_bank_account(owner=self.org).name
        frappe.db.set_value("Organization", self.org, "main_bank_account", self.account)
        frappe.db.set_single_value("BeeOne Settings", "default_organization", self.org)
        frappe.db.set_single_value("BeeOne Settings", "default_vat_rate", fop_invoice._no_vat_rate())
        clear_settings_cache()
        self.day = today()

    def line(self, amount=1000, account=None, **values):
        values.setdefault("counterparty_code", CODE)
        values.setdefault("counterparty_name", "ТОВ Замовник")
        return make_bank_statement_line(bank_account=account or self.account, amount=amount, operation_date=self.day, **values)

    def book(self, document, kinds=("income", "non_income"), doctype="Bank Receipt"):
        # the numbers of the receipts of the two doctypes can coincide: the registrar is the pair
        return frappe.get_all("Tax Book Entry", filters={"source_document_type": doctype, "source_document": document, "entry_kind": ["in", list(kinds)]},
                              fields=["entry_kind", "amount", "organization", "counterparty"])

    def income(self):
        return fop_income.income_total(self.org, self.day, self.day)

    def test_foreign_currency_income_is_in_hryvnia_at_the_rate_of_the_day(self):
        enable_options("use_multi_currency")
        usd = make_currency("USD").name
        make_currency_rate(currency=usd, rate=41.25, rate_date=self.day)
        account = make_bank_account(owner=self.org, currency=usd).name
        line = self.line(1000, account=account)
        result = fop_income.answer_line(line.name, "yes")
        receipt = frappe.get_doc("Bank Receipt", result["document"])
        self.assertEqual((receipt.docstatus, receipt.currency, receipt.document_amount), (1, usd, 1000))
        self.assertEqual([(e.entry_kind, e.amount) for e in self.book(receipt.name)], [("income", 41250.00)])
        row = next(r for r in fop_income.get_feed(self.org, self.day, self.day)["rows"] if r["document"] == receipt.name)
        self.assertEqual((row["amount"], row["amount_currency"], row["currency"]), (41250.00, 1000, usd))

    def test_loan_switch_reduces_the_income_and_the_switch_back_restores_it(self):
        receipt = frappe.get_doc("Bank Receipt", fop_income.answer_line(self.line(1000).name, "yes")["document"])
        self.assertEqual(self.income(), 1000)
        fop_income.switch("Bank Receipt", receipt.name, "non_income", fop_income.LOAN)
        receipt.reload()
        self.assertEqual((receipt.docstatus, receipt.operation_kind), (1, "loan_received"))
        self.assertTrue(receipt.loan)
        self.assertEqual([(e.entry_kind, e.amount) for e in self.book(receipt.name)], [("non_income", 1000)])
        self.assertEqual(self.income(), 0)
        fop_income.switch("Bank Receipt", receipt.name, "income")
        receipt.reload()
        self.assertEqual((receipt.docstatus, receipt.operation_kind, receipt.loan), (1, "customer_payment", None))
        self.assertEqual([(e.entry_kind, e.amount) for e in self.book(receipt.name)], [("income", 1000)])
        self.assertEqual(self.income(), 1000)

    def test_switch_without_posted_edit_cancels_and_copies(self):
        frappe.db.set_single_value("BeeOne Settings", "allow_posted_edit", 0)
        clear_settings_cache()
        line = self.line(700)
        old = fop_income.answer_line(line.name, "yes")["document"]
        new = fop_income.switch("Bank Receipt", old, "non_income", fop_income.OWNER)["document"]
        self.assertNotEqual(old, new)
        self.assertNotEqual(frappe.db.get_value("Bank Receipt", old, "docstatus"), 1)  # the platform unposts a cancelled receipt
        self.assertEqual(frappe.db.get_value("Bank Receipt", new, "docstatus"), 1)
        self.assertEqual(self.book(old), [])
        self.assertEqual([(e.entry_kind, e.amount) for e in self.book(new)], [("non_income", 700)])
        self.assertEqual(frappe.db.get_value(LINE, line.name, "document"), new)
        self.assertEqual(self.income(), 0)

    def test_unknown_payer_yes_creates_the_counterparty_once(self):
        first = fop_income.answer_line(self.line(500).name, "yes")
        second = fop_income.answer_line(self.line(300).name, "yes")
        receipts = [frappe.get_doc("Bank Receipt", r["document"]) for r in (first, second)]
        self.assertEqual(receipts[0].counterparty, receipts[1].counterparty)
        self.assertEqual(frappe.db.count("Counterparty", {"edrpou": CODE}), 1)
        contract = frappe.db.get_value("Counterparty Contract", receipts[0].payment_details[0].contract, ["contract_kind", "counterparty"], as_dict=True)
        self.assertEqual((contract.contract_kind, contract.counterparty), ("with_customer", receipts[0].counterparty))
        self.assertEqual([r.docstatus for r in receipts], [1, 1])
        self.assertEqual(self.income(), 800)

    def test_no_reasons(self):
        owner = fop_income.answer_line(self.line(100, counterparty_code=None, counterparty_name="Власник").name, "no", fop_income.OWNER)
        self.assertEqual([(e.entry_kind, e.amount) for e in self.book(owner["document"])], [("non_income", 100)])
        transfer = fop_income.answer_line(self.line(200, counterparty_code=None, counterparty_name="Мій рахунок").name, "no", fop_income.OWN_TRANSFER)
        self.assertEqual(self.book(transfer["document"], ("income", "non_income", "expense", "non_expense")), [])
        refund = fop_income.answer_line(self.line(300, counterparty_code="14360570", counterparty_name="ТОВ Постачальник").name, "no", fop_income.SUPPLIER_REFUND)
        self.assertEqual([(e.entry_kind, e.amount) for e in self.book(refund["document"])], [("non_income", 300)])
        loan = fop_income.answer_line(self.line(400, counterparty_code="00131305", counterparty_name="Банк").name, "no", fop_income.LOAN)
        self.assertEqual([(e.entry_kind, e.amount) for e in self.book(loan["document"])], [("non_income", 400)])
        self.assertEqual(self.income(), 0)

    def test_currency_sale_is_never_income(self):
        enable_options("use_multi_currency")
        sale_account = make_bank_account(owner=self.org, currency=make_currency("USD").name).name
        make_currency_rate(currency="USD", rate=41.25, rate_date=self.day)
        receipt = make_bank_receipt(kind="currency_sale", organization=self.org, bank_account=self.account, currency_account=sale_account, posting_date=self.day)
        self.assertEqual(fop_income.classify("Bank Receipt", receipt.name), {"income": False, "reason": fop_income.RULES["currency_sale"][1], "kind": "currency_sale"})
        receipt.submit()
        self.assertEqual(self.book(receipt.name, ("income",)), [])
        line = self.line(900, suggested_kind="currency_sale", counterparty=make_cp().name)
        self.assertFalse(fop_income.classify(LINE, line.name)["income"])
        with self.assertRaises(frappe.ValidationError):
            fop_income.switch("Bank Receipt", receipt.name, "income")

    def test_manual_cash_income(self):
        box = make_cash_box(organization=self.org).name
        result = fop_income.add_income(500, self.org, "cash", self.day, cash_box=box)
        receipt = frappe.get_doc("Cash Receipt", result["document"])
        self.assertEqual((receipt.docstatus, receipt.operation_kind, receipt.document_amount), (1, "customer_payment", 500))
        self.assertEqual(receipt.counterparty, frappe.db.get_value("Counterparty", {"predefined_id": "retail_customer"}))
        self.assertEqual([(e.entry_kind, e.amount) for e in self.book(receipt.name, doctype="Cash Receipt")], [("income", 500)])
        self.assertEqual(self.income(), 500)
        kinds = [r for r in fop_income.get_feed(self.org, self.day, self.day)["rows"] if r["document"] == receipt.name]
        self.assertEqual((kinds[0]["source"], kinds[0]["income"]), ("Каса", True))
        fop_income.switch("Cash Receipt", receipt.name, "non_income", fop_income.OWNER)
        self.assertEqual(self.income(), 0)
        self.assertEqual([e.entry_kind for e in self.book(receipt.name, doctype="Cash Receipt")], ["non_income"])

    def test_manual_bank_income_for_a_client(self):
        client = make_cp()
        result = fop_income.add_income(250, self.org, "bank", self.day, counterparty=client.name)
        self.assertEqual(frappe.db.get_value("Bank Receipt", result["document"], ["docstatus", "counterparty"]), (1, client.name))
        self.assertEqual(self.income(), 250)

    def test_cash_receipt_tax_book_rules(self):
        self.assertTrue(hasattr(cash_receipt.CashReceipt, "tax_book_movements"))
        box = make_cash_box(organization=self.org).name
        receipt = frappe.get_doc("Cash Receipt", fop_income.add_income(80, self.org, "cash", self.day, cash_box=box)["document"])
        item = fop_income._item("own_transfer", "Переказ між своїми рахунками")
        other = frappe.copy_doc(receipt)
        other.operation_kind, other.income_expense_item, other.payment_details = "other", item, []
        self.assertEqual(other.tax_book_movements(), [])  # «other» without the owner's item is not in the book
        other.income_expense_item = fop_income._item("owner_contribution", "Внесок власника")
        self.assertEqual([r["entry_kind"] for r in other.tax_book_movements()], ["non_income"])

    def test_patch_declares_the_register_idempotently_and_keeps_the_others(self):
        from frappe.beeone.registers import meta

        from beeone_app.hooks import ensure_document_movements
        from beeone_app.patches import t2895_cash_receipt_tax_book_register as patch

        box = make_cash_box(organization=self.org).name
        receipt = frappe.get_doc("Cash Receipt", fop_income.add_income(60, self.org, "cash", self.day, cash_box=box)["document"])
        current = list(meta.movement_registers("Cash Receipt"))
        old = [name for name in current if name != "Tax Book Entry"] + ["Tax Book Entry"] * 0
        ensure_document_movements("Cash Receipt", old)  # a site before the patch
        self.assertNotIn("Tax Book Entry", meta.movement_registers("Cash Receipt"))
        patch.execute()
        after = list(meta.movement_registers("Cash Receipt"))
        patch.execute()
        self.assertEqual(list(meta.movement_registers("Cash Receipt")), after)
        self.assertIn("Tax Book Entry", after)
        self.assertEqual(sorted(set(old) - set(after)), [])  # the registers declared before stay
        self.assertEqual(frappe.db.get_value("Cash Receipt", receipt.name, ["docstatus", "document_amount"]), (1, 60))

    def test_classify_is_public_and_writes_nothing(self):
        line = self.line(1000)
        frappe.db.set_value(LINE, line.name, {"counterparty": make_cp().name, "suggested_kind": "customer_payment", "line_state": "matched"})
        before = frappe.db.get_value(LINE, line.name, "*", as_dict=True)
        writes = frappe.db.sql("select count(*) from `tabVersion`")[0][0], frappe.db.count("Counterparty"), frappe.db.count("Bank Receipt")
        self.assertEqual(fop_income.classify(LINE, line.name), {"income": True, "reason": "Оплата від клієнта", "kind": "customer_payment"})
        self.assertEqual(fop_income.classify(LINE, statement_line=frappe.get_doc(LINE, line.name))["income"], True)
        unknown = self.line(50)
        self.assertEqual(fop_income.classify(LINE, unknown.name)["income"], None)
        self.assertEqual(frappe.db.get_value(LINE, line.name, "*", as_dict=True), before)
        self.assertEqual((frappe.db.sql("select count(*) from `tabVersion`")[0][0], frappe.db.count("Counterparty"), frappe.db.count("Bank Receipt")), writes)

    def test_feed_marks_a_line_without_a_document(self):
        line = self.line(120)
        rows = fop_income.get_feed(self.org, self.day, self.day)["rows"]
        row = next(r for r in rows if r["name"] == line.name)
        self.assertEqual((row["kind"], row["label"], row["question"]), ("line", "Перевірте", "Це оплата від клієнта?"))
        fop_income.answer_line(line.name, "yes")
        rows = fop_income.get_feed(self.org, self.day, self.day)["rows"]
        self.assertFalse([r for r in rows if r["name"] == line.name])


def make_cp():
    from beeone_app.tests.factories.counterparties import make_counterparty

    return make_counterparty(is_customer=1)
