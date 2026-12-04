"""FIFO by warehouse at the month closing: a transfer carries the layers, the stop on a shortage of batches (user 2026-11-25).

As «Партии товаров на складах» of 1С (ВестиПартионныйУчетПоСкладам) and the ТТВ change of «Проведение по партиям» that
stops on a shortage of batches.
"""

from collections import defaultdict
from decimal import Decimal
from unittest.mock import patch

import frappe

from beeone_app.finance.month_closing import step_cost
from beeone_app.tests.base import HiveFirmTestCase

ORG, A, B, ITEM = "ORG", "WH-A", "WH-B", "ITEM"


def _row(registrar_type, registrar, warehouse, qty, amount, day, time="10:00:00", line_no=1):
    return frappe._dict(
        organization=ORG, warehouse=warehouse, item=ITEM, item_variant=None, batch=None, customer_order=None,
        production_order=None, qty=qty, amount=amount, registrar_type=registrar_type, registrar=registrar,
        line_no=line_no, posting_date=f"2026-03-{day:02d}", posting_time=time,
    )


class TestFifoByWarehouse(HiveFirmTestCase):
    doc = frappe._dict(organization=ORG, period_month="2026-03-01", cost_method="fifo")

    def _costs(self, rows, by_warehouse=True, stop=False, opening=None, history=None, landed=None):
        options = {"by_warehouse": by_warehouse, "stop_on_shortage": stop}
        with patch.object(step_cost, "_month_rows", lambda doc, transfers=False, before=False: [
            r for r in (history if before else rows) if transfers or r.registrar_type != "Stock Transfer"
        ]), patch.object(step_cost, "_has_layers_before", lambda doc: not history), \
                patch.object(step_cost, "_landed_per_unit", lambda doc, since=None: landed or {}), patch.object(step_cost, "_layer_opening", lambda doc, by_warehouse=False: defaultdict(list, opening or {})), \
                patch.object(step_cost, "_last_price", lambda doc, key: None):
            return step_cost.fifo_costs(self.doc, options)

    def test_a_transfer_carries_the_old_layer_to_the_receiving_warehouse(self):
        rows = [
            _row("Purchase Receipt", "PR-1", A, 10, 100, 1),  # 10.00
            _row("Purchase Receipt", "PR-2", B, 10, 300, 2),  # 30.00 at B
            # 5 moved A → B at the estimate 50; at B the old layer (1 March) comes before PR-2
            _row("Stock Transfer", "ST-1", A, -5, -50, 3),
            _row("Stock Transfer", "ST-1", B, 5, 50, 3),
            _row("Sales Shipment", "SS-1", B, -6, -999, 4),
        ]
        costs, layers = self._costs(rows)
        by_doc = {(row.registrar, row.warehouse): amount for row, amount in costs}
        self.assertEqual(by_doc[("ST-1", A)], Decimal(50))
        self.assertEqual(by_doc[("ST-1", B)], Decimal(50))
        # 5 × 10 from the moved layer + 1 × 30 from PR-2
        self.assertEqual(by_doc[("SS-1", B)], Decimal(80))
        # the receipt side of the transfer is not a layer of its own
        self.assertNotIn("ST-1", [row["receipt_document"] for row in layers])
        moved = [row for row in layers if row["warehouse"] == B and row["receipt_document"] == "PR-1"]
        self.assertEqual([(row["direction"], row["qty"]) for row in moved], [("receipt", 5.0), ("expense", -5.0)])

    def test_without_the_flag_the_warehouse_is_not_in_the_key(self):
        rows = [
            _row("Purchase Receipt", "PR-1", A, 10, 100, 1),
            _row("Purchase Receipt", "PR-2", B, 10, 300, 2),
            _row("Stock Transfer", "ST-1", A, -5, -50, 3),
            _row("Stock Transfer", "ST-1", B, 5, 50, 3),
            _row("Sales Shipment", "SS-1", B, -6, -999, 4),
        ]
        costs, _layers = self._costs(rows, by_warehouse=False)
        self.assertEqual([(row.registrar, amount) for row, amount in costs], [("SS-1", Decimal(60))])

    def test_the_receipt_side_of_a_transfer_gets_the_cost_of_the_layers(self):
        rows = [
            _row("Purchase Receipt", "PR-1", A, 10, 100, 1),
            _row("Purchase Receipt", "PR-2", A, 10, 300, 2),
            # the receipt row comes first: it still follows its expense side
            _row("Stock Transfer", "ST-1", B, 15, 99, 3),
            _row("Stock Transfer", "ST-1", A, -15, -99, 3),
        ]
        costs, _layers = self._costs(rows)
        amounts = {(row.warehouse, row.qty): amount for row, amount in costs}
        self.assertEqual(amounts[(A, -15)], Decimal(250))
        self.assertEqual(amounts[(B, 15)], Decimal(250))
        receipt = next(row for row, _a in costs if row.qty > 0)
        self.assertEqual(step_cost._delta(receipt, Decimal(250)), Decimal(151))

    def test_the_stop_on_a_shortage_lists_the_expenses_without_batches(self):
        rows = [
            _row("Purchase Receipt", "PR-1", A, 2, 20, 1),
            _row("Sales Shipment", "SS-1", A, -5, -50, 2),
        ]
        with self.assertRaises(frappe.ValidationError) as caught:
            self._costs(rows, stop=True)
        self.assertIn("SS-1", str(caught.exception))
        self.assertIn("бракує 3", str(caught.exception))
        # without the flag the shortage is valued at the last known price
        costs, _layers = self._costs(rows)
        self.assertEqual(costs[0][1], Decimal(50))

    def test_the_first_closing_counts_the_opening_layers_from_the_history(self):
        history = [
            frappe._dict(_row("Purchase Receipt", "PR-0", A, 4, 40, 1), posting_date="2026-02-01"),
            frappe._dict(_row("Stock Transfer", "ST-0", A, -3, -30, 1), posting_date="2026-02-02"),
            frappe._dict(_row("Stock Transfer", "ST-0", B, 3, 30, 1), posting_date="2026-02-02"),
        ]
        rows = [_row("Sales Shipment", "SS-1", B, -2, -5, 4)]
        costs, layers = self._costs(rows, history=history)
        self.assertEqual(costs[0][1], Decimal(20))
        opening = [(row["warehouse"], row["receipt_document"], row["qty"]) for row in layers if row["direction"] == "receipt"]
        self.assertEqual(sorted(opening), [(A, "PR-0", 1.0), (B, "PR-0", 3.0)])

    def test_the_delivery_of_a_receipt_is_in_the_cost_of_its_layer(self):
        rows = [
            _row("Purchase Receipt", "PR-1", A, 10, 100, 1),
            _row("Landed Cost", "LC-1", A, 0, 20, 2),
            _row("Sales Shipment", "SS-1", A, -5, -50, 3),
        ]
        costs, _layers = self._costs(rows, landed={("PR-1", ITEM, "", ""): Decimal(2)})
        self.assertEqual(costs[0][1], Decimal(60))

    def test_layer_moments_sort_with_a_short_hour(self):
        self.assertEqual(step_cost._moment("2026-03-01", "9:05:00.123"), "2026-03-01 09:05:00")
