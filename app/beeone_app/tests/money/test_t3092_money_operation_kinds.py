# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3092: the extension point `money_operation_kinds` — an extra operation kind of Cash Receipt / Bank Receipt registered by
a client application.

Source of truth: docs/гроші/види-операцій-надходження-розширення.md. The extra kind of the test («Інше (тест)», base
`other`) behaves exactly as «Інше»: the same movements of the registers and the same ledger entries (А1: Дт 301 / 311
Кт 7xx by the item), the reversal on the cancellation; the defaults of the kind are put when it is chosen.
Example (as in the task): 1500.00 UAH to the cash box, and 100 USD at the rate 41.5 (4150.00 UAH) to the bank account.
"""

from unittest.mock import patch

import frappe

from beeone_app.money import operation_kinds
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.forms import change, new

KIND = "test_other_receipt"
IDENTITY = {"name", "creation", "modified", "owner", "modified_by", "docstatus", "idx", "registrar", "registrar_type", "line_no", "recorded_at"}
REGISTERS = ("Cash Balance", "Income Expense", "Ledger Entry", "Management Entry")


def register_test_kinds():
    """The hook function of the test: one extra kind for each of the two documents."""
    return [
        {"doctype": doctype, "value": KIND, "label": "Інше (тест)", "base": "other", "defaults": defaults}
        for doctype in ("Cash Receipt", "Bank Receipt")
    ]


def defaults():
    item = frappe.db.get_value("Cash Flow Item", {"title": "Прибуток T-3092"})
    return {"cash_flow_item": item, "income_expense_item": frappe.db.get_value("Income Expense Item", {"title": "Інші доходи T-3092"}),
            "reflect_in_management": 1, "reflect_in_ledger": 0}


class TestMoneyOperationKinds(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import enable_options, make_bank_account, make_cash_box, make_currency, make_currency_rate, make_organization
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
        from beeone_app.tests.factories.ledger import make_ledger_policy
        from beeone_app.tests.factories.money import make_cash_flow_item

        enable_options("use_multi_currency")
        self.org = make_organization().name
        make_ledger_policy(organization=self.org, period="2026-01-01")
        self.uah = make_currency("UAH").name
        self.usd = make_currency("USD").name
        self.box = make_cash_box(organization=self.org, currency=self.uah).name
        self.bank = make_bank_account(owner=self.org, currency=self.usd).name
        self.line = make_business_line().name
        self.flow = make_cash_flow_item(title="Прибуток T-3092", direction="receipt").name
        self.item = make_income_expense_item(title="Інші доходи T-3092", item_kind="income", expense_class=None, expense_element=None).name
        for rate in (41.5,):
            make_currency_rate(currency=self.usd, rate_date="2026-03-15", rate=rate, multiplicity=1)
        self.register_kinds()

    def register_kinds(self):
        real = frappe.get_hooks

        def hooks(name=None, *args, **kwargs):
            if name == operation_kinds.HOOK:
                return ["beeone_app.tests.money.test_t3092_money_operation_kinds.register_test_kinds"]
            return real(name, *args, **kwargs)

        patcher = patch("frappe.get_hooks", hooks)
        patcher.start()
        self.addCleanup(operation_kinds.sync_meta)
        self.addCleanup(patcher.stop)
        operation_kinds.sync_meta()

    # ------------------------------------------------------------ the metadata

    def test_options_and_conditions_get_the_kind_only_when_registered(self):
        for doctype in operation_kinds.DOCTYPES:
            options = frappe.get_meta(doctype).get_field("operation_kind").options.split("\n")
            self.assertEqual(options[-1], KIND)
            self.assertEqual(options[:-1], operation_kinds.standard_kinds(doctype))
        depends = frappe.get_meta("Cash Receipt").get_field("income_expense_item").depends_on
        self.assertEqual(depends, f"eval:(doc.operation_kind==='other' || doc.operation_kind==='{KIND}')")
        self.assertEqual(operation_kinds.base_kind("Cash Receipt", KIND), "other")
        self.assertEqual(operation_kinds.base_kind("Cash Receipt", "from_bank"), "from_bank")

    def test_site_without_registration_has_the_standard_options(self):
        with patch("beeone_app.money.operation_kinds.registered", return_value=[]):
            operation_kinds.sync_meta()
        for doctype in operation_kinds.DOCTYPES:
            self.assertNotIn(KIND, frappe.get_meta(doctype).get_field("operation_kind").options)
        self.assertEqual(frappe.get_meta("Cash Receipt").get_field("income_expense_item").depends_on, "eval:doc.operation_kind==='other'")

    # ------------------------------------------------------------ the choice of the kind: the defaults

    def test_choice_puts_the_defaults(self):
        doc = new("Cash Receipt", organization=self.org, cash_box=self.box)
        change(doc, "operation_kind", KIND)
        self.assertEqual(doc.cash_flow_item, self.flow)
        self.assertEqual(doc.income_expense_item, self.item)
        self.assertEqual(doc.reflect_in_ledger, 0)
        self.assertEqual(doc.reflect_in_management, 1)

    def test_missing_catalog_item_is_skipped(self):
        frappe.db.set_value("Income Expense Item", self.item, "title", "Інші доходи (перейменовано)")
        doc = new("Cash Receipt", organization=self.org, cash_box=self.box)
        change(doc, "operation_kind", KIND)
        self.assertEqual(doc.cash_flow_item, self.flow)
        self.assertFalse(doc.get("income_expense_item"))

    # ------------------------------------------------------------ posting like the base kind

    def cash_receipt(self, kind, ledger=1):
        doc = frappe.get_doc({
            "doctype": "Cash Receipt", "posting_date": "2026-03-15", "posting_time": "10:00:00", "operation_kind": kind,
            "organization": self.org, "cash_box": self.box, "currency": self.uah, "exchange_rate": 1, "exchange_multiplicity": 1,
            "cash_flow_item": self.flow, "income_expense_item": self.item, "business_line": self.line,
            "document_amount": 1500, "accepted_from": "Петренко П. П.", "reflect_in_ledger": ledger, "reflect_in_management": 1,
        }).insert(ignore_permissions=True)
        doc.submit()
        return doc

    def bank_receipt(self, kind):
        doc = frappe.get_doc({
            "doctype": "Bank Receipt", "posting_date": "2026-03-15", "posting_time": "10:00:00", "operation_kind": kind,
            "organization": self.org, "bank_account": self.bank, "currency": self.usd, "exchange_rate": 41.5,
            "exchange_multiplicity": 1, "cash_flow_item": self.flow, "income_expense_item": self.item, "business_line": self.line,
            "document_amount": 100, "reflect_in_ledger": 1, "reflect_in_management": 1,
        }).insert(ignore_permissions=True)
        doc.submit()
        return doc

    def registers(self, doc):
        result = {}
        for register in REGISTERS:
            rows = frappe.get_all(register, filters={"registrar": doc.name}, fields=["*"], order_by="creation, name")
            result[register] = [{k: v for k, v in row.items() if k not in IDENTITY and not k.endswith("_at")} for row in rows]
        return result

    def test_cash_receipt_posts_like_other(self):
        base = self.cash_receipt("other")
        extra = self.cash_receipt(KIND)
        base_rows, extra_rows = self.registers(base), self.registers(extra)
        self.assertEqual(extra_rows, base_rows)
        self.assertEqual(extra.operation_kind, KIND)
        # 1500.00 UAH: the cash box, the income by the item
        self.assertEqual(sum(float(r["amount"]) for r in extra_rows["Cash Balance"]), 1500)
        self.assertEqual(sum(float(r.get("income") or 0) for r in extra_rows["Income Expense"]), 1500)
        entries = extra_rows["Ledger Entry"]
        self.assertEqual(len(entries), 1)
        self.assertEqual((entries[0]["account_dr"], float(entries[0]["amount"])), ("301", 1500))

    def test_cash_receipt_cancel_reverses_everything(self):
        extra = self.cash_receipt(KIND)
        extra.cancel()
        for register in REGISTERS:
            total = frappe.db.sql(
                f"select count(*) from \"tab{register}\" where registrar = %s", extra.name)[0][0]
            self.assertEqual(total, 0, register)

    def test_cash_receipt_without_ledger_flag_writes_management_only(self):
        extra = self.cash_receipt(KIND, ledger=0)
        rows = self.registers(extra)
        self.assertEqual(rows["Ledger Entry"], [])
        self.assertEqual(sum(float(r["amount"]) for r in rows["Cash Balance"]), 1500)

    def test_bank_receipt_in_currency_posts_like_other(self):
        base = self.bank_receipt("other")
        extra = self.bank_receipt(KIND)
        base_rows, extra_rows = self.registers(base), self.registers(extra)
        self.assertEqual(extra_rows, base_rows)
        entries = extra_rows["Ledger Entry"]
        self.assertEqual(len(entries), 1)
        self.assertEqual((entries[0]["account_dr"], float(entries[0]["amount"])), ("312", 4150))
        self.assertEqual(float(entries[0]["currency_amount_dr"]), 100)
        extra.cancel()
        self.assertEqual(frappe.db.count("Ledger Entry", {"registrar": extra.name}), 0)

    def test_extra_kind_clears_the_foreign_fields_like_other(self):
        """«Інше» keeps the item and the line and clears the others (the base rule of KIND_FIELDS)."""
        doc = frappe.get_doc({
            "doctype": "Cash Receipt", "posting_date": "2026-03-15", "operation_kind": KIND, "organization": self.org,
            "cash_box": self.box, "currency": self.uah, "cash_flow_item": self.flow, "income_expense_item": self.item,
            "business_line": self.line, "document_amount": 10, "accepted_from": "Петренко П. П.", "bank_account": self.bank,
        }).insert(ignore_permissions=True)
        self.assertEqual(doc.income_expense_item, self.item)
        self.assertEqual(doc.business_line, self.line)
        self.assertFalse(doc.bank_account)
