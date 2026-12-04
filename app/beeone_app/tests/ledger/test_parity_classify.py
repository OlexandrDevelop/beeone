# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Паритет проводок з 1С (docs/бухоблік/паритет-проводок-1С.md, «Категорії»): документ з однаковими проводками —
збіг; зміна рахунку чи суми — розбіжність своєї категорії; пари розбіжностей — з боку, де проводки забагато."""

import unittest

from beeone_app.ledger import parity


def entries(*rows):
	return parity.aggregate([{"account_dr": dr, "account_cr": cr, "amount": amount} for dr, cr, amount in rows])


ONEC = entries(("361", "702", 1200), ("702", "6432", 200), ("902", "281", 700))


class TestClassify(unittest.TestCase):
	def test_equal_documents(self):
		same = entries(("902", "281", 400), ("361", "702", 1200), ("702", "6432", 200), ("902", "281", 300))
		self.assertEqual(parity.classify(same, ONEC), parity.EQUAL)
		self.assertEqual(parity.differences(same, ONEC), [])

	def test_only_subaccount(self):
		hf = entries(("361", "702", 1200), ("702", "643", 200), ("902", "281", 700))
		self.assertEqual(parity.classify(hf, ONEC), parity.SUBACCOUNT)

	def test_other_accounts(self):
		hf = entries(("361", "702", 1200), ("702", "6432", 200), ("903", "281", 700))
		self.assertEqual(parity.classify(hf, ONEC), parity.ACCOUNTS)
		self.assertEqual(parity.differences(hf, ONEC), [("1С", "902/281", 700.0), ("HF", "903/281", 700.0)])

	def test_other_amounts(self):
		hf = entries(("361", "702", 1200), ("702", "6432", 200), ("902", "281", 3))
		self.assertEqual(parity.classify(hf, ONEC), parity.AMOUNTS)
		self.assertEqual(parity.differences(hf, ONEC), [("1С", "902/281", 697.0)])

	def test_missing_sides(self):
		self.assertEqual(parity.classify({}, ONEC), parity.NO_HF)
		self.assertEqual(parity.classify(ONEC, {}), parity.NO_1C)

	def test_rounding_to_kopecks(self):
		self.assertEqual(entries(("631", "311", 0.1), ("631", "311", 0.2)), {("631", "311"): 0.3})
		self.assertEqual(entries(("631", "311", 0.001)), {})


if __name__ == "__main__":
	unittest.main()
