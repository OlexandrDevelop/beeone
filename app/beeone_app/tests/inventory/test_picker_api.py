"""«Підбір товарів» (inventory/picker_api.py, docs/склад/підбір-запасів.md «Вікно підбору»): the rows of a group and of
a search with the balances, the price of a last-purchase price type with the group markup, the details, the transfer."""

import json

import frappe

from beeone_app.inventory import picker_api
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.company import make_business_unit, make_currency, make_organization
from beeone_app.tests.factories.inventory import put_bin_stock, put_stock
from beeone_app.tests.factories.pricing import make_counterparty_item_price, make_price_type
from beeone_app.tests.factories.products import make_item


class TestPickerApi(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name
        self.wh = make_business_unit(unit_type="warehouse").name
        self.tag = make_tag(8)
        self.group = make_item(is_group=1, item_name=f"Picker group {self.tag}").name
        self.item = make_item(parent_item=self.group, item_name=f"Picker plaster {self.tag} MP-75").name
        self.other = make_item(parent_item=self.group, item_name=f"Picker putty {self.tag}").name
        make_counterparty_item_price(item=self.item, price=200, period="2026-06-01 10:00:00")
        self.vip = make_price_type(is_dynamic=1, base_source="last_purchase", rounding_method="step_0_01", amount_includes_vat=0,
                                   group_markups=[{"item": self.group, "markup_percent": 10}]).name
        put_bin_stock(self.org, self.wh, self.item, 7)
        put_stock(self.org, self.wh, self.item, 7, amount=1260)
        self.params = {"caller_doctype": "Customer Order", "warehouse": self.wh, "organization": self.org,
                       "date": frappe.utils.nowdate(), "price_type": self.vip}

    def rows(self, **values):
        return {r["item"]: r for r in picker_api.rows(json.dumps({**self.params, **values}))["rows"]}

    def test_group_rows_have_balances_and_marked_up_price(self):
        rows = self.rows(item_group=self.group)
        self.assertEqual(set(rows), {self.item, self.other})
        row = rows[self.item]
        self.assertEqual(row["free"], 7)
        self.assertEqual(row["buy"], 200)
        self.assertEqual(row["markup"], 10)
        self.assertEqual(row["price"], 220)
        self.assertEqual(row["cost"], 180)
        self.assertIsNone(rows[self.other]["price"])

    def test_search_every_word_and_stock_filter(self):
        self.assertEqual(set(self.rows(search=f"plaster {self.tag} 75")), {self.item})
        self.assertEqual(set(self.rows(item_group=self.group, filter="stock")), {self.item})

    def test_context_and_detail(self):
        order = {"doctype": "Customer Order", "organization": self.org, "price_type": self.vip, "posting_date": "2026-06-15"}
        ctx = picker_api.context("Customer Order", json.dumps(order))
        self.assertEqual(ctx["params"]["price_type"], self.vip)
        self.assertIn(self.group, {g.name for g in ctx["groups"]})
        self.assertEqual(ctx["markups"][self.vip][self.group], 10)
        detail = picker_api.detail(self.item, json.dumps(self.params))
        self.assertEqual(sum(w["qty"] for w in detail["warehouses"]), 7)
        self.assertIn(220, [p["price"] for p in detail["prices"]])

    def test_transfer_adds_rows_with_the_price(self):
        order = {"doctype": "Customer Order", "operation_kind": "sale", "organization": self.org, "posting_date": "2026-06-15",
                 "currency": make_currency("UAH").name, "exchange_rate": 1, "exchange_multiplicity": 1,
                 "price_type": self.vip, "vat_taxation": "taxable", "inventory": []}
        result = picker_api.transfer(
            "Customer Order", json.dumps(order),
            json.dumps([{"item": self.item, "qty": 3, "price": 220}]), json.dumps(self.params),
        )
        self.assertEqual(result["errors"], [])
        lines = [r for r in result["doc"]["inventory"] if r["item"] == self.item]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["qty"], 3)
        self.assertEqual(lines[0]["price"], 220)
