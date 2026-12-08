"""Regression: derive profit before sorting the populated Gross Profit Report.

Source: docs/продажі/звіт-валовий-прибуток.md, Групування, Колонки, Розшифровка.
"""

import frappe
from frappe.utils import nowdate

from beeone_app.sales.report.gross_profit_report import compose, drilldown
from beeone_app.sales.report.sales_report import sales_report
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.products import make_item
from beeone_app.tests.factories.sales import make_sales_register_row, make_sales_shipment


class TestT2777GrossProfitCompose(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.org = make_organization().name
        self.filters = {"organization": self.org, "date_from": nowdate(), "date_to": nowdate()}
        shipment = make_sales_shipment(organization=self.org)
        self.items = [make_item().name for _ in range(4)]
        # Revenue order differs from profit order; include zero and negative profit.
        for item, amount, cost in zip(self.items, (1000, 500, 300, 100), (900, 200, 300, 150)):
            make_sales_register_row(shipment, item, 1, amount, cost=cost)

    def test_populated_default_tree_sorts_derived_profit_and_keeps_totals(self):
        report = compose.compose(self.filters, columns_by="month")
        parent, *children = report["rows"]
        self.assertIsNone(parent["parent"])
        self.assertEqual([r["drill"]["filters"]["item"] for r in children],
                         [self.items[i] for i in (1, 0, 2, 3)])
        self.assertEqual([r["values"]["gross_profit"] for r in children], [300, 100, 0, -50])
        self.assertTrue(all(r["parent"] == parent["id"] for r in children))
        self.assertEqual(report["total"]["revenue"], 1900)
        self.assertEqual(report["total"]["cost"], 1550)
        self.assertEqual(report["total"]["gross_profit"], 350)
        month = nowdate()[:7]
        for row in report["rows"]:
            self.assertEqual(row["values"]["gross_profit"], row["values"]["revenue"] - row["values"]["cost"])
            self.assertEqual(row["months"][month], row["values"])
        self.assertEqual(report["total_months"][month], report["total"])

    def test_revenue_drilldown_and_export_use_populated_report(self):
        row = compose.compose(self.filters, ["item"])["rows"][0]
        route = drilldown.drilldown(row, "revenue", self.filters)
        self.assertEqual(route[:2], ["Report", "Sales Report"])
        self.assertEqual(route[2], {**self.filters, "item": self.items[1]})
        data = sales_report.execute(route[2])[1]
        total = next(r for r in data if r.get("kind") == "total")
        self.assertEqual(total["amount"], 500)
        checks = drilldown.run_selfcheck(self.filters)["checks"]
        self.assertTrue(all(check["ok"] for check in checks), checks)
        self.assertEqual(checks[0]["left"], 1900)
        self.assertEqual(checks[0]["right"], 1900)
        table = drilldown.table_model(self.filters)
        self.assertEqual(table["rows"][-1]["cells"]["gross_profit"], 350)
