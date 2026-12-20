# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2868: «Витрати майбутніх періодів» — the reference, the receipt of services and the operation on 39, the monthly writeoff in
the closing (П(С)БО 16 п. 7; docs/бухоблік/витрати-майбутніх-періодів.md).

Scenario: an insurance of 1 000 paid in January 2026 for 12 months; the closing of January…March writes Дт 92 Кт 39 by the schedule
(83,33 / 83,34 / 83,33 …), the twelve months bring the whole amount out.
"""

from decimal import Decimal

import frappe

from beeone_app.ledger.closing import step_k2
from beeone_app.ledger.install import (
    install_accounts_class12, install_accounts_class34, install_accounts_class56, install_accounts_class7,
    install_accounts_class9, install_subaccounts, install_subconto_kinds,
)
from beeone_app.ledger.postings import deferred_expense
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_accounting_policy, make_organization
from beeone_app.tests.factories.finance import make_income_expense_item
from beeone_app.tests.factories.ledger import make_ledger_operation, make_ledger_policy
from beeone_app.tests.ledger.t2267_harness import by_code, entries, make_doc, posting_case_class
from beeone_app.tests.ledger.test_t2824_fx_loans_leases import DAY, ExchangeCase

CLOSING = "Ledger Period Closing"
PostingCase = posting_case_class()


def make_element(organization, **values):
    data = {
        "doctype": "Deferred Expense", "title": "Страхування 2026", "organization": organization,
        "income_expense_item": make_income_expense_item().name, "expense_account": "92",
        "amount": 1000, "start_date": "2026-01-01", "months": 12,
    }
    data.update(values)
    return frappe.get_doc(data).insert(ignore_permissions=True)


class TestSchedule(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name

    def test_end_date_and_validation(self):
        element = make_element(self.org)
        self.assertEqual(str(element.end_date), "2026-12-31")
        with self.assertRaises(frappe.ValidationError):
            make_element(self.org, months=0)
        with self.assertRaises(frappe.ValidationError):
            make_element(self.org, amount=0)

    def test_schedule_brings_the_whole_amount_out(self):
        element = make_element(self.org)
        rows = deferred_expense.schedule(element)
        self.assertEqual(len(rows), 12)
        self.assertEqual(sum(amount for _month, amount in rows), Decimal("1000.00"))
        self.assertEqual([str(month) for month, _a in rows][:2], ["2026-01-01", "2026-02-01"])
        self.assertEqual(rows[0][1], Decimal("83.33"))
        self.assertEqual((rows[1][1], rows[-1][1]), (Decimal("83.34"), Decimal("83.33")))


class TestReceiptOnDeferred(PostingCase):
    def _receipt(self, element, **row):
        item = make_income_expense_item().name
        line = {"income_expense_item": item, "amount": 1000, "vat_amount": 200, "total": 1200, "deferred_expense": element.name}
        line.update(row)
        return make_doc(
            "Purchase Receipt", self.payer, counterparty=self.supplier, contract=self.supplier_contract, currency=self.currency,
            warehouse=self.warehouse, department=self.department, operation_kind="from_supplier", inventory=[], expenses=[line],
        )

    def test_services_with_an_element_go_to_39(self):
        element = make_element(self.payer)
        pn2 = by_code(entries(self._receipt(element)))["ПН-2"]
        self.assertEntry(pn2, "39", "631", 1000, dr__income_expense_item=element.income_expense_item)

    def test_amount_must_be_the_amount_of_the_element(self):
        element = make_element(self.payer)
        with self.assertRaises(frappe.ValidationError):
            entries(self._receipt(element, amount=900, total=1100))

    def test_other_organization_is_rejected(self):
        element = make_element(make_organization().name)
        with self.assertRaises(frappe.ValidationError):
            entries(self._receipt(element))


class ClosingCase(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        install_subconto_kinds()
        for install in (install_accounts_class12, install_accounts_class34, install_accounts_class56, install_accounts_class7, install_accounts_class9):
            install()
        install_subaccounts()
        self.org = make_organization().name
        make_accounting_policy(organization=self.org)
        make_ledger_policy(organization=self.org, period="2026-01-01")
        self.element = make_element(self.org)

    def operation(self, element=None, date="2026-01-10", amount=1000, submit=True):
        element = element or self.element
        doc = make_ledger_operation(
            organization=self.org, posting_date=date,
            entries=[{
                "account_dr": "39", "subconto_dr_kind_1": "income_expense_item", "subconto_dr_doctype_1": "Income Expense Item", "subconto_dr_1": element.income_expense_item,
                "account_cr": "301", "amount": amount, "deferred_expense": element.name,
            }],
        )
        if submit:
            doc.submit()
        return doc

    def closing(self, period):
        return frappe.get_doc({"doctype": CLOSING, "organization": self.org, "period": period}).insert(ignore_permissions=True)

    def written(self, doc):
        rows = frappe.get_all(
            "Ledger Entry", {"registrar_type": CLOSING, "registrar": doc.name, "rule_code": step_k2.DEFERRED_CODE},
            ["account_dr", "account_cr", "amount"], order_by="line_no",
        )
        return [(row.account_dr, row.account_cr, Decimal(str(row.amount))) for row in rows]


class TestClosingWriteoff(ClosingCase):
    def test_closing_writes_off_by_the_schedule(self):
        """AC2: January…March, Дт 92 Кт 39 a month; the rerun does not duplicate."""
        self.operation()
        for period, amount in (("2026-01-01", "83.33"), ("2026-02-01", "83.34"), ("2026-03-01", "83.33")):
            doc = self.closing(period)
            result = step_k2.run_k2(doc)
            self.assertEqual(result.state, "done")
            self.assertEqual(self.written(doc), [("92", "39", Decimal(amount))])
            step_k2.run_k2(doc)
            self.assertEqual(self.written(doc), [("92", "39", Decimal(amount))])

    def test_twelve_months_write_off_everything_and_stop(self):
        self.operation()
        total = Decimal(0)
        for month in range(1, 14):
            doc = self.closing(f"2026-{month:02d}-01" if month <= 12 else "2027-01-01")
            step_k2.run_k2(doc)
            total += sum(amount for _dr, _cr, amount in self.written(doc))
        self.assertEqual(total, Decimal("1000.00"))
        balance = frappe.db.sql(
            "select coalesce(sum(case when account_dr='39' then amount else 0 end) - sum(case when account_cr='39' then amount else 0 end), 0) "
            "from `tabLedger Entry` where organization=%s", self.org,
        )[0][0]
        self.assertEqual(Decimal(str(balance)), Decimal(0))

    def test_not_posted_element_is_not_written_off(self):
        self.operation(submit=False)
        doc = self.closing("2026-01-01")
        step_k2.run_k2(doc)
        self.assertEqual(self.written(doc), [])

    def test_late_document_catches_up_in_its_first_closing(self):
        self.operation(date="2026-03-10")
        january = self.closing("2026-01-01")
        step_k2.run_k2(january)
        self.assertEqual(self.written(january), [])
        march = self.closing("2026-03-01")
        step_k2.run_k2(march)
        self.assertEqual(self.written(march), [("92", "39", Decimal("250.00"))])

    def test_operation_checks_the_element(self):
        with self.assertRaises(frappe.ValidationError):
            self.operation(amount=900)
        self.operation()
        with self.assertRaises(frappe.ValidationError):
            self.operation(date="2026-01-12")


# ---------------------------------------------------------------- T-3035: the schedule runs over what stands on 39

class TestForeignCurrencyElement(ClosingCase):
    """T-3035 (аудит 2026-12-20): a licence of 1 200 USD for 12 months at the rate 41 stands on 39 as 49 200 UAH; the writeoff
    takes 4 100 UAH a month and the whole 49 200 out (П(С)БО 16 п. 7; НП(С)БО 21 п. 6 — the rate of the date of the operation)."""

    def setUp(self):
        super().setUp()
        self.element.db_set("amount", 1200)  # the amount of the element is in the currency of the document (USD)
        self.element.reload()

    def _post_in_hryvnias(self, base):
        doc = self.operation(amount=1200)
        # the debit of 39 of the document in the accounting currency, as ПН-2 posts it (1200 USD × 41)
        frappe.db.sql(
            "update `tabLedger Entry` set amount=%s where registrar_type='Ledger Operation' and registrar=%s and account_dr='39'",
            (base, doc.name),
        )
        return doc

    def _balance_39(self):
        value = frappe.db.sql(
            "select coalesce(sum(case when account_dr='39' then amount else 0 end) - sum(case when account_cr='39' then amount else 0 end), 0) "
            "from `tabLedger Entry` where organization=%s",
            self.org,
        )[0][0]
        return Decimal(str(value))

    def test_ac1_usd_licence_is_written_off_from_39_in_hryvnias(self):
        self._post_in_hryvnias("49200.00")
        for period, amount in (("2026-01-01", "4100.00"), ("2026-02-01", "4100.00")):
            doc = self.closing(period)
            step_k2.run_k2(doc)
            self.assertEqual(self.written(doc), [("92", "39", Decimal(amount))])
        self.assertEqual(self._balance_39(), Decimal("41000.00"))

    def test_ac2_last_month_takes_the_rounding_kopecks(self):
        # 1 200 USD at the rate 41,0083: 49 209,96 → 4 100,83 a month, the kopecks of the rounding go by the cumulative schedule
        self._post_in_hryvnias("49209.96")
        total = Decimal(0)
        for month in range(1, 13):
            doc = self.closing(f"2026-{month:02d}-01")
            step_k2.run_k2(doc)
            total += sum(amount for _dr, _cr, amount in self.written(doc))
        self.assertEqual(total, Decimal("49209.96"))
        self.assertEqual(self._balance_39(), Decimal(0))
        after = self.closing("2027-01-01")
        step_k2.run_k2(after)
        self.assertEqual(self.written(after), [])

    def test_schedule_over_the_base_amount(self):
        rows = deferred_expense.schedule(self.element, Decimal("49209.96"))
        self.assertEqual(sum(amount for _month, amount in rows), Decimal("49209.96"))

    def test_cancel_posting_reverses_nothing_left_on_39(self):
        doc = self._post_in_hryvnias("49200.00")
        closing = self.closing("2026-01-01")
        step_k2.run_k2(closing)
        doc.cancel()
        self.assertEqual(frappe.db.count("Ledger Entry", {"registrar_type": "Ledger Operation", "registrar": doc.name}), 0)
        again = self.closing("2026-02-01")
        step_k2.run_k2(again)
        self.assertEqual(self.written(again), [], "a cancelled document is not written off")


class TestForeignReceiptPostsBase(ExchangeCase):
    def test_pn_2_debit_39_is_in_hryvnias_with_the_amount_of_the_element_in_usd(self):
        element = make_element(self.payer, amount=1200)
        line = {"income_expense_item": make_income_expense_item().name, "amount": 1200, "vat_amount": 0, "total": 1200, "deferred_expense": element.name}
        doc = make_doc(
            "Purchase Receipt", self.payer, counterparty=self.supplier, contract=self.supplier_contract, currency=self.usd,
            warehouse=self.warehouse, department=self.department, operation_kind="from_supplier", inventory=[], expenses=[line],
            exchange_rate=41, exchange_multiplicity=1, posting_date=DAY,
        )
        pn2 = by_code(entries(doc))["ПН-2"]
        self.assertEntry(pn2, "39", "631", 49200)
