# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2762: the widgets of the manager desktop — the data sources against the reports they stand for.

Every case posts its own movements for a fresh organization and asks the widget with the option «Організація»: the
figures must be the ones the report shows for the same filters (Валовий прибуток, План-факт доходів і витрат,
Платіжний календар, Дебіторка за термінами); without data a widget is empty (no made-up figure).
"""

from datetime import timedelta

import frappe
from frappe.beeone import shell
from frappe.utils import add_days, flt, get_datetime, get_first_day, getdate, nowdate

from beeone_app.desk_widgets import budget, debts, payments, sales
from beeone_app.tests.base import BeeOneTestCase

TYPES = ("sales_kpi", "sales_dynamics", "sales_by_line", "gross_margin", "budget", "payment_plan", "debts")


def _moment(day):
    from frappe.beeone.registers.posting import Moment

    day = getdate(day)
    return Moment(day, timedelta(0), get_datetime(day), "")


def _sale(organization, amount, cost, business_line=None, day=None):
    from beeone_app.tests.factories.inventory import put_record
    from beeone_app.tests.factories.products import make_item
    from beeone_app.tests.factories.sales import make_sales_shipment

    shipment = make_sales_shipment(organization=organization)
    row = {"organization": organization, "sales_document_type": "Sales Shipment", "sales_document": shipment.name,
           "counterparty": shipment.get("counterparty"), "currency": shipment.get("currency"), "item": make_item().name,
           "qty": 1, "amount": amount, "cost": cost, "business_line": business_line}
    return put_record("Sales Register", "receipt", moment=_moment(day or nowdate()), **row)


def _organization():
    from beeone_app.tests.factories.company import make_organization

    return make_organization().name


class TestT2762DeskWidgets(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.org = _organization()
        self.today = getdate(nowdate())

    # ------------------------------------------------------------------ catalog

    def test_add_widget_offers_the_seven_types_with_their_options(self):
        catalog = shell.widget_catalog("Administrator")
        types = {t["type"]: t for t in catalog["types"]}
        for name in TYPES:
            with self.subTest(type=name):
                self.assertIn(f"beeone_app.{name}", types)
                self.assertFalse(types[f"beeone_app.{name}"]["denied"])
                self.assertEqual(types[f"beeone_app.{name}"]["render"], f"beeone.desk_widgets.{name}")
        options = {o["name"]: o for o in types["beeone_app.sales_kpi"]["options"]}
        self.assertEqual([c[0] for c in options["period"]["choices"]], ["month", "day"])
        self.assertEqual(options["business_line"]["choices"][0][0], "")  # «усі напрями»
        self.assertIn(self.org, [c[0] for c in options["organization"]["choices"]])
        self.assertEqual([o["name"] for o in types["beeone_app.payment_plan"]["options"]], ["organization"])
        self.assertIn("xl", types["beeone_app.budget"]["sizes"])

    def test_layout_keeps_the_options_and_the_full_panel_of_an_app_type(self):
        layout = shell.clean_layout({"widgets": [
            {"id": "a", "type": "beeone_app.budget", "size": "xl", "options": {"period": "year", "business_line": "X", "bad key": 1}},
            {"id": "b", "type": "beeone.count", "size": "xl", "source": "s"},
        ]})
        self.assertEqual(layout["widgets"][0]["size"], "xl")
        self.assertEqual(layout["widgets"][0]["options"], {"period": "year", "business_line": "X"})
        self.assertEqual(layout["widgets"][1]["size"], "s")  # a core type other than the chart has no full panel

    def test_shell_passes_only_declared_choices(self):
        _sale(self.org, 1000, 600)
        result = shell.widget_data([{"id": "m", "type": "beeone_app.gross_margin",
                                     "options": {"organization": self.org, "period": "decade", "business_line": "no such line"}}])
        data = result["m"]
        self.assertEqual(data["period"], "month")  # an unknown period falls back to the default
        self.assertEqual(data["revenue"], 1000)  # an unknown business line falls back to «all»
        self.assertEqual(data["margin"], 40.0)

    # ------------------------------------------------------------------ sales

    def _report_total(self, **filters):
        """The total of the rows the report «Валовий прибуток» shows (its default grouping, `get_data`)."""
        from beeone_app.sales.report.gross_profit_report import gross_profit_report, metrics

        start, end = filters.pop("start"), filters.pop("end")
        rows = gross_profit_report.get_data(frappe._dict(date_from=str(start), date_to=str(end), organization=self.org, **filters))
        total = metrics.group_total(rows)
        total["margin_percent"] = round(total["margin_percent"], 1) if total["margin_percent"] is not None else None
        return total

    def test_sales_widgets_equal_the_gross_profit_report(self):
        from beeone_app.tests.factories.finance import make_business_line

        line_a, line_b = make_business_line().name, make_business_line().name
        _sale(self.org, 1000, 600, line_a)
        _sale(self.org, 500, 450, line_b)
        first = get_first_day(self.today)
        if first != self.today:
            _sale(self.org, 300, 100, line_a, day=first)
        month, day = (first, self.today), (self.today, self.today)

        kpi = sales.kpi({"organization": self.org, "period": "month"})
        for period, (start, end) in (("month", month), ("day", day)):
            total = self._report_total(start=start, end=end)
            with self.subTest(period=period):
                self.assertAlmostEqual(kpi[period]["revenue"], flt(total["revenue"], 2))
                self.assertAlmostEqual(kpi[period]["gross_profit"], flt(total["gross_profit"], 2))
        self.assertEqual(kpi["open"]["report"], "Gross Profit Report")
        self.assertEqual(kpi["open"]["filters"]["organization"], self.org)

        # the filter «напрям діяльності»
        only_a = sales.kpi({"organization": self.org, "business_line": line_a})
        total_a = self._report_total(start=first, end=self.today, business_line=line_a)
        self.assertAlmostEqual(only_a["month"]["revenue"], flt(total_a["revenue"], 2))
        self.assertEqual(only_a["open"]["filters"]["business_line"], line_a)

        margin = sales.margin({"organization": self.org, "period": "day"})
        self.assertEqual(margin["margin"], self._report_total(start=self.today, end=self.today)["margin_percent"])
        self.assertEqual(margin["margin"], 30.0)  # (1500 − 1050) / 1500

        lines = sales.by_business_line({"organization": self.org, "period": "month"})
        self.assertAlmostEqual(lines["total"], flt(self._report_total(start=first, end=self.today)["revenue"], 2))
        part_a = next(p for p in lines["parts"] if p["key"] == line_a)
        self.assertAlmostEqual(part_a["value"], 1000 + (300 if first != self.today else 0))
        self.assertAlmostEqual(sum(p["share"] for p in lines["parts"]), 100, places=0)

        dynamics = sales.dynamics({"organization": self.org, "period": "month"})
        self.assertEqual(dynamics["days"][0], str(first))
        self.assertAlmostEqual(dynamics["revenue"][dynamics["days"].index(str(self.today))], 1500)
        self.assertAlmostEqual(dynamics["profit"][dynamics["days"].index(str(self.today))], 450)
        self.assertEqual(dynamics["stats"]["max"], {"value": 1500, "date": str(self.today)})
        self.assertAlmostEqual(dynamics["stats"]["revenue"], lines["total"])
        last30 = sales.dynamics({"organization": self.org, "period": "day"})
        self.assertEqual(len(last30["days"]), 30)
        self.assertEqual(last30["days"][-1], str(self.today))

    def test_sales_widgets_without_sales_are_empty(self):
        for fn in (sales.kpi, sales.dynamics, sales.by_business_line, sales.margin):
            with self.subTest(widget=fn.__name__):
                self.assertTrue(fn({"organization": self.org, "period": "month"}).get("empty"))

    def test_sales_widgets_need_the_right_to_see_the_cost(self):
        with self.as_user(["Менеджер з продажу"]):
            result = shell.widget_data([{"id": "k", "type": "beeone_app.sales_kpi", "options": {}}])
        self.assertEqual(result["k"], {"denied": 1})

    # ------------------------------------------------------------------ budget

    def _scenario(self):
        frappe.db.sql("""update "tabPlanning Scenario" set is_default = 0""")
        return frappe.get_doc({"doctype": "Planning Scenario", "code": frappe.generate_hash(length=6), "title": "T-2762",
                               "periodicity": "month", "is_default": 1, "is_active": 1}).insert(ignore_permissions=True).name

    def _plan(self, scenario, kind, item_type, item, direction, amount, business_line=None):
        from beeone_app.tests.factories.inventory import put_record

        first = get_first_day(self.today)
        put_record("Budget Register", "receipt", moment=_moment(first), organization=self.org, scenario=scenario,
                   budget_kind=kind, plan_period=first, direction=direction, business_line=business_line,
                   item_type=item_type, item=item, amount=amount)

    def test_budget_equals_the_plan_actual_report(self):
        from beeone_app.budgeting.report.budget_vs_actual_pnl import budget_vs_actual_pnl
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_entry, make_income_expense_item
        from beeone_app.tests.factories.money import make_cash_flow_item, post_cash_balance
        from beeone_app.tests.factories.company import make_cash_box, make_currency

        self.assertTrue(budget.budget({"organization": self.org}).get("empty"))  # no plan: the empty state
        scenario = self._scenario()
        self.assertTrue(budget.budget({"organization": self.org}).get("empty"))
        line = make_business_line().name
        income = make_income_expense_item(item_kind="income").name
        rent = make_income_expense_item(item_kind="expense", expense_class="indirect").name
        ads = make_income_expense_item(item_kind="expense", expense_class="indirect").name
        self._plan(scenario, "income_expense", "Income Expense Item", income, "income", 1200, line)
        self._plan(scenario, "income_expense", "Income Expense Item", rent, "expense", 450, line)
        self._plan(scenario, "income_expense", "Income Expense Item", ads, "expense", 150, line)
        make_income_expense_entry(organization=self.org, business_line=line, income_expense_item=income, income=1140, date=self.today)
        make_income_expense_entry(organization=self.org, business_line=line, income_expense_item=rent, expense=450, date=self.today)
        make_income_expense_entry(organization=self.org, business_line=line, income_expense_item=ads, expense=175, date=self.today)
        # taxes: a sub-item of «Податки», planned in the cash flow budget, paid from the cash box
        taxes_root = frappe.db.get_value("Cash Flow Item", {"predefined_id": "taxes"}, "name")
        frappe.db.set_value("Cash Flow Item", taxes_root, "is_group", 1)  # the client keeps ПДВ, ПДФО … under «Податки»
        vat = make_cash_flow_item(parent_item=taxes_root, direction="payment").name
        self._plan(scenario, "cash_flow", "Cash Flow Item", vat, "payment", 100)
        box = make_cash_box(organization=self.org).name
        post_cash_balance(self.org, "cash", box, make_currency("UAH").name, 110, kind="expense", date=self.today, cash_flow_item=vat)

        data = budget.budget({"organization": self.org, "period": "month"})
        self.assertFalse(data.get("empty"))
        self.assertEqual(data["income"], {"plan": 1200, "fact": 1140, "percent": 95.0, "tone": "warn"})
        self.assertEqual(data["expense"], {"plan": 600, "fact": 625, "percent": 104.2, "tone": "bad"})
        self.assertEqual(data["result"]["plan"], 600)
        self.assertEqual(data["result"]["fact"], 515)

        # the same figures as the report «План-факт доходів і витрат» for the same filters
        start, end = get_first_day(self.today), frappe.utils.get_last_day(self.today)
        result = budget_vs_actual_pnl.execute({"period_from": str(start), "period_to": str(end), "scenario": scenario,
                                               "organization": self.org, "fact_basis": "accrual",
                                               "periodicity": "scenario_step", "deviation_view": "both"})
        rows = {r.get("item"): r for r in result[1] if isinstance(r, dict) and r.get("item")}
        for item in (income, rent, ads):
            self.assertIn(item, rows)
        self.assertAlmostEqual(data["income"]["plan"], rows[income]["plan"])
        self.assertAlmostEqual(data["income"]["fact"], rows[income]["actual"])
        self.assertAlmostEqual(data["expense"]["plan"], rows[rent]["plan"] + rows[ads]["plan"])
        self.assertAlmostEqual(data["expense"]["fact"], rows[rent]["actual"] + rows[ads]["actual"])

        self.assertEqual([(r["label"], r["plan"], r["fact"]) for r in data["lines"]],
                         [(frappe.db.get_value("Business Line", line, "title"), 1200, 1140)])
        self.assertEqual(data["deviations"][0]["item"], ads)
        self.assertEqual(data["deviations"][0]["deviation"], 25)
        self.assertEqual(data["taxes"]["plan"], 100)
        self.assertEqual(data["taxes"]["fact"], 110)
        self.assertEqual(data["taxes"]["deviation"], 10)
        self.assertEqual(data["open"]["report"], "Budget vs Actual P&L")
        self.assertEqual(data["open"]["filters"]["scenario"], scenario)

        # the filter «напрям діяльності»: another line has no plan
        self.assertTrue(budget.budget({"organization": self.org, "business_line": make_business_line().name}).get("empty"))

    # ------------------------------------------------------------------ payment plan

    def test_payment_plan_equals_the_payment_calendar_report(self):
        from beeone_app.money.report.payment_calendar_report import payment_calendar_report
        from beeone_app.tests.factories.company import make_cash_box, make_currency
        from beeone_app.tests.factories.money import post_cash_balance, post_payment_calendar

        self.assertTrue(payments.payment_plan({"organization": self.org}).get("empty"))
        uah = make_currency("UAH").name
        post_cash_balance(self.org, "cash", make_cash_box(organization=self.org).name, uah, 200, kind="receipt")
        tomorrow, after = add_days(self.today, 1), add_days(self.today, 2)
        post_payment_calendar(self.org, "PLAN-T2762-1", self.today, direction="payment", amount_currency=100)
        post_payment_calendar(self.org, "PLAN-T2762-2", tomorrow, direction="payment", amount_currency=300)
        post_payment_calendar(self.org, "PLAN-T2762-3", after, direction="receipt", amount_currency=50)
        # a plan of today paid in full
        post_payment_calendar(self.org, "PLAN-T2762-4", self.today, direction="payment", amount_currency=70)
        post_payment_calendar(self.org, "PLAN-T2762-4", self.today, direction="payment", amount_currency=70, kind="expense")

        data = payments.payment_plan({"organization": self.org})
        self.assertEqual(data["forecast"][:3], [100, -200, -150])
        self.assertEqual(data["planned"], 400)
        self.assertEqual(data["receipts"], 50)
        self.assertEqual(data["gap"], 200)
        statuses = {r["document"]: (r["date"], r["status"], r["amount"]) for r in data["calendar"]}
        self.assertEqual(statuses["PLAN-T2762-1"], (str(self.today), "due", 100))
        self.assertEqual(statuses["PLAN-T2762-2"], (str(tomorrow), "planned", 300))
        self.assertEqual(statuses["PLAN-T2762-4"], (str(self.today), "paid", 70))
        self.assertNotIn("PLAN-T2762-3", statuses)  # the calendar lists the payments

        columns, rows = payment_calendar_report.report_rows(
            {"period_from": str(self.today), "period_to": str(add_days(self.today, 6)), "organization": self.org,
             "currency": uah, "periodicity": "day", "include_overdue": 1}
        )[:2]
        closing = next(r for r in rows if r.get("row_type") == "closing")
        self.assertEqual(data["forecast"], [flt(closing[c["fieldname"]], 2) for c in columns[1:]])
        self.assertEqual(data["open"]["report"], "Payment Calendar Report")

    # ------------------------------------------------------------------ receivables and payables

    def test_debts_equal_the_receivables_aging_report(self):
        from beeone_app.settlements.report.receivables_aging import receivables_aging
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
        from beeone_app.tests.factories.finance import make_business_line
        from beeone_app.tests.factories.sales import make_sales_shipment
        from beeone_app.tests.factories.settlements import make_customer_settlements_row, make_supplier_settlements_row

        self.assertTrue(debts.debts({"organization": self.org}).get("empty"))
        employee = frappe.get_all("Employee", pluck="name", limit=1)
        customer = make_counterparty(responsible=employee[0] if employee else None).name
        late = make_counterparty_contract(counterparty=customer, organization=self.org, payment_term_days=0).name
        later = make_counterparty_contract(counterparty=customer, organization=self.org, payment_term_days=30).name
        line = make_business_line().name
        shipment = make_sales_shipment(organization=self.org)
        frappe.db.set_value("Sales Shipment", shipment.name, "business_line", line)
        ten_days_ago = add_days(self.today, -10)
        make_customer_settlements_row(customer, late, 1000, settlement_document=("Sales Shipment", shipment.name), posting_date=ten_days_ago)
        make_customer_settlements_row(customer, late, 400, direction="expense", posting_date=add_days(self.today, -5))
        make_customer_settlements_row(customer, later, 700, posting_date=ten_days_ago)

        supplier = make_counterparty(is_supplier=1).name
        soon = make_counterparty_contract(counterparty=supplier, organization=self.org, contract_kind="with_supplier", payment_term_days=12).name
        overdue = make_counterparty_contract(counterparty=supplier, organization=self.org, contract_kind="with_supplier", payment_term_days=0).name
        far = make_counterparty_contract(counterparty=supplier, organization=self.org, contract_kind="with_supplier", payment_term_days=40).name
        make_supplier_settlements_row(supplier, soon, 300, posting_date=ten_days_ago)
        make_supplier_settlements_row(supplier, overdue, 200, posting_date=ten_days_ago)
        make_supplier_settlements_row(supplier, far, 500, posting_date=ten_days_ago)

        data = debts.debts({"organization": self.org})
        rc = data["receivables"]
        self.assertEqual((rc["total"], rc["overdue"]), (1300, 600))
        aging = receivables_aging.execute({"as_of_date": str(self.today), "organization": self.org, "intervals": "0,30,60,90",
                                           "aging_basis": "Due Date", "amount_in": "Accounting Currency"})
        rows = [r for r in aging[1] if isinstance(r, dict) and r.get("contract")]
        self.assertAlmostEqual(rc["total"], sum(flt(r["total"]) for r in rows))
        self.assertAlmostEqual(rc["overdue"], sum(flt(r["total"]) - flt(r["not_due"]) for r in rows))
        self.assertEqual({p["key"]: p["value"] for p in rc["by_line"]}, {line: 600, "": 700})
        self.assertEqual(sum(m["total"] for m in rc["managers"]), 1300)
        self.assertEqual(sum(m["overdue"] for m in rc["managers"]), 600)
        self.assertEqual(data["payables"], {**data["payables"], "total": 1000, "soon": 300, "later": 500, "overdue": 200})
        self.assertEqual(data["open"]["report"], "Receivables Aging")

        only_line = debts.debts({"organization": self.org, "business_line": line})
        self.assertEqual((only_line["receivables"]["total"], only_line["receivables"]["overdue"]), (600, 600))
