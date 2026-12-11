# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2811: «Платіжний календар» and «Помічник оплат» open when the organization has a Budget Settlement with
payment_deadline and a Payroll Statement in the period. The core forbids SQL functions as strings in the fields
(«SQL functions are not allowed as strings in SELECT: max(payment_deadline)»); the latest deadline and the latest
payout day are read without them, and the other calls that failed the same way use the dict syntax.

Sources: docs/гроші/звіт-платіжний-календар.md («Автоматичні джерела прогнозу»: податки за логікою помічника оплат).
"""

from decimal import Decimal

import frappe
from frappe.utils import add_days, add_months, get_first_day

from beeone_app.money import payment_assistant
from beeone_app.tests.factories.tax_reporting import make_budget_settlement_entry
from beeone_app.tests.money.test_t2789_cash_forecast import CashForecastCase, set_switch


class TestTaxesWithBudgetSettlement(CashForecastCase):
    def setUp(self):
        super().setUp()
        self.period = get_first_day(add_months(self.today, -1))
        # VAT of the previous month: two movements with deadlines, the latest one is the term of payment
        for days, accrued in ((3, 700), (5, 500)):
            make_budget_settlement_entry(
                organization=self.org, charge_kind="vat", tax_period=self.period, accrued=accrued,
                payment_deadline=add_days(self.today, days),
            )
        # PIT of the previous month without a stored deadline: paid on the latest payout day of the period
        make_budget_settlement_entry(organization=self.org, charge_kind="pit", tax_period=self.period, accrued=300)
        for day in (add_days(self.period, 4), self.today):
            frappe.get_doc({
                "doctype": "Payroll Statement", "name": "T2811-" + frappe.generate_hash(length=8),
                "organization": self.org, "statement_kind": "wages", "state": "paid", "posting_date": day,
                "pay_period": self.period, "total_amount": 1000, "paid_amount": 1000, "docstatus": 0,
            }).db_insert()

    def test_tax_rows_take_the_latest_deadline_and_payout(self):
        rows = payment_assistant.tax_rows(self.org, add_days(self.today, 10))
        self.assertEqual(
            sorted((r["charge_kind"], str(r["due"]), r["debt"]) for r in rows),
            [("pit", str(self.today), Decimal("300.00")), ("vat", str(add_days(self.today, 5)), Decimal("1200.00"))],
        )

    def test_payment_assistant_list(self):
        rows = payment_assistant.build_list(self.org, add_days(self.today, 10), ["taxes"])
        self.assertEqual([(r["charge_kind"], str(r["due"])) for r in rows],
                         [("pit", str(self.today)), ("vat", str(add_days(self.today, 5)))])

    def test_payment_calendar_opens(self):
        set_switch("use_salary", 0)
        self.cash(5000)
        labels = [r["label"] for r in self.rows(days=10) if r.get("row_type") == "item"]
        self.assertIn("Податки й внески (прогноз)", labels)
        self.assertEqual(self.closing(days=10)[-1], 3500)


class TestAggregatesWithoutStringFunctions(CashForecastCase):
    """The other calls with string aggregates in the fields fail the same way; they use the dict syntax now."""

    def test_attribute_counts(self):
        from beeone_app.company.doctype.additional_attribute.additional_attribute import get_attributes_counts

        self.assertEqual(get_attributes_counts(["T2811-none"]), {"T2811-none": 0})

    def test_cash_book_last_sheet(self):
        from beeone_app.money.report.cash_book.cash_book import last_printed_sheet

        self.assertEqual(last_printed_sheet(self.org, "T2811-none", self.uah, self.today.year), 0)

    def test_provision_document_debt(self):
        from beeone_app.ledger.doctype.provision_settings.provision_settings import ProvisionSettings

        row = frappe._dict(counterparty="T2811-none", settlement_document_type="Sales Shipment", settlement_document="none")
        self.assertEqual(ProvisionSettings._document_debt(frappe._dict(organization=self.org), row), Decimal("0"))
