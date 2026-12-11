# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2804: the report «Платіжний календар» readable at a glance — the balance rows on top (as in 1C), the lowest balance
of the days of a period, the tree open to the cash flow item, the compact chart by days with the gap below zero, the
recovery after the gap over the table, the legend of the orange overdue rows.

Source: docs/гроші/звіт-платіжний-календар.md («Групування», «Колонки (показники)», «Касові розриви», «Оформлення»).
"""

import os

import frappe
from frappe.utils import add_days, flt, getdate

from beeone_app.money.report.payment_calendar_report import payment_calendar_report as report
from beeone_app.tests.money.test_t2789_cash_forecast import CashForecastCase

TOP = ["opening", "receipt_plan", "payment_plan", "closing", "minimum"]


def top_metrics(rows):
    return [row.get("metric") for row in rows if not row.get("indent") and row.get("metric")]


def week_of(columns, day):
    """The fieldname of the weekly column with `day` (the columns are «p_<Monday>»)."""
    monday = add_days(day, -getdate(day).weekday())
    fieldname = "p_" + getdate(monday).strftime("%Y%m%d")
    names = [c["fieldname"] for c in columns]
    return fieldname if fieldname in names else names[1]


class TestT2804Rows(CashForecastCase):
    def week_gap(self):
        """Cash 1000; a payment 1500 on Tuesday, a receipt 1600 on Thursday of the same week: the week ends above zero
        (1100), its lowest day is −500. Returns the Tuesday."""
        monday = add_days(self.today, 7 - self.today.weekday())
        self.cash(1000)
        self.plan("ЗВ-T2804-OUT", (add_days(monday, 1) - self.today).days, 1500)
        self.plan("ЗВ-T2804-IN", (add_days(monday, 3) - self.today).days, 1600, direction="receipt")
        return add_days(monday, 1)

    def test_balance_rows_on_top_in_the_order_of_1c(self):
        self.cash(1000)
        self.plan("ЗВ-T2804-A", 2, 300)
        self.plan("ЗВ-T2804-B", 3, 200, direction="receipt")
        rows = report.report_rows(self.filters(days=5, exclude_auto=1))[1]
        self.assertEqual(rows[0]["metric"], "opening")
        self.assertEqual(rows[0]["label"], "Залишок на початок")
        self.assertEqual(top_metrics(rows), TOP)
        self.assertEqual(list(report.METRICS), TOP)
        labels = {row["metric"]: row["label"] for row in rows if row.get("metric")}
        self.assertEqual(
            [labels[m] for m in TOP],
            ["Залишок на початок", "Надходження", "Витрати", "Залишок на кінець", "Мінімальний залишок у періоді"],
        )
        # the plan rows are under their group: receipts under «Надходження», payments under «Витрати»
        index = {row.get("metric"): i for i, row in enumerate(rows) if row.get("metric")}
        receipts = rows[index["receipt_plan"] + 1 : index["payment_plan"]]
        payments = rows[index["payment_plan"] + 1 : index["closing"]]
        self.assertTrue(receipts and all(r["indent"] >= 1 and r["direction"] == "receipt" for r in receipts), receipts)
        self.assertTrue(payments and all(r["indent"] >= 1 and r["direction"] == "payment" for r in payments), payments)
        # the balance rows are totals (bold, filled)
        self.assertTrue(all(rows[index[m]].get("is_total_row") for m in ("opening", "closing", "minimum")))

    def test_default_tree_is_item_counterparty_document_under_the_groups(self):
        self.cash(1000)
        self.plan("ЗВ-T2804-C", 2, 300)
        rows = report.report_rows(self.filters(days=5, exclude_auto=1))[1]
        payments = [r for r in rows if r.get("direction") == "payment" and r.get("indent")]
        self.assertEqual([(r["indent"], r["row_type"]) for r in payments], [(1, "item"), (2, "counterparty"), (3, "document")])

    def test_minimum_is_below_zero_in_a_week_that_ends_above_zero(self):
        tuesday = self.week_gap()
        columns, rows, _message, chart, summary = report.report_rows(
            self.filters(days=20, periodicity="week", exclude_auto=1)
        )
        week = week_of(columns, tuesday)
        closing = next(r for r in rows if r.get("metric") == "closing")
        minimum = next(r for r in rows if r.get("metric") == "minimum")
        self.assertEqual(flt(closing[week], 2), 1100)
        self.assertEqual(flt(minimum[week], 2), -500)
        self.assertEqual(minimum["tones"][week], "red")
        self.assertNotIn(week, closing.get("tones") or {})
        # the chart is by days: the Tuesday is a point of its own and it is below zero
        dates = chart["pcr_chart"]["dates"]
        self.assertEqual(len(dates), 21)
        self.assertEqual(chart["pcr_chart"]["balances"][dates.index(str(tuesday))], -500)
        self.assertEqual(len(chart["data"]["labels"]), 21)
        self.assertLessEqual(chart["height"], 220)
        marks = {m["kind"]: m for m in chart["pcr_chart"]["marks"]}
        self.assertEqual((marks["first"]["date"], marks["first"]["balance"]), (str(tuesday), -500))
        self.assertEqual(marks["deepest"]["balance"], -500)
        # the cards: the recovery on Thursday by the receipt 1600
        cards = {card["kind"]: card for card in summary}
        self.assertEqual(cards["first_gap"]["value"], tuesday.strftime("%d.%m.%Y"))
        self.assertIn(add_days(tuesday, 2).strftime("%d.%m.%Y"), cards["recovery"]["label"])
        self.assertEqual(cards["recovery"]["value"], 1600)
        self.assertEqual(cards["recovery"]["indicator"], "Green")

    def test_gap_to_the_end_has_no_recovery(self):
        self.cash(100)
        self.plan("ЗВ-T2804-D", 2, 500)
        summary = report.report_rows(self.filters(days=5, exclude_auto=1))[4]
        recovery = next(card for card in summary if card["kind"] == "recovery")
        self.assertEqual(recovery["indicator"], "Red")
        self.assertIn(add_days(self.today, 5).strftime("%d.%m.%Y"), recovery["value"])

    def test_overdue_is_orange_with_a_legend_and_its_sum(self):
        self.cash(1000)
        self.plan("ЗВ-T2804-OLD", -4, 300)
        columns, rows, message = report.report_rows(self.filters(days=5, exclude_auto=1))[:3]
        first = columns[1]["fieldname"]
        document = next(r for r in rows if r.get("row_type") == "document")
        self.assertEqual((document["tones"]["label"], document["tones"][first]), ("orange", "orange"))
        self.assertEqual(document["overdue_amount"], 300)
        # the groups over it show the overdue too (the tree is open to the item by default)
        item = next(r for r in rows if r.get("row_type") == "item")
        self.assertEqual(item["overdue_amount"], 300)
        self.assertIn("Помаранчевим", message)

    def test_verify_and_drilldown_keep_working(self):
        self.cash(1000)
        self.plan("ЗВ-T2804-E", 2, 300)
        filters = self.filters(days=5, exclude_auto=1)
        result = report.verify(filters)
        failed = [c["check"] for c in result["checks"] if not c["ok"]]
        self.assertTrue(set(failed) <= {"opening_equals_cash_balance"}, result)
        self.assertEqual(report.drilldown({"metric": "minimum"}, None, filters), [])
        documents = report.drilldown({"metric": "payment_plan"}, None, filters)
        self.assertEqual([d["name"] for d in documents], ["ЗВ-T2804-E"])

    def test_label_column_is_wide_and_the_chart_compact(self):
        columns = report.get_columns({"periodicity": "week"}, report._periods(frappe._dict(
            period_from=str(self.today), period_to=str(add_days(self.today, 30)), periodicity="week")))
        self.assertGreaterEqual(columns[0]["width"], 420)
        script = open(
            os.path.join(os.path.dirname(report.__file__), "payment_calendar_report.js"), encoding="utf-8"
        ).read()
        self.assertIn("initial_depth: 1", script)
        self.assertIn("0.25", script)

    def test_docs(self):
        base = os.path.join(frappe.get_app_path("beeone_app"), "..", "docs", "гроші")
        text = open(os.path.join(base, "звіт-платіжний-календар.md"), encoding="utf-8").read()
        for phrase in ("Мінімальний залишок у періоді", "Залишок на початок", "по днях", "T-2804", "до статті"):
            self.assertIn(phrase, text)

