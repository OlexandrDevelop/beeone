"""T-2936: «Обробка табличної частини» — the functions of the actions (docs/платформа-обробка-табличної-частини.md).

The arithmetic without a handler (the distribution of a sum, the change in percent, the rounding, the order) is checked
on plain numbers; the dispatch of the actions is checked with a fake «При зміні» registry: the sums and VAT of a row
must come from the handlers of the form (`<table>.price`, `<table>.amount` ...), not from the processing itself.
"""

import unittest
from decimal import Decimal
from unittest.mock import patch

try:
    import frappe  # noqa: F401
except (ImportError, ModuleNotFoundError):
    frappe = None

from beeone_app.core import table_processing as tp


class Row(dict):
    """A row as the handlers see it: attributes and get()."""

    def __getattr__(self, name):
        return self.get(name)

    def __setattr__(self, name, value):
        self[name] = value


class FakeDoc:
    doctype = "Customer Order"

    def __init__(self, rows):
        self.inventory = rows

    def get(self, name, default=None):
        return getattr(self, name, default)

    def set(self, name, value):
        setattr(self, name, value)


class FakeMeta:
    def has_field(self, name):
        return True


def vat_handler(doc, row=None):
    """What `pricing.recalc_row` does for the form: amount = qty * price (less the discount), VAT 20 % on top."""
    amount = round(row.qty * row.price * (100 - (row.discount_percent or 0)) / 100, 2)
    row.amount, row.vat_amount, row.total = amount, round(amount * 0.2, 2), round(amount * 1.2, 2)


def amount_handler(doc, row=None):
    """`pricing.recalc_from_amount`: the price follows the amount."""
    row.price = round(row.amount / row.qty, 2) if row.qty else row.price
    row.vat_amount, row.total = round(row.amount * 0.2, 2), round(row.amount * 1.2, 2)


HANDLERS = {
    "inventory.price": [vat_handler], "inventory.discount_percent": [vat_handler],
    "inventory.vat_rate": [vat_handler], "inventory.qty": [vat_handler], "inventory.amount": [amount_handler],
}


def rows():
    return [Row(item="A", qty=1, price=100.0), Row(item="B", qty=2, price=50.0), Row(item="C", qty=3, price=10.0)]


def run(action, selected=None, params=None, data=None):
    doc = FakeDoc(data or rows())
    with patch.object(tp.forms.registry, "get_on_change", side_effect=lambda dt, key: HANDLERS.get(key, [])):
        warnings = tp.run_action(doc, "inventory", action, list(doc.inventory), selected, params, FakeMeta())
    return doc.inventory, warnings


class TestEditRow(unittest.TestCase):
    """The cells of the window: one typed value, the row recounted by the form handlers (no formulas here)."""

    def test_price_is_recounted_by_the_handler_and_other_rows_stay(self):
        out, _ = run("edit_row", params={"index": 1, "field": "price", "value": "60"})
        self.assertEqual((out[1].price, out[1].amount, out[1].total), (60.0, 120.0, 144.0))
        self.assertIsNone(out[0].amount)

    def test_qty_and_discount(self):
        out, _ = run("edit_row", params={"index": 0, "field": "qty", "value": "3"})
        self.assertEqual(out[0].amount, 300.0)
        out, _ = run("edit_row", params={"index": 0, "field": "discount_percent", "value": "10"})
        self.assertEqual(out[0].amount, 90.0)

    def test_vat_rate_runs_the_vat_handler(self):
        class Db:
            @staticmethod
            def exists(doctype, name):
                return True

        with patch.object(tp.frappe, "db", Db, create=True):
            out, _ = run("edit_row", params={"index": 2, "field": "vat_rate", "value": "20"})
        self.assertEqual((out[2].vat_rate, out[2].vat_amount), ("20", 6.0))

    def test_not_an_editable_column_or_bad_value_is_refused(self):
        for params in ({"index": 0, "field": "amount", "value": "1"}, {"index": 9, "field": "price", "value": "1"},
                       {"index": 0, "field": "price", "value": "-1"}, {"index": 0, "field": "discount_percent", "value": "101"}):
            with self.assertRaises(Exception):
                run("edit_row", params=params)


class TestSourceTable(unittest.TestCase):
    """«Додати з документа» of another kind: goods -> goods, services -> services."""

    def pick(self, tables, table):
        with patch.object(tp, "tables_of", return_value=tables):
            return tp.source_table("Customer Order", table)

    def test_same_named_table(self):
        self.assertEqual(self.pick(["inventory", "services"], "services"), "services")
        self.assertEqual(self.pick(["inventory", "services"], "inventory"), "inventory")

    def test_single_table_of_another_name_is_taken(self):
        self.assertEqual(self.pick(["lines"], "inventory"), "lines")

    def test_ambiguous_source_gives_nothing(self):
        self.assertIsNone(self.pick(["inventory", "services"], "materials"))


