# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Month Closing posting (docs/фінанси/закриття-місяця.md, «Алгоритми», «Рухи по регістрах», А9): the steps write their
movements, the cancel deletes them, a month with a sale gives the financial result of the report «Прибутки і збитки».

Scenario: stock of 10 pieces for 400 (received in June), a sale of 1 piece for 100 on 15 June; the closing of June
finds the same cost 40 that the shipment wrote at posting (FIFO, T-2542), so it adds no correction.
"""

import frappe

from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.closing import ensure_closing_data, make_june_sale, make_month_closing_doc
from beeone_app.tests.factories.finance import make_income_expense_item

LINE_REGISTERS = (
    "Stock", "Stock Cost Layer", "Sales Register", "Income Expense", "Financial Result", "Cash Balance",
    "Customer Settlements", "Supplier Settlements", "Management Entry",
)


def _count(register, closing):
    return frappe.db.count(register, {"registrar_type": "Month Closing", "registrar": closing})


class TestMonthClosingPosting(BeeOneTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # the predefined data is created once and kept: it is idempotent and costs seconds on a cold site
        ensure_closing_data()
        frappe.db.commit()
        # a throw-away run loads the metadata and the code once, so that no single test carries the cost of a cold site
        from beeone_app.tests.factories.company import make_cash_box, make_currency, make_currency_rate

        organization = make_june_sale().organization
        from beeone_app.company.settings import clear_settings_cache

        frappe.db.set_single_value("BeeOne Settings", "use_multi_currency", 1)
        clear_settings_cache()
        usd = make_currency("USD").name
        make_cash_box(organization=organization, currency=usd)
        make_currency_rate(currency=usd, rate_date="2026-06-30", rate=41.0)
        make_month_closing_doc(organization).submit()
        frappe.db.rollback()
        clear_settings_cache()

    def _sale(self):
        return make_june_sale()

    def _closing(self, organization, **values):
        return make_month_closing_doc(organization, **values)

    def test_posting_runs_every_step_and_writes_the_movements(self):
        shipment = self._sale()
        closing = self._closing(shipment.organization)
        self.assertEqual([row.step for row in closing.steps][0], "check")
        closing.submit()
        closing.reload()
        self.assertEqual(closing.closing_state, "closed", [(r.step, r.step_state, r.message) for r in closing.steps] + [(i.severity, i.message, i.document) for i in closing.issues])
        states = {row.step: row.step_state for row in closing.steps}
        self.assertEqual(states["check"], "done")
        self.assertEqual(states["cost"], "done")
        self.assertEqual(states["financial_result"], "done")

        # the cost of the sale: 1 piece for 40 — the shipment writes it at posting (FIFO of the batches as in 1С, T-2542);
        # the final cost is the same, so the closing writes no correction to «Доходи і витрати» and «Продажі»
        cost_item = frappe.db.get_value("Income Expense Item", {"predefined_id": "cost_of_goods"})
        posted = frappe.get_all(
            "Income Expense", {"registrar_type": "Sales Shipment", "registrar": shipment.name, "income_expense_item": cost_item},
            ["expense"],
        )
        self.assertEqual(sum(row.expense for row in posted), 40)
        self.assertEqual(
            frappe.db.get_value("Sales Register", {"registrar_type": "Sales Shipment", "registrar": shipment.name}, "cost"), 40
        )
        correction = frappe.get_all(
            "Income Expense", {"registrar_type": "Month Closing", "registrar": closing.name, "income_expense_item": cost_item},
            ["expense"],
        )
        self.assertEqual(sum(row.expense for row in correction), 0)
        self.assertEqual(frappe.get_all("Sales Register", {"registrar_type": "Month Closing", "registrar": closing.name}), [])
        self.assertTrue(_count("Management Entry", closing.name))

        # the financial result: income and cost of goods of the month by the groups
        result = {
            row.item_group: row
            for row in frappe.get_all(
                "Financial Result", {"registrar_type": "Month Closing", "registrar": closing.name, "organization": closing.organization},
                ["item_group", "income", "expense", "result"],
            )
        }
        self.assertEqual(result["income"].income, 100)
        self.assertEqual(result["cost_of_goods"].expense, 40)
        self.assertEqual(sum(row.result for row in result.values()), 60)

    def test_profit_and_loss_report_shows_the_financial_result_of_the_closed_month(self):
        from beeone_app.finance.report.profit_and_loss import fin_result_source

        shipment = self._sale()
        closing = self._closing(shipment.organization)
        closing.submit()
        filters = frappe._dict(
            organization=shipment.organization, period_from="2026-06-01", period_to="2026-06-30", source="Фінансовий результат"
        )
        lines = fin_result_source.calculate(filters)
        self.assertEqual(sum(line["net_result"] for line in lines.values()), 60)
        self.assertEqual(sum(line["gross_profit"] for line in lines.values()), 60)
        self.assertEqual(fin_result_source.compare_sources(filters), [])

    def test_cancel_deletes_the_movements_of_all_the_steps(self):
        shipment = self._sale()
        closing = self._closing(shipment.organization)
        closing.submit()
        self.assertTrue(_count("Financial Result", closing.name))
        closing.cancel()
        for register in LINE_REGISTERS:
            self.assertEqual(_count(register, closing.name), 0, register)
        closing.reload()
        self.assertEqual(closing.closing_state, "not_started")
        self.assertEqual({row.step_state for row in closing.steps if row.enabled}, {"pending"})

    def test_repeated_run_of_a_step_does_not_duplicate_its_movements(self):
        shipment = self._sale()
        closing = self._closing(shipment.organization)
        closing.submit()
        closing.reload()
        before = {register: _count(register, closing.name) for register in LINE_REGISTERS}
        closing.run_step("cost")
        closing.run_step("financial_result")
        self.assertEqual({register: _count(register, closing.name) for register in LINE_REGISTERS}, before)

    def test_cancel_of_a_step_deletes_its_movements_and_the_later_steps(self):
        shipment = self._sale()
        closing = self._closing(shipment.organization)
        closing.submit()
        closing.reload()
        closing.cancel_step("financial_result")
        self.assertEqual(_count("Financial Result", closing.name), 0)
        closing.reload()
        # the earlier steps stay done (the cost step has nothing to correct: the shipment wrote the cost at posting, T-2542)
        states = {row.step: row.step_state for row in closing.steps}
        self.assertEqual(states["cost"], "done")
        self.assertNotEqual(states["financial_result"], "done")
        self.assertEqual(closing.closing_state, "in_progress")

    def test_distribution_moves_the_overhead_to_the_business_lines(self):
        from beeone_app.finance.data.business_lines import get_predefined
        from beeone_app.tests.factories.finance import make_income_expense_entry

        shipment = self._sale()
        item = make_income_expense_item(expense_class="indirect", distribution_method="by_revenue")
        overhead = get_predefined("overhead")
        make_income_expense_entry(
            organization=shipment.organization, business_line=overhead, department=shipment.department, income_expense_item=item.name, expense=30,
            date="2026-06-20",
        )
        closing = self._closing(shipment.organization)
        closing.submit()
        rows = frappe.get_all(
            "Income Expense",
            {"registrar_type": "Month Closing", "registrar": closing.name, "income_expense_item": item.name},
            ["business_line", "expense"],
        )
        by_line = {row.business_line: row.expense for row in rows}
        self.assertEqual(by_line[overhead], -30)
        sale_line = frappe.db.get_value(
            "Income Expense", {"organization": shipment.organization, "registrar": shipment.name, "income": [">", 0]}, "business_line"
        )
        self.assertEqual(by_line[sale_line], 30)

    def test_lock_step_sets_the_lock_date_and_the_cancel_returns_it(self):
        shipment = self._sale()
        closing = self._closing(shipment.organization, lock_after=1)
        closing.submit()
        lock = frappe.db.get_value("Period Lock", {"organization": shipment.organization}, "lock_date")
        self.assertEqual(str(lock), "2026-06-30")
        closing.reload()
        closing.cancel()
        # T-2819: the organization had no lock before the closing — the cancel does not lock May, the lock goes away
        self.assertFalse(frappe.db.exists("Period Lock", {"organization": shipment.organization}))

    def test_exchange_differences_revalue_the_foreign_cash_and_write_the_gain(self):
        from datetime import date, datetime, timedelta

        from frappe.beeone.registers.posting import Moment

        from beeone_app.tests.factories.company import make_cash_box, make_currency, make_currency_rate
        from beeone_app.tests.factories.inventory import put_record

        shipment = self._sale()
        frappe.db.set_single_value("BeeOne Settings", "use_multi_currency", 1)
        from beeone_app.company.settings import clear_settings_cache

        clear_settings_cache()
        usd = make_currency("USD").name
        box = make_cash_box(organization=shipment.organization, currency=usd)
        make_currency_rate(currency=usd, rate_date="2026-06-30", rate=41.0)
        put_record(
            "Cash Balance", "receipt", moment=Moment(date(2026, 6, 2), timedelta(0), datetime(2026, 6, 2), "AAC"),
            organization=shipment.organization, cash_kind="cash", cash_account_type="Cash Box", cash_account=box.name,
            currency=usd, amount_currency=100, amount=4000,
        )
        closing = self._closing(shipment.organization)
        closing.submit()
        closing.reload()
        self.assertEqual({row.step: row.step_state for row in closing.steps}["exchange_differences"], "done")
        cash = frappe.get_all(
            "Cash Balance", {"registrar_type": "Month Closing", "registrar": closing.name}, ["amount", "amount_currency"]
        )
        self.assertEqual([(row.amount, row.amount_currency) for row in cash], [(100, 0)])
        gain = frappe.db.get_value("Income Expense Item", {"predefined_id": "exchange_gain"})
        income = frappe.get_all(
            "Income Expense", {"registrar_type": "Month Closing", "registrar": closing.name, "income_expense_item": gain}, ["income"]
        )
        self.assertEqual(sum(row.income for row in income), 100)
        closing.cancel()
        self.assertEqual(_count("Cash Balance", closing.name), 0)

    def test_registers_of_the_closing_are_declared(self):
        from frappe.beeone.registers import meta

        declared = set(meta.movement_registers("Month Closing"))
        self.assertTrue({"Stock", "Income Expense", "Financial Result", "Stock Cost Layer", "Management Entry"} <= declared)
        self.assertIn("Ledger Entry", meta.movement_registers("Ledger Period Closing"))
