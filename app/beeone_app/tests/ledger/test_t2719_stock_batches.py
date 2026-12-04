# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2719 (docs/бухоблік/партії-запасів-бухобліку.md): партії рахунку запасів як у 1С — FIFO за моментом документа партії,
додаткові витрати — до партії своєї накладної, переміщення нейтральні."""

import unittest
from decimal import Decimal
from unittest import mock

import frappe

from beeone_app.ledger import stock_batches as sb

PR, LC, SS = "Purchase Receipt", "Landed Cost", "Sales Shipment"


def e(rtype, name, date, dr, cr, amount, qty_dr=0, qty_cr=0):
	return frappe._dict(registrar_type=rtype, registrar=name, posting_date=date, posting_time="10:00:00", account_dr=dr,
		account_cr=cr, amount=amount, qty_dr=qty_dr, qty_cr=qty_cr, on_dr=dr == "281", on_cr=cr == "281")


MOMENTS = {(PR, "П-1"): ("2026-01-01", "10:00:00"), (PR, "П-2"): ("2026-01-05", "10:00:00")}


class TestStockBatches(unittest.TestCase):
	def run_layers(self, history, landed=None):
		with mock.patch.object(sb, "_history", return_value=history), \
				mock.patch.object(sb, "_batch_moment", side_effect=lambda b, cache: MOMENTS.get(b, ("2026-02-01", ""))), \
				mock.patch.object(sb, "_landed_batch", side_effect=lambda r, i, cache: (landed or {}).get(r)):
			return sb.layers("Орг", "281", "Т", "2026-03-01", "10:00:00")

	def test_fifo_takes_the_oldest_batch(self):
		layers = self.run_layers([
			e(PR, "П-1", "2026-01-01", "281", "631", 1000, qty_dr=10),
			e(PR, "П-2", "2026-01-05", "281", "631", 1200, qty_dr=10),
			e(SS, "В-1", "2026-01-10", "902", "281", 1, qty_cr=15),
		])
		self.assertEqual(layers, [[(PR, "П-2"), Decimal(5), Decimal("600.00")]])

	def test_landed_cost_goes_to_its_receipt(self):
		layers = self.run_layers([
			e(PR, "П-1", "2026-01-01", "281", "631", 1000, qty_dr=10),
			e(PR, "П-2", "2026-01-05", "281", "631", 1200, qty_dr=10),
			e(LC, "ДВ-1", "2026-01-06", "281", "631", 100),
		], landed={"ДВ-1": "П-1"})
		self.assertEqual(layers[0], [(PR, "П-1"), Decimal(10), Decimal(1100)])

	def test_transfer_is_neutral(self):
		layers = self.run_layers([
			e(PR, "П-1", "2026-01-01", "281", "631", 1000, qty_dr=10),
			e("Stock Transfer", "ПМ-1", "2026-01-02", "281", "281", 500, qty_dr=5, qty_cr=5),
		])
		self.assertEqual(layers, [[(PR, "П-1"), Decimal(10), Decimal(1000)]])

	def test_costs_of_rows_in_turn_and_shortage_at_last_price(self):
		doc = frappe._dict(doctype=SS, name="В-2", organization="Орг", posting_date="2026-03-01", posting_time="10:00:00")
		doc.get = lambda k, default=None: doc[k] if k in doc else default
		found = [[(PR, "П-1"), Decimal(10), Decimal(1000)], [(PR, "П-2"), Decimal(10), Decimal(1200)]]
		with mock.patch.object(sb, "layers", return_value=found):
			result = sb.costs(doc, "281", [(1, "Т", Decimal(4)), (2, "Т", Decimal(10)), (3, "Т", Decimal(8))])
		# 6 × 100 + 4 × 120; 6 × 120 + нестача 2 × 120 (ціна останньої партії)
		self.assertEqual(result, {1: Decimal("400.00"), 2: Decimal("1080.00"), 3: Decimal("960.00")})


if __name__ == "__main__":
	unittest.main()
