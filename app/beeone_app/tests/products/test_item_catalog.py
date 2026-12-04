# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Номенклатура» (products/page/item_catalog): the tree counts items of the subgroups, the list has no groups and no
disabled items, the operative balance and the stock accounts come side by side with the flag of their difference."""

import frappe

from beeone_app.products.page.item_catalog import item_catalog as ic
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_business_unit, make_organization
from beeone_app.tests.factories.inventory import put_record
from beeone_app.tests.factories.ledger import make_ledger_entry
from beeone_app.tests.factories.products import make_item

DATE = "2026-06-30"


class TestItemCatalog(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.group = make_item(is_group=1, item_type="stock").name
        self.sub = make_item(is_group=1, parent_item=self.group).name
        self.a = make_item(parent_item=self.sub).name
        self.b = make_item(parent_item=self.group).name
        self.off = make_item(parent_item=self.group, disabled=1).name
        self.organization = make_organization().name
        self.warehouse = make_business_unit(unit_type="warehouse").name
        put_record(
            "Stock In Warehouses", "receipt",
            organization=self.organization, warehouse=self.warehouse, item=self.a, qty=5, bin="",
        )
        make_ledger_entry(
            account_dr="281", account_cr="631", amount=400, organization=self.organization, posting_date="2026-06-01",
            subconto_dr_1=self.a, subconto_dr_kind_1="item", subconto_dr_doctype_1="Item",
            subconto_dr_2=self.warehouse, subconto_dr_kind_2="warehouse", subconto_dr_doctype_2="Business Unit",
            qty_dr=4,
        )

    def rows(self, **params):
        return {r["name"]: r for r in ic.get_rows({"group": self.group, "date": frappe.utils.today(), **params})["rows"]}

    def test_tree_counts_the_items_of_the_subgroups(self):
        groups = {g["name"]: g for g in ic.tree()["groups"]}
        self.assertEqual(groups[self.group]["count"], 2)
        self.assertEqual(groups[self.sub]["count"], 1)
        self.assertEqual(groups[self.sub]["parent"], self.group)

    def test_rows_of_the_group_without_groups_and_disabled(self):
        self.assertEqual(set(self.rows()), {self.a, self.b})
        self.assertEqual(set(self.rows(show_disabled=1)), {self.a, self.b, self.off})

    def test_operative_and_accounting_balance_with_the_difference(self):
        a = self.rows()[self.a]
        self.assertEqual((a["total"], a["free"], a["reserve"]), (5, 5, 0))
        self.assertEqual((a["acc_qty"], a["acc_amount"]), (4, 400))
        self.assertTrue(a["ledger_diff"])
        self.assertFalse(self.rows()[self.b]["ledger_diff"])

    def test_flags_filter_the_rows(self):
        self.assertEqual(set(self.rows(flags=["in_stock"])), {self.a})
        self.assertEqual(set(self.rows(flags=["ledger_diff"])), {self.a})
        self.assertEqual(set(self.rows(flags=["no_image"])), {self.a, self.b})

    def test_search_by_code(self):
        code = frappe.db.get_value("Item", self.b, "item_code")
        self.assertEqual(set(self.rows(search=code)), {self.b})

    def test_card_shows_warehouses_and_accounts(self):
        card = ic.get_card(self.a, {"date": frappe.utils.today()})
        self.assertEqual([(w["warehouse"], w["total"]) for w in card["warehouses"]], [(self.warehouse, 5)])
        self.assertEqual([(x["account"], x["qty"], x["amount"]) for x in card["accounting"]], [("281", 4, 400)])
        self.assertEqual(card["cost"], 100)

    def test_the_shared_copy_is_renewed_by_a_new_item_and_a_posting(self):
        """The figures are kept for a minute (core/catalog_cache.py), but a new item and a posting show at once."""
        self.assertEqual(self.rows()[self.a]["total"], 5)
        new = make_item(parent_item=self.group).name
        self.assertIn(new, self.rows())
        put_record(
            "Stock In Warehouses", "receipt",
            organization=self.organization, warehouse=self.warehouse, item=self.a, qty=2, bin="",
        )
        self.assertEqual(self.rows()[self.a]["total"], 7)
