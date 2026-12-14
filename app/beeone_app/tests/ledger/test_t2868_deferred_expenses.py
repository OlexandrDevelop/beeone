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
