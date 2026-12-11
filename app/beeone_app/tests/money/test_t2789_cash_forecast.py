# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2789: the payment calendar with the full forecast of the cash gaps — the automatic sources (salary, taxes, loans, rent,
recurring payments) without doubling with the plan and the payments, the first gap and its depth, the variant «Касові
розриви», the scenarios «що як», the customer delays, the warnings.

Sources: docs/гроші/звіт-платіжний-календар.md («Касові розриви», «Автоматичні джерела прогнозу», «Без подвоєння»,
«Сценарії «що як»», «Затримки покупців», «Попередження»), docs/гроші/регулярний-платіж.md, docs/гроші/регістр-платіжний-календар.md.
"""

from decimal import Decimal
from unittest.mock import patch

import frappe
from frappe.utils import add_days, add_months, flt, get_first_day, getdate, nowdate

from beeone_app.money.cash_forecast import alerts, engine, sources, summary
from beeone_app.money.cash_forecast.settings import get_settings
from beeone_app.money.report.payment_calendar_report import payment_calendar_report as report
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_cash_box, make_currency, make_organization, make_user
from beeone_app.tests.factories.counterparties import make_counterparty
from beeone_app.tests.factories.money import post_cash_balance, post_payment_calendar


def set_switch(name, value):
    frappe.db.set_single_value("Cash Forecast Settings", name, value)


class CashForecastCase(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.today = getdate(nowdate())
        self.org = make_organization().name
        self.uah = make_currency("UAH").name

    def cash(self, amount):
        post_cash_balance(self.org, "cash", make_cash_box(organization=self.org).name, self.uah, amount, kind="receipt")

    def plan(self, document, days, amount, direction="payment", **values):
        post_payment_calendar(
            self.org, document, add_days(self.today, days), direction=direction, amount_currency=amount, **values
        )

    def filters(self, days=20, **values):
        return {
            "period_from": str(self.today), "period_to": str(add_days(self.today, days)), "organization": self.org,
            "currency": self.uah, "periodicity": "day", "include_overdue": 1, **values,
        }

    def rows(self, **values):
        return report.report_rows(self.filters(**values))[1]

    def closing(self, **values):
        columns, rows = report.report_rows(self.filters(**values))[:2]
        closing = next(r for r in rows if r.get("row_type") == "closing")
        return [flt(closing[c["fieldname"]], 2) for c in columns[1:]]

    def recurring(self, **values):
        data = {
            "doctype": "Recurring Payment", "title": "Оренда офісу", "organization": self.org, "direction": "payment",
            "amount": 1000, "periodicity": "month", "start_date": self.today, "is_active": 1,
        }
        data.update(values)
        return frappe.get_doc(data).insert(ignore_permissions=True)


class TestRecurringPayment(CashForecastCase):
    def test_occurrences(self):
        from beeone_app.money.doctype.recurring_payment.recurring_payment import occurrences

        self.assertEqual(
            [str(d) for d in occurrences("month", "2026-01-31", None, "2026-01-01", "2026-04-30")],
            ["2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30"],
        )
        self.assertEqual(
            [str(d) for d in occurrences("week", "2026-12-01", "2026-12-20", "2026-12-05", "2026-12-31")],
            ["2026-12-08", "2026-12-15"],
        )
        self.assertEqual([str(d) for d in occurrences("quarter", "2026-01-15", None, "2026-01-01", "2026-12-31")],
                         ["2026-01-15", "2026-04-15", "2026-07-15", "2026-10-15"])
        self.assertEqual([str(d) for d in occurrences("year", "2025-03-01", None, "2026-01-01", "2027-12-31")],
                         ["2026-03-01", "2027-03-01"])

    def test_validation(self):
        with self.assertRaises(frappe.ValidationError):
            self.recurring(amount=0)
        with self.assertRaises(frappe.ValidationError):
            self.recurring(end_date=add_days(self.today, -1))

    def test_in_the_forecast_with_its_own_row_and_switch(self):
        self.cash(5000)
        self.recurring(start_date=add_days(self.today, 2), amount=1000, periodicity="week")
        rows = self.rows(days=10)
        payment = [r for r in rows if r.get("row_type") == "item" and r.get("direction") == "payment"]
        self.assertEqual([r["label"] for r in payment], ["Регулярні платежі (прогноз)"])
        self.assertEqual(sum(flt(v) for k, v in payment[0].items() if k.startswith("p_")), 2000)  # day 2 and day 9
        self.assertEqual(self.closing(days=10)[-1], 3000)
        set_switch("use_recurring", 0)
        self.assertEqual(self.closing(days=10)[-1], 5000)
        self.assertEqual(self.closing(days=10, exclude_auto=1)[-1], 5000)


class TestNoDoubling(CashForecastCase):
    def test_plan_of_the_same_counterparty_in_the_month_takes_the_row_off(self):
        counterparty = make_counterparty().name
        self.recurring(counterparty=counterparty, amount=1000)
        self.assertEqual(self.closing(days=1)[-1], -1000)
        # the planning document of the counterparty (same month, same direction) covers a part, then all
        self.plan("ЗВ-1", 0, 400, counterparty=counterparty)
        self.assertEqual(self.closing(days=1)[-1], -1000)  # 400 from the register + 600 automatic
        auto = [i for i in self.items() if i["source"] != "register"]
        self.assertEqual([i["amount"] for i in auto], [600])
        self.plan("ЗВ-2", 0, 700, counterparty=counterparty)
        self.assertEqual([i for i in self.items() if i["source"] != "register"], [])
        self.assertEqual(self.closing(days=1)[-1], -1100)  # the plan alone

    def test_payment_of_the_month_takes_the_row_off(self):
        counterparty = make_counterparty().name
        self.recurring(counterparty=counterparty, amount=1000)
        post_cash_balance(
            self.org, "cash", make_cash_box(organization=self.org).name, self.uah, 300, kind="expense", counterparty=counterparty
        )
        self.assertEqual([i["amount"] for i in self.items() if i["source"] != "register"], [700])

    def test_other_counterparty_or_direction_does_not_cover(self):
        counterparty = make_counterparty().name
        self.recurring(counterparty=counterparty, amount=1000)
        self.plan("ЗВ-3", 0, 1000, counterparty=make_counterparty().name)
        self.plan("ЗВ-4", 0, 1000, counterparty=counterparty, direction="receipt")
        self.assertEqual([i["amount"] for i in self.items() if i["source"] != "register"], [1000])

    def items(self):
        filters = frappe._dict(self.filters())
        return report._plan_rows(filters, {self.org})


class TestSources(CashForecastCase):

    def statement(self, **values):
        data = {
            "doctype": "Payroll Statement", "name": "T2789-" + frappe.generate_hash(length=8), "organization": self.org,
            "statement_kind": "wages", "state": "approved", "posting_date": self.today, "pay_period": get_first_day(self.today),
            "total_amount": 5000, "paid_amount": 0, "docstatus": 0,
        }
        data.update(values)
        frappe.get_doc(data).db_insert()

    def previous_month(self):
        """The statement of the previous month, paid: its salary is not forecast."""
        self.statement(state="paid", total_amount=9000, paid_amount=9000, pay_period=add_months(get_first_day(self.today), -1))

    def test_salary_unpaid_statement_and_projection(self):
        self.statement(total_amount=5000, paid_amount=1000, payout_deadline=add_days(self.today, 2))
        self.previous_month()
        items = sources.salary(self.org, self.today, add_days(self.today, 2), get_settings())
        self.assertEqual([(str(i["payment_date"]), i["amount"], i["planning_document_type"]) for i in items],
                         [(str(add_days(self.today, 2)), 4000.0, "Payroll Statement")])
        # a month without a statement: the sum of the last statement (9000: the latest period is the current one -> 5000)
        later = add_days(self.today, 70)
        projected = [i for i in sources.salary(self.org, self.today, later, get_settings()) if i["planning_document_type"] is None]
        self.assertTrue(projected)
        self.assertTrue(all(i["amount"] == 5000 for i in projected if "Зарплата" in i["planning_document"]))
        self.assertTrue(all(i["payment_date"] >= self.today and i["cash_flow_item"] == "auto:salary" for i in projected))
        # the approved statement of the period replaces the projection of the same month
        months = {i["planning_document"] for i in projected}
        self.assertEqual(len(months), len(projected))

    def test_salary_switch(self):
        self.previous_month()
        self.statement(payout_deadline=add_days(self.today, 1))
        self.cash(10000)
        self.assertEqual(self.closing(days=5)[-1], 5000)
        set_switch("use_salary", 0)
        self.assertEqual(self.closing(days=5)[-1], 10000)

    def test_taxes_use_the_payment_assistant(self):
        row = {"due": str(add_days(self.today, 3)), "debt": Decimal("1200.50"), "basis": "ПДВ 11.2026"}
        with patch("beeone_app.money.payment_assistant.tax_rows", return_value=[row]) as rows:
            self.cash(5000)
            self.assertEqual(self.closing(days=5)[-1], 3799.5)
            labels = [r["label"] for r in self.rows(days=5) if r.get("row_type") == "item"]
            self.assertIn("Податки й внески (прогноз)", labels)
            rows.assert_called()
            set_switch("use_taxes", 0)
            self.assertEqual(self.closing(days=5)[-1], 5000)

    def loan(self, **values):
        from beeone_app.tests.factories.money import make_loan

        return make_loan(**values)

    def test_loans_principal_and_interest(self):
        loan = self.loan(end_date=add_days(self.today, 10), annual_rate=12)
        self.org = loan.organization
        with patch("beeone_app.money.loans.principal_balance", return_value=100000.0), patch(
            "beeone_app.money.loans.interest_balance", return_value=500.0
        ):
            items = sources.loans(self.org, self.today, add_days(self.today, 10), get_settings())
            principal = [i for i in items if i["amount"] == 100000.0]
            self.assertEqual([str(i["payment_date"]) for i in principal], [str(add_days(self.today, 10))])
            interest = sorted((i for i in items if i["amount"] != 100000.0), key=lambda i: i["payment_date"])
            first = interest[0]
            days = (first["payment_date"] - self.today).days
            self.assertAlmostEqual(first["amount"], 500 + 100000 * 12 / 36500 * days, places=1)
            self.assertEqual(first["counterparty"], loan.lender)
            self.assertEqual(first["planning_document"], loan.name)
            # the plan of the lender in the month takes the rows off
            post_payment_calendar(self.org, "ЗВ-L", first["payment_date"], direction="payment", amount_currency=10**7,
                                  counterparty=loan.lender)
            guarded = engine.apply_guard(items, self.today)
            same_month = [i for i in guarded if i["payment_date"].strftime("%Y-%m") == first["payment_date"].strftime("%Y-%m")]
            self.assertEqual(same_month, [])
            # the switch
            set_switch("use_loans", 0)
            self.assertEqual(sources.collect([self.org], self.today, add_days(self.today, 10), get_settings()), [])

    def test_leases_operating_and_finance(self):
        agreement = {
            "doctype": "Lease Agreement", "name": "T2789-" + frappe.generate_hash(length=6), "organization": self.org,
            "title": "Оренда", "lease_kind": "operating", "counterparty": make_counterparty().name,
            "start_date": add_days(self.today, -100), "end_date": add_days(self.today, 100), "monthly_rent": 2400,
            "deletion_mark": 0, "docstatus": 0,
        }
        frappe.get_doc(agreement).db_insert()
        settings = get_settings()
        items = sources.leases(self.org, self.today, add_days(self.today, 70), settings)
        self.assertTrue(items)
        self.assertTrue(all(i["amount"] == 2400 and i["payment_date"].day == settings.lease_payment_day for i in items))
        self.assertTrue(all(self.today <= i["payment_date"] <= add_days(self.today, 70) for i in items))
        self.assertEqual({i["counterparty"] for i in items}, {agreement["counterparty"]})

    def test_register_and_automatic_rows_are_both_in_the_drilldown(self):
        payment = self.recurring(amount=100)
        self.plan("ЗВ-D", 0, 50)
        result = report.drilldown({"direction": "payment"}, None, self.filters(days=1))
        self.assertEqual(
            {(r["doctype"], r["name"]): r["remainder"] for r in result},
            {("Recurring Payment", payment.name): 100, ("Customer Order", "ЗВ-D"): 50},
        )


class TestCashGaps(CashForecastCase):
    def make_gap(self):
        """Cash 1000; payments 700 (day 3) and 800 (day 5); a receipt 600 on day 8: a gap on days 5–7 (−500 at the deepest)."""
        self.cash(1000)
        self.plan("ЗВ-A", 3, 700)
        self.plan("ЗВ-B", 5, 800)
        self.plan("ЗВ-C", 8, 600, direction="receipt")

    def test_summary_depth_and_list_of_gaps(self):
        self.make_gap()
        result = report.report_rows(self.filters(days=10))
        summary_items = {x["label"]: x["value"] for x in result[4]}
        self.assertEqual(summary_items["Перший розрив"], add_days(self.today, 5).strftime("%d.%m.%Y"))
        self.assertEqual(summary_items["Найглибший розрив"], -500)
        self.assertEqual(summary_items["Не вистачає"], 500)
        self.assertEqual(summary_items["Розривів за період"], 1)
        # the cells below zero are red
        closing = next(r for r in result[1] if r.get("row_type") == "closing")
        self.assertEqual({v for v in closing["tones"].values()}, {"red"})

    def test_gaps_are_by_days_in_weekly_columns(self):
        self.make_gap()
        result = report.report_rows(self.filters(days=10, periodicity="week"))
        self.assertEqual({x["label"]: x["value"] for x in result[4]}["Перший розрив"], add_days(self.today, 5).strftime("%d.%m.%Y"))

    def test_variant_gaps(self):
        self.make_gap()
        self.plan("ЗВ-D", 12, 2000)
        columns, rows, message, chart, totals = report.report_rows(self.filters(days=15, variant="Касові розриви"))
        self.assertEqual([c["fieldname"] for c in columns][:3], ["label", "date_from", "date_to"])
        self.assertEqual(len(rows), 2)
        first, second = rows
        self.assertEqual((str(first["date_from"]), str(first["date_to"]), first["min_balance"], first["shortfall"]),
                         (str(add_days(self.today, 5)), str(add_days(self.today, 7)), -500, 500))
        self.assertEqual((str(second["date_from"]), second["min_balance"]), (str(add_days(self.today, 12)), -1900))
        self.assertTrue(chart)
        self.assertEqual({x["label"]: x["value"] for x in totals}["Розривів за період"], 2)
        # through the full execute (the structure layer of the report)
        self.assertEqual(len(report.execute(self.filters(days=15, variant="Касові розриви"))[1]), 2)

    def test_no_gap(self):
        self.cash(1000)
        self.plan("ЗВ-E", 2, 100)
        totals = report.report_rows(self.filters(days=5))[4]
        # T-2804: one green card «Розривів немає» with the lowest balance of the period and its date
        self.assertEqual([(x["kind"], x["value"], x["indicator"]) for x in totals], [("no_gap", 900, "Green")])
        self.assertIn("Розривів немає", totals[0]["label"])
        self.assertIn(add_days(self.today, 2).strftime("%d.%m.%Y"), totals[0]["label"])
        self.assertEqual(report.report_rows(self.filters(days=5, variant="Касові розриви"))[1], [])

    def test_overdue_plan_falls_on_the_first_day(self):
        self.cash(100)
        self.plan("ЗВ-O", -3, 500)
        analysis = summary.analysis({self.org}, self.today, add_days(self.today, 5))
        self.assertEqual(str(analysis["first_gap"]["from"]), str(self.today))

    def test_automatic_source_makes_the_gap(self):
        self.cash(1500)
        self.recurring(start_date=add_days(self.today, 4), amount=2000)
        gap = summary.first_gap({self.org}, self.today, add_days(self.today, 10))
        self.assertEqual((str(gap["date"]), gap["shortfall"]), (str(add_days(self.today, 4)), 500))

    def test_account_filter_limits_the_opening(self):
        box = make_cash_box(organization=self.org)
        post_cash_balance(self.org, "cash", box.name, self.uah, 300, kind="receipt")
        self.cash(5000)
        self.assertEqual(self.closing(days=1)[0], 5300)
        self.assertEqual(self.closing(days=1, cash_box=box.name)[0], 300)
        self.assertIn("План не розділено за рахунками", report.report_rows(self.filters(days=1, cash_box=box.name))[2])

    def test_verify_with_automatic_rows(self):
        self.make_gap()
        self.recurring(start_date=add_days(self.today, 1), amount=10)
        result = report.verify(self.filters(days=10))
        failed = [c for c in result["checks"] if not c["ok"]]
        # the cash of the test is posted today, i.e. not before `period_from`: only the opening check differs
        self.assertEqual([c["check"] for c in failed], ["opening_equals_cash_balance"], result)


class TestScenario(CashForecastCase):
    def keys(self, **values):
        return {r["document"]: r["key"] for r in report.plan_items(self.filters(days=10, **values))}

    def test_exclude_and_move_change_the_balance_not_the_documents(self):
        import json

        self.cash(1000)
        self.plan("ЗВ-S1", 3, 700)
        self.plan("ЗВ-S2", 5, 800)
        before = frappe.db.count("Payment Calendar")
        self.assertEqual(self.closing(days=10)[-1], -500)
        keys = self.keys()
        # excluded: the payment is not in the balance
        excluded = json.dumps({"exclude": [keys["ЗВ-S2"]]})
        self.assertEqual(self.closing(days=10, scenario=excluded)[-1], 300)
        self.assertEqual(report.report_rows(self.filters(days=10, scenario=excluded))[4][0]["indicator"], "Green")
        # moved beyond the period: no gap inside it
        moved = json.dumps({"move": {keys["ЗВ-S2"]: str(add_days(self.today, 15))}})
        self.assertEqual(self.closing(days=10, scenario=moved)[-1], 300)
        self.assertEqual(self.closing(days=20, scenario=moved)[-1], -500)
        # moved to an earlier date: the balance of that day changes
        earlier = json.dumps({"move": {keys["ЗВ-S2"]: str(add_days(self.today, 1))}})
        self.assertEqual(self.closing(days=10, scenario=earlier)[1:4], [200, 200, -500])
        # nothing is written; the scenario is seen in the list
        self.assertEqual(frappe.db.count("Payment Calendar"), before)
        items = {r["document"]: r for r in report.plan_items(self.filters(days=10, scenario=moved))}
        self.assertEqual(items["ЗВ-S2"]["moved_to"], str(add_days(self.today, 15)))
        self.assertEqual(items["ЗВ-S1"]["excluded"], 0)
        self.assertEqual(report.report_rows(self.filters(days=10))[1], report.report_rows(self.filters(days=10, scenario=""))[1])

    def test_moving_an_overdue_payment_clears_the_overdue(self):
        import json

        self.cash(100)
        self.plan("ЗВ-S3", -2, 500)
        key = self.keys()["ЗВ-S3"]
        self.assertEqual(self.closing(days=3)[0], -400)
        scenario = json.dumps({"move": {key: str(add_days(self.today, 2))}})
        self.assertEqual(self.closing(days=3, scenario=scenario)[:3], [100, 100, -400])
        rows = report.report_rows(self.filters(days=3, scenario=scenario))[1]
        self.assertFalse(any(r.get("overdue") for r in rows))

    def test_automatic_rows_are_in_the_scenario(self):
        import json

        self.cash(1000)
        self.recurring(start_date=add_days(self.today, 1), amount=3000, periodicity="week")
        keys = [r for r in report.plan_items(self.filters(days=10)) if r["source"] == "recurring"]
        self.assertEqual(len(keys), 2)
        scenario = json.dumps({"exclude": [keys[0]["key"]]})
        self.assertEqual(self.closing(days=10, scenario=scenario)[-1], -2000)
        self.assertEqual(self.closing(days=10)[-1], -5000)

    def test_create_request_for_an_automatic_payment_needs_the_right(self):
        counterparty = make_counterparty().name
        self.recurring(counterparty=counterparty, amount=300)
        item = next(r for r in report.plan_items(self.filters(days=3)) if r["source"] == "recurring")
        with self.as_user(["Касир"]):
            with self.assertRaises(frappe.PermissionError):
                report.create_request(item["key"], None, self.filters(days=3))
        # a row with a planning document opens the document, nothing is created
        self.plan("ЗВ-S4", 1, 10)
        planned = next(r for r in report.plan_items(self.filters(days=3)) if r["document"] == "ЗВ-S4")
        opened = report.create_request(planned["key"], None, self.filters(days=3))
        self.assertEqual((opened["name"], opened["created"]), ("ЗВ-S4", 0))
        # an administrator: the values of a new request of the automatic payment with the date of the scenario
        before = frappe.db.count("Payment Request")
        request = report.create_request(item["key"], str(add_days(self.today, 2)), self.filters(days=3))
        self.assertEqual((request["doctype"], request["name"], request["created"]), ("Payment Request", None, 0))
        self.assertEqual(
            request["values"],
            {"organization": self.org, "counterparty": counterparty, "document_amount": 300, "payment_date": str(add_days(self.today, 2))},
        )
        self.assertEqual(frappe.db.count("Payment Request"), before)


class TestCustomerDelays(CashForecastCase):
    def test_receipts_shift_by_the_average_delay(self):
        counterparty = make_counterparty().name
        self.cash(0)
        self.plan("ПК-1", 2, 1000, direction="receipt", counterparty=counterparty)
        self.assertEqual(self.closing(days=10)[2], 1000)  # off by default
        set_switch("use_customer_delays", 1)
        with patch.object(engine, "customer_delays", return_value={counterparty: 4}):
            self.assertEqual(self.closing(days=10)[2], 0)
            self.assertEqual(self.closing(days=10)[6], 1000)
            item = next(r for r in report.plan_items(self.filters(days=10)) if r["document"] == "ПК-1")
            self.assertEqual(item["payment_date"], add_days(self.today, 2))  # the planned date
            # a row moved by the scenario is not shifted again
            import json

            moved = json.dumps({"move": {item["key"]: str(add_days(self.today, 3))}})
            self.assertEqual(self.closing(days=10, scenario=moved)[3], 1000)

    def test_average_delay_is_weighted_and_limited(self):
        import frappe.utils

        counterparty = make_counterparty().name
        for days, amount in ((10, 100), (30, 300)):
            post_payment_calendar(self.org, f"ПК-H{days}", add_days(self.today, -days), direction="receipt",
                                  amount_currency=amount, counterparty=counterparty, kind="expense")
        # the history: the payments came by Cash Receipt documents `days` after the planned date
        for name in frappe.get_all("Payment Calendar", filters={"counterparty": counterparty}, pluck="name"):
            frappe.db.set_value("Payment Calendar", name, {"registrar_type": "Cash Receipt", "posting_date": self.today})
        delays = engine.customer_delays([counterparty], self.today, 90)
        self.assertEqual(delays[counterparty], 25)  # (10·100 + 30·300) / 400
        self.assertEqual(engine.customer_delays([counterparty], self.today, 20)[counterparty], 20)
        self.assertEqual(engine.customer_delays([counterparty], self.today, 0), {})


class TestWarnings(CashForecastCase):
    def setUp(self):
        super().setUp()
        self.manager = make_user(roles=["Керівник"]).name

    def gap(self):
        self.cash(100)
        self.plan("ЗВ-W", 3, 1000)

    def logs(self, user):
        return frappe.get_all(
            "Notification Log", filters={"for_user": user, "subject": ("like", f"{self.org}%")}, fields=["subject", "email_content", "type"]
        )

    def test_daily_check_creates_one_notification(self):
        self.gap()
        self.assertGreaterEqual(alerts.check_cash_gaps(self.today), 1)
        logs = self.logs(self.manager)
        self.assertEqual(len(logs), 1)
        self.assertIn(add_days(self.today, 3).strftime("%d.%m.%Y"), logs[0].subject)
        self.assertIn("900", logs[0].subject)
        # the same day, the same gap: no repeat
        alerts.check_cash_gaps(self.today)
        self.assertEqual(len(self.logs(self.manager)), 1)

    def test_no_gap_no_notification_and_switch(self):
        self.cash(100)
        alerts.check_cash_gaps(self.today)
        self.assertEqual(self.logs(self.manager), [])
        self.gap()
        set_switch("alert_enabled", 0)
        self.assertEqual(alerts.check_cash_gaps(self.today), 0)
        self.assertEqual(self.logs(self.manager), [])

    def test_horizon(self):
        self.cash(100)
        self.plan("ЗВ-H", 40, 1000)
        alerts.check_cash_gaps(self.today)
        self.assertEqual(self.logs(self.manager), [])
        set_switch("alert_days", 60)
        alerts.check_cash_gaps(self.today)
        self.assertEqual(len(self.logs(self.manager)), 1)

    def test_scheduled_daily(self):
        from beeone_app import hooks

        self.assertIn("beeone_app.money.cash_forecast.alerts.check_cash_gaps", hooks.scheduler_events["daily"])

    def test_widgets_show_the_first_gap(self):
        from beeone_app.company.dashboard import widgets_result
        from beeone_app.desk_widgets import payments
        from beeone_app.company.settings import clear_settings_cache

        self.gap()
        data = payments.payment_plan({"organization": self.org})
        self.assertEqual(data["first_gap"]["date"], str(add_days(self.today, 3)))
        self.assertEqual(data["first_gap"]["shortfall"], 900)
        frappe.db.set_single_value("BeeOne Settings", "plan_payment_in_orders", 1)
        clear_settings_cache()
        end = add_days(self.today, 5)
        with patch("beeone_app.company.dashboard.params.resolve_organizations", return_value=[self.org]), patch.object(
            widgets_result, "period_end", return_value=end
        ):
            widget = widgets_result.compute_cash_gaps({"period": "month"})
        self.assertEqual((widget["first_gap_date"], widget["value"]), (add_days(self.today, 3), 1))
        self.assertEqual(widget["max_gap"], Decimal("900"))
        self.assertIn(frappe.utils.formatdate(add_days(self.today, 3)), widget["caption"])


class TestDocsAndDoctypes(BeeOneTestCase):
    def test_docs_state_the_new_decision(self):
        import os

        base = os.path.join(frappe.get_app_path("beeone_app"), "..", "docs", "гроші")
        report_doc = open(os.path.join(base, "звіт-платіжний-календар.md"), encoding="utf-8").read()
        register_doc = open(os.path.join(base, "регістр-платіжний-календар.md"), encoding="utf-8").read()
        recurring_doc = open(os.path.join(base, "регулярний-платіж.md"), encoding="utf-8").read()
        for text in ("Касові розриви", "Сценарії «що як»", "Без подвоєння", "T-2789"):
            self.assertIn(text, report_doc)
        self.assertNotIn("кредити та регулярні платежі без документа планування в календар не потрапляють; їх вводять", report_doc)
        self.assertIn("не пишуться в цей регістр", register_doc)
        self.assertIn("Recurring Payment", recurring_doc)

    def test_settings_defaults_and_validation(self):
        settings = get_settings()
        self.assertEqual((settings.use_salary, settings.use_recurring, settings.use_customer_delays), (1, 1, 0))
        doc = frappe.get_doc("Cash Forecast Settings")
        doc.salary_day = 40
        with self.assertRaises(frappe.ValidationError):
            doc.save(ignore_permissions=True)