class TestDistribution(unittest.TestCase):
    def test_by_amount_is_proportional_and_adds_up(self):
        parts = tp.distribute_by_amount([100, 100, 200], 1000)
        self.assertEqual(parts, [Decimal("250.00"), Decimal("250.00"), Decimal("500.00")])

    def test_remainder_goes_to_the_last_row_so_the_total_is_kept(self):
        parts = tp.distribute_by_amount([1, 1, 1], 100)
        self.assertEqual(sum(parts), Decimal("100.00"))
        self.assertEqual(parts, [Decimal("33.33"), Decimal("33.33"), Decimal("33.34")])

    def test_by_qty(self):
        parts = tp.distribute_by_qty([1, 2, 3], 60)
        self.assertEqual(parts, [Decimal("10.00"), Decimal("20.00"), Decimal("30.00")])

    def test_zero_weights_share_equally(self):
        self.assertEqual(tp.distribute_by_amount([0, 0], 10), [Decimal("5.00"), Decimal("5.00")])

    def test_zero_weight_row_gets_nothing_and_remainder_skips_it(self):
        parts = tp.distribute_by_qty([1, 1, 0], 1)
        self.assertEqual(sum(parts), Decimal("1.00"))
        self.assertEqual(parts[2], Decimal("0.00"))

    def test_empty(self):
        self.assertEqual(tp.distribute_by_amount([], 10), [])


class TestPercentAndRounding(unittest.TestCase):
    def test_percent_up_and_down(self):
        self.assertEqual(tp.change_price_percent(100, 10), Decimal("110.00"))
        self.assertEqual(tp.change_price_percent(100, -5), Decimal("95.00"))
        self.assertEqual(tp.change_price_percent("33.33", 10), Decimal("36.66"))

    def test_round_to_step(self):
        self.assertEqual(tp.round_price_to("12.34", "0.05"), Decimal("12.35"))
        self.assertEqual(tp.round_price_to("12.5", 1), Decimal("13"))
        self.assertEqual(tp.round_price_to("1234", 10), Decimal("1230"))
        self.assertEqual(tp.round_price_to("1235", 10), Decimal("1240"))

    def test_order_by_name_amount_and_direction(self):
        data = [Row(item="b", amount=3), Row(item="A", amount=1), Row(item="c", amount=2)]
        self.assertEqual([r.item for r in tp.order_rows(data, "item")], ["A", "b", "c"])
        self.assertEqual([r.item for r in tp.order_rows(data, "amount", True)], ["b", "c", "A"])
        self.assertEqual([r.item for r in tp.order_rows(data, "item_name", titles={"A": "Яблука", "b": "Авокадо", "c": "Банани"})],
                         ["b", "c", "A"])


class TestActions(unittest.TestCase):
    def test_percent_uses_the_form_handler_for_the_sums(self):
        out, _ = run("change_percent", params={"percent": 10})
        self.assertEqual([r.price for r in out], [110.0, 55.0, 11.0])
        self.assertEqual([r.amount for r in out], [110.0, 110.0, 33.0])
        self.assertEqual([r.total for r in out], [132.0, 132.0, 39.6])

    def test_only_checked_rows_change(self):
        out, _ = run("change_percent", selected=[1], params={"percent": 10})
        self.assertEqual([r.price for r in out], [100.0, 55.0, 10.0])

    def test_round_price(self):
        out, _ = run("round_price", params={"step": "10"}, data=[Row(item="A", qty=1, price=104.0), Row(item="B", qty=1, price=105.0)])
        self.assertEqual([r.price for r in out], [100.0, 110.0])
        self.assertEqual([r.amount for r in out], [100.0, 110.0])

    def test_distribute_amount_sets_the_amounts_and_the_price_follows(self):
        data = [Row(item="A", qty=1, price=100.0, amount=100.0), Row(item="B", qty=2, price=50.0, amount=100.0),
                Row(item="C", qty=3, price=10.0, amount=30.0)]
        out, _ = run("distribute_amount", params={"amount": 460}, data=data)
        self.assertEqual([r.amount for r in out], [200.0, 200.0, 60.0])
        self.assertEqual([r.price for r in out], [200.0, 100.0, 20.0])
        self.assertEqual([r.total for r in out], [240.0, 240.0, 72.0])

    def test_distribute_by_qty(self):
        out, _ = run("distribute_qty", params={"amount": 600})
        self.assertEqual([r.amount for r in out], [100.0, 200.0, 300.0])
        self.assertEqual([r.price for r in out], [100.0, 100.0, 100.0])

    def test_discount_recounts_the_row_with_the_form_handler(self):
        out, _ = run("discount", params={"percent": 10}, selected=[0])
        self.assertEqual(out[0].amount, 90.0)
        self.assertEqual(out[0].total, 108.0)
        self.assertIsNone(out[1].amount)  # an unchecked row is not recounted

    def test_vat_rate_runs_the_vat_handler(self):
        class Db:
            @staticmethod
            def exists(doctype, name):
                return True

        with patch.object(tp.frappe, "db", Db, create=True):
            out, _ = run("vat_rate", params={"vat_rate": "20"})
        self.assertEqual([r.vat_rate for r in out], ["20"] * 3)
        self.assertEqual([r.vat_amount for r in out], [20.0, 20.0, 6.0])

    def test_discount_out_of_range_is_refused(self):
        with self.assertRaises(Exception):
            run("discount", params={"percent": 120})

    def test_delete_checked(self):
        out, _ = run("delete_checked", selected=[0, 2])
        self.assertEqual([r.item for r in out], ["B"])

    def test_delete_needs_a_mark(self):
        with self.assertRaises(Exception):
            run("delete_checked")

    def test_order_rows(self):
        data = [Row(item="A", qty=1, price=5.0), Row(item="B", qty=1, price=1.0)]
        with patch.object(tp.frappe, "get_all", return_value=[]):
            out, _ = run("order_rows", params={"key": "price"}, data=data)
        self.assertEqual([r.item for r in out], ["B", "A"])

    def test_unknown_action_is_refused(self):
        with self.assertRaises(Exception):
            run("explode")
