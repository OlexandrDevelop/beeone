# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2902: the demo scale `fop` — «ФОП 3 група, ІТ-послуги» (demo_data/fop.py, docs/фоп/режим-фоп.md).

The shared test site is not empty: «the base is empty» is patched, the commits are switched off so that the tearDown
rollback removes everything, and the code, title and IBAN of the demo organization are made unique."""

import secrets
from unittest.mock import patch

import frappe
from frappe.beeone import demo
from frappe.utils import flt, getdate, nowdate

from beeone_app.company import first_run, fop_mode
from beeone_app.company.demo_data import fop as fop_demo
from beeone_app.money import fop_income
from beeone_app.tax_reporting import fop_taxes
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_iban, make_rnokpp

KINDS = ("single_tax", "military_levy", "ssc_self")


class TestFopDemo(BeeOneTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		for target, value in ((first_run, "_empty"), (frappe.db, "commit"), ("beeone_app.hooks", "run_after_migrate")):
			p = patch(target, value) if isinstance(target, str) else patch.object(target, value)
			mock = p.start()
			self.addCleanup(p.stop)
			if value == "_empty":
				mock.return_value = True
		frappe.db.set_default(first_run.ANSWERS_KEY, None)
		while True:
			self.code = make_rnokpp(secrets.randbelow(2_000_000))
			if not frappe.db.exists("Organization", {"rnokpp": self.code}):
				break
		unique = {"title": "ФОП Демо " + frappe.generate_hash(length=6), "iban": make_iban("300001", secrets.randbelow(10**19)),
			"warehouse": "Склад " + frappe.generate_hash(length=6), "department": "Офіс " + frappe.generate_hash(length=6)}
		for patcher in (patch.dict(first_run.FOP_DEMO, unique), patch.object(first_run, "_demo_tax_id", return_value=self.code)):
			patcher.start()
			self.addCleanup(patcher.stop)

	def generate(self):
		result = first_run.demo_generate(demo.resolve_scale(first_run.demo_provider(), "fop"), 42)
		self.org = result["organization"]
		return result

	def test_scale_is_a_fop_in_the_simple_mode_and_the_check_is_ok(self):
		"""AC1: demo_check of the scale fop is ok."""
		self.assertEqual(first_run.demo_provider()["scales"]["fop"], {"fop": 1})
		result = self.generate()
		check = first_run.demo_check(result)
		self.assertTrue(check["ok"], check)
		org = frappe.db.get_value("Organization", self.org, ["legal_entity_kind", "rnokpp"], as_dict=True)
		self.assertEqual((org.legal_entity_kind, org.rnokpp), ("individual_entrepreneur", self.code))
		self.assertEqual(frappe.db.get_value("Accounting Policy", {"organization": self.org}, "tax_system", order_by="valid_from desc"), "simplified_3")
		self.assertTrue(fop_mode.is_fop_mode())
		self.assertEqual(frappe.db.get_value("Accounting Policy", {"organization": self.org}, "vat_payer", order_by="valid_from desc"), 0)
		kinds = [d["doctype"] for d in result["documents"]]
		for doctype in ("Sales Invoice for Payment", "Service Act", "Bank Receipt"):
			self.assertEqual(kinds.count(doctype), 12, doctype)
		# three clients, one of them foreign with the settlements in USD at the rate of the Currency Rate register
		clients = {frappe.db.get_value("Sales Invoice for Payment", d["name"], "counterparty") for d in result["documents"] if d["doctype"] == "Sales Invoice for Payment"}
		self.assertEqual(len(clients), 3)
		self.assertEqual(frappe.db.count("Counterparty", {"name": ["in", list(clients)], "is_nonresident": 1}), 1)
		usd = [frappe.get_doc("Bank Receipt", d["name"]) for d in result["documents"] if d["doctype"] == "Bank Receipt"]
		usd = [r for r in usd if r.currency == "USD"]
		self.assertEqual(len(usd), 4)
		for receipt in usd:
			self.assertEqual(flt(receipt.exchange_rate), flt(frappe.db.get_value("Currency Rate", {"currency": "USD", "rate_date": ["<=", receipt.posting_date]}, "rate", order_by="rate_date desc")))
			self.assertGreater(flt(receipt.exchange_rate), 1)
		self.assertEqual(frappe.db.get_value("Regulated Report", result["declaration"], ["docstatus", "status"]), (1, "accepted"))

	def test_year_total_of_the_income_book_is_the_sum_of_the_receipts(self):
		"""AC2: the total of the year in the income book = Σ of the receipts of the demo (USD at the rate of the day)."""
		result = self.generate()
		total = 0.0
		for d in result["documents"]:
			if d["doctype"] == "Bank Receipt":
				receipt = frappe.get_doc("Bank Receipt", d["name"])
				total += flt(receipt.document_amount) * flt(receipt.exchange_rate) / (flt(receipt.exchange_multiplicity) or 1)
		self.assertGreater(total, 0)
		book = fop_income.income_total(self.org, "1900-01-01", "2999-12-31")
		self.assertEqual(book, round(total, 2))
		self.assertEqual(book, result["income"])

	def test_last_quarter_is_due_and_the_previous_are_paid(self):
		"""AC3: fop_taxes — the last finished quarter has due > 0, the previous ones 0 (the single tax, the levy, the ESV)."""
		self.generate()
		today = getdate(nowdate())
		start = frappe.db.get_value("Accounting Policy", {"organization": self.org}, "valid_from", order_by="valid_from desc")
		rows = [r for year in range(getdate(start).year, today.year + 1) for r in fop_taxes.obligations(self.org, year, on=today)]
		last = max(getdate(r["tax_period"]) for r in rows)
		self.assertEqual({r["charge_kind"] for r in rows if getdate(r["tax_period"]) == last}, set(KINDS))
		for row in rows:
			if getdate(row["tax_period"]) == last:
				self.assertGreater(row["due"], 0, row["charge_kind"])
			else:
				self.assertEqual(row["due"], 0, (row["charge_kind"], row["period_label"]))
		self.assertGreater(len({getdate(r["tax_period"]) for r in rows}), 1)
		payments = frappe.get_all("Bank Payment", {"organization": self.org, "operation_kind": "tax_payment", "docstatus": 1}, pluck="name")
		self.assertTrue(payments)

	def test_delete_leaves_no_records_of_the_demo_fop(self):
		"""AC4: the deletion of the demo leaves no records of the demo FOP."""
		self.generate()
		self.assertTrue(frappe.db.exists("Organization", self.org))
		demo.delete_demo(first_run.demo_provider())
		self.assertFalse(frappe.db.exists("Organization", self.org))
		for doctype in ("Sales Invoice for Payment", "Service Act", "Bank Receipt", "Bank Payment", "SSC Self Calculation",
			"Regulated Report", "Tax Book Entry", "Budget Settlement", "Bank Account", "Cash Box", "Accounting Policy"):
			field = "owner" if doctype == "Bank Account" else "organization"
			self.assertEqual(frappe.db.count(doctype, {field: self.org}), 0, doctype)
		for doctype, _tree in first_run.DEMO_CATALOGS:
			self.assertEqual(demo.tagged(first_run.DEMO_TAG, doctype), [], doctype)
		self.assertEqual(demo.tagged(first_run.DEMO_TAG, "Currency Rate"), [])
