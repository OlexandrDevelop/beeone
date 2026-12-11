# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2801: the report «Платіжний календар» — the forecast horizon of the dashboard, the opening balance with overdue
payments, the names of counterparties and documents, the menu, the widget «Касові розриви» without an option."""

from datetime import date, timedelta
from unittest.mock import patch

import frappe
from frappe.utils import add_days, flt

from beeone_app.company.dashboard import drilldown, registry, widgets_result
from beeone_app.tests.factories.counterparties import make_counterparty
from beeone_app.tests.money.test_t2789_cash_forecast import CashForecastCase


class TestT2801Horizon(CashForecastCase):
    def test_forecast_end_is_at_least_30_days(self):
        self.assertEqual(widgets_result.forecast_end("month", date(2026, 12, 11)), date(2027, 1, 10))
        self.assertEqual(widgets_result.forecast_end("year", date(2026, 12, 11)), date(2027, 1, 10))
        self.assertEqual(widgets_result.forecast_end("year", date(2026, 3, 1)), date(2026, 12, 31))

    def test_drilldown_opens_the_calendar_ahead(self):
        today = date(2026, 12, 11)
        with patch("beeone_app.company.dashboard.params.current_date", return_value=today):
            link = drilldown._report_link("cash_gaps", {"period": "month"})
        self.assertEqual(link["filters"]["period_from"], today)
        self.assertEqual(link["filters"]["period_to"], today + timedelta(days=30))

    def test_widget_needs_no_option(self):
        self.assertIsNone(registry.WIDGETS["cash_gaps"]["condition"])


class TestT2801Report(CashForecastCase):
    def test_opening_is_cash_and_overdue_fall_on_the_first_day(self):
        self.cash(1000)
        self.plan("PO-T2801-OLD", -5, 700)  # an overdue payment
        self.plan("PO-T2801-NEW", 2, 100)
        columns, rows = frappe.get_attr(
            "beeone_app.money.report.payment_calendar_report.payment_calendar_report.report_rows"
        )(self.filters(days=5, exclude_auto=1))[:2]
        first = columns[1]["fieldname"]
        opening = next(r for r in rows if r.get("row_type") == "opening")
        closing = next(r for r in rows if r.get("row_type") == "closing")
        self.assertEqual(flt(opening[first], 2), 1000)  # the cash, the overdue plan does not change the opening
        self.assertEqual(flt(closing[first], 2), 300)  # the overdue payment is in the first day

    def test_names_of_counterparties_and_documents(self):
        from beeone_app.money.report.payment_calendar_report import payment_calendar_report as report

        counterparty = make_counterparty(counterparty_name="ТОВ «Календар T-2801»")
        recurring = self.recurring(title="Оренда складу T-2801")
        plan = [
            {"counterparty": counterparty.name, "planning_document_type": "Recurring Payment", "planning_document": recurring.name},
        ]
        names = report._presentations(plan)
        self.assertEqual(names["counterparty"][counterparty.name], "ТОВ «Календар T-2801»")
        self.assertIn("Оренда складу T-2801", names["planning_document"][recurring.name])
        self.assertNotEqual(names["planning_document"][recurring.name], recurring.name)


class TestT2801Menu(CashForecastCase):
    def test_menu_items(self):
        from beeone_app.core import desk

        section = next(s for s in desk.HUBS if s[0] == "finance_treasury")
        groups = dict(section[3])
        bank = dict(groups["Банк і Каса"])
        reports = dict(groups["Звіти"])
        self.assertEqual(reports.get("Платіжний календар"), "Payment Calendar Report")
        self.assertEqual(bank.get("Регулярні платежі"), "Recurring Payment")
        self.assertEqual(bank.get("Налаштування прогнозу"), "Cash Forecast Settings")
