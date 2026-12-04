# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2717: ОП-ПДВ-1 / ОП-ПДВ-2 — ПДВ першої події в оплатах, як у 1С (docs/пдв/перша-подія-1С.md).

Списання з рахунку додає банк до проводок лише справжньому документу — правило ОП-ПДВ-2 викликається напряму."""

from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from beeone_app.ledger.postings import first_event_vat as fv

from beeone_app.tests.ledger.t2267_harness import by_code, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TestFirstEventVatPostings(PostingCase):
	def _doc(self, doctype, kind, counterparty, contract, organization=None):
		return make_doc(doctype, organization or self.payer, operation_kind=kind, counterparty=counterparty,
			currency=self.currency, exchange_rate=1, exchange_multiplicity=1, document_amount=1200,
			payment_details=[{"contract": contract, "settlement_type": "advance", "payment_amount": 1200, "vat_amount": 200}])

	def _first(self, vat):
		return mock.patch("beeone_app.vat.first_event_1c.payment_first_vat", return_value=Decimal(vat))

	def test_op_vat_1_customer_prepayment(self):
		with self._first(200):
			result = by_code(entries(self._doc("Bank Receipt", "customer_payment", self.customer, self.customer_contract)))
		self.assertEntry(result["ОП-ПДВ-1"], "6431", "6432", 200, dr__counterparty=self.customer)

	def test_op_vat_2_supplier_prepayment(self):
		with self._first(200):
			doc = self._doc("Bank Payment", "supplier_payment", self.supplier, self.supplier_contract)
			[entry] = fv.rule_op_vat_2(SimpleNamespace(doc=doc))
		self.assertEqual((entry["dr"], entry["cr"], entry["amount"]), ("6442", "6441", Decimal(200)), "ОП-ПДВ-2")
		self.assertEqual(entry["dr_subconto"]["counterparty"], self.supplier)

	def test_payment_of_a_debt_has_no_vat_entry(self):
		with self._first(0):
			result = by_code(entries(self._doc("Bank Receipt", "customer_payment", self.customer, self.customer_contract)))
		self.assertNotIn("ОП-ПДВ-1", result)
