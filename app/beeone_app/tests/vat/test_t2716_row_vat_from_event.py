# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2716 (docs/пдв/податкова-накладна.md, A3): ПДВ рядка ПН з документа події береться з нього, як у 1С — округлення
може відрізнятися від база × ставка на копійку; без документа події або з більшою різницею ПДВ перераховується."""

import unittest
from decimal import Decimal
from unittest import mock

from beeone_app.vat.doctype.tax_invoice import tax_invoice as ti


class TestRowVat(unittest.TestCase):
	def setUp(self):
		patcher = mock.patch.object(ti, "vat_kind_and_percent", return_value=("standard", Decimal(20)))
		patcher.start()
		self.addCleanup(patcher.stop)

	def row(self, **values):
		return ti.calculate_row({"vat_rate": "20", "base": 5833.34, "vat_amount": 1166.66, **values}, "shipment")

	def test_event_row_keeps_its_vat(self):
		row = self.row(event_document_type="Sales Shipment", event_document="ВН-1")
		self.assertEqual((row["vat_amount"], row["total"]), (1166.66, 7000.0))

	def test_without_event_document_vat_is_recalculated(self):
		self.assertEqual(self.row()["vat_amount"], 1166.67)

	def test_more_than_a_kopeck_is_recalculated(self):
		row = self.row(event_document_type="Sales Shipment", event_document="ВН-1", vat_amount=1100)
		self.assertEqual(row["vat_amount"], 1166.67)


if __name__ == "__main__":
	unittest.main()
