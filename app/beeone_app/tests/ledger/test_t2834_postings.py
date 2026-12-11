# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2834: the posting rules of «Уцінка запасів» (docs/бухоблік/проводки-документів.md, «склад»; docs/склад/уцінка-запасів.md).

The rules run through the real engine on a stub document (t2267_harness); the batch of the row stays in the subconto of the
stock account (`postings.batches` keeps a given batch). The document itself, the batches and the next sale are covered by
test_t2834_writedown.py.
"""

from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()
DOCTYPE = "Inventory Writedown"
PR = "Purchase Receipt"


class TestWritedownPostings(PostingCase):
	def setUp(self):
		super().setUp()
		from beeone_app.tests.factories.products import make_item, make_item_category

		self.category = make_item_category().name
		self.item = make_item(vat_rate=self.vat20, category=self.category).name

	def doc(self, kind, amount, **values):
		row = {"item": self.item, "warehouse": self.warehouse, "account": "281", "batch_type": PR, "batch": "П-1",
			"qty": 10, "amount": amount}
		return make_doc(DOCTYPE, self.payer, operation_kind=kind, items=[row], **values)

	def test_uts_1_writedown(self):
		"""УЦ-1: Дт 946 (НГ) Кт 281 (Н; С; Партія), сума рядка, без кількості."""
		entry = by_code(entries(self.doc("writedown", 400)))["УЦ-1"]
		self.assertEntry(entry, "946", "281", 400, dr__item_category=self.category, cr__item=self.item,
			cr__warehouse=self.warehouse, cr__batch=(PR, "П-1"))
		self.assertFalse(entry.get("qty_cr"))
		self.assertEqual(entry["content"], "Уцінка запасів до чистої вартості реалізації")

	def test_uts_2_reversal(self):
		"""УЦ-2: Дт 281 (Н; С; Партія) Кт 719 (СДВ документа, інакше «Інші доходи»)."""
		from beeone_app.ledger.postings import common as c
		from beeone_app.tests.factories.finance import make_income_expense_item

		income = make_income_expense_item().name
		entry = by_code(entries(self.doc("reversal", 240, income_item=income)))["УЦ-2"]
		self.assertEntry(entry, "281", "719", 240, dr__item=self.item, dr__batch=(PR, "П-1"), cr__income_expense_item=income)
		self.assertFalse(entry.get("qty_dr"))
		default = by_code(entries(self.doc("reversal", 240)))["УЦ-2"]
		self.assertEqual(default["subconto_cr"].get("income_expense_item"), c.predefined_item("other_income"))

	def test_no_entries_without_an_amount_or_the_flag(self):
		self.assertEqual(codes(entries(self.doc("writedown", 0))), [])
		self.assertEqual(codes(entries(self.doc("reversal", 0))), [])
		self.assertEqual(len(entries(self.doc("writedown", 1))), 1)
		self.assertSilent(self.doc("writedown", 400))
