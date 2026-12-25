# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2902: the demo scale `fop` — «ФОП 3 група, ІТ-послуги» (demo_data/fop.py, docs/фоп/режим-фоп.md).

The shared test site is not empty: «the base is empty» is patched, the commits are switched off so that the tearDown
rollback removes everything, and the code, title and IBAN of the demo organization are made unique."""

import secrets
from datetime import date, timedelta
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
		# T-3100: 12 paid invoices with act and payment + 2 open invoices (overdue, in time)
		for doctype, count in (("Sales Invoice for Payment", 14), ("Service Act", 12), ("Bank Receipt", 12)):
			self.assertEqual(kinds.count(doctype), count, doctype)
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

	def rows(self, today):
		start = frappe.db.get_value("Accounting Policy", {"organization": self.org}, "valid_from", order_by="valid_from desc")
		return [r for year in range(getdate(start).year, today.year + 1) for r in fop_taxes.obligations(self.org, year, on=today)]

	def test_nothing_is_overdue_and_the_paid_quarters_have_payments(self):
		"""AC3 (T-2904): the demo has no overdue tax on its date: what is past its deadline is paid, the rest is in time."""
		self.generate()
		today = getdate(nowdate())
		rows = self.rows(today)
		self.assertEqual({r["charge_kind"] for r in rows}, set(KINDS))
		self.assertGreater(len({getdate(r["tax_period"]) for r in rows}), 1)
		for row in rows:
			if row["due"] > 0:
				self.assertGreaterEqual(getdate(row["deadline"]), today, (row["charge_kind"], row["period_label"]))
		self.assertTrue(frappe.get_all("Bank Payment", {"organization": self.org, "operation_kind": "tax_payment", "docstatus": 1}))

	def test_the_last_finished_quarter_is_due_in_time_ten_days_after_it_ends(self):
		"""AC3 (T-2904): ten days after the quarter ends all three taxes of it are «до сплати», not overdue, the previous are paid."""
		today = getdate(nowdate())
		quarter_end = date(today.year, (today.month - 1) // 3 * 3 + 1, 1) - timedelta(days=1)
		frozen = quarter_end + timedelta(days=10)
		if frozen > today:
			frozen = date(quarter_end.year, (quarter_end.month - 1) // 3 * 3 + 1, 1) - timedelta(days=1) + timedelta(days=10)
		# the documents of the demo are made as of today; the taxes are counted as of the frozen day
		run_taxes = fop_demo.FopDemo.taxes

		def taxes_on_frozen_day(demo):
			real, demo.today = demo.today, frozen
			try:
				run_taxes(demo)
			finally:
				demo.today = real

		with patch.object(fop_demo.FopDemo, "taxes", taxes_on_frozen_day):
			self.generate()
		rows = self.rows(frozen)
		last = max(getdate(r["tax_period"]) for r in rows)
		self.assertEqual({r["charge_kind"] for r in rows if getdate(r["tax_period"]) == last}, set(KINDS))
		for row in rows:
			if getdate(row["tax_period"]) == last:
				self.assertGreater(row["due"], 0, row["charge_kind"])
				self.assertGreaterEqual(getdate(row["deadline"]), frozen, row["charge_kind"])
			else:
				self.assertEqual(row["due"], 0, (row["charge_kind"], row["period_label"]))

	def test_receipts_have_the_treasury_requisites_and_declarations_are_accepted(self):
		"""AC3 (T-2904): the receipt of each tax does not ask for the account; every finished quarter has an accepted declaration."""
		from beeone_app.tax_reporting import fop_declaration, fop_receipt

		self.generate()
		today = getdate(nowdate())
		rows = self.rows(today)
		for kind in KINDS:
			row = max((r for r in rows if r["charge_kind"] == kind), key=lambda r: getdate(r["tax_period"]))
			receipt = fop_receipt.receipt(self.org, kind, row["tax_period"])
			self.assertFalse(receipt["need_requisites"], kind)
			self.assertEqual(receipt["iban"][4:10], "899998")
		for row in fop_declaration.reports(self.org, today.year):
			if row["wizard"] and fop_declaration.period_end(row["year"], row["periodicity"], row["period_number"]) < today:
				self.assertEqual(row["state"], "accepted", row["period_label"])

	def test_income_of_every_past_month_of_the_year_and_the_sums_by_month(self):
		"""AC4 (T-3100): the income book has income in every past month of the year; the sum of a month = Σ of its receipts
		in UAH (USD at the rate of the day of the payment, п. 292.15 ПКУ); the quarters are filed and paid."""
		result = self.generate()
		today = getdate(nowdate())
		by_month = {}
		for d in result["documents"]:
			if d["doctype"] == "Bank Receipt":
				receipt = frappe.get_doc("Bank Receipt", d["name"])
				key = getdate(receipt.posting_date).replace(day=1)
				by_month[key] = by_month.get(key, 0) + flt(receipt.document_amount) * flt(receipt.exchange_rate) / (flt(receipt.exchange_multiplicity) or 1)
		past = [m for m in by_month if m < today.replace(day=1)]
		self.assertGreaterEqual(len(past), 11)
		for month in sorted(by_month):
			end = frappe.utils.get_last_day(month)
			self.assertEqual(fop_income.income_total(self.org, str(month), str(end)), round(by_month[month], 2), str(month))
			self.assertGreater(by_month[month], 0)
		# part of the income is in foreign currency
		self.assertTrue(frappe.db.exists("Bank Receipt", {"organization": self.org, "currency": "USD", "docstatus": 1}))

	def test_open_invoices_are_in_different_states_and_do_not_add_income(self):
		"""AC4 (T-3100): 12 invoices are paid, one is overdue (the client is late), one is in time; the unpaid ones are no income."""
		from beeone_app.sales.doctype.sales_invoice_for_payment import sales_invoice_for_payment_status as status

		result = self.generate()
		names = [d["name"] for d in result["documents"] if d["doctype"] == "Sales Invoice for Payment"]
		states = [v["status"] for v in status.list_statuses(names).values()]
		self.assertEqual(states.count(status.PAID), 12, states)
		self.assertEqual(sorted(s for s in states if s != status.PAID), sorted([status.OVERDUE, status.NOT_PAID]), states)
		self.assertEqual(fop_income.income_total(self.org, "1900-01-01", "2999-12-31"), result["income"])

	def test_home_of_the_demo_has_no_overdue_steps_and_shows_the_figures(self):
		"""AC1/AC4 (T-3100): the home screen of the demo: income of the year, no step «борг» / «позначити сплачені до BeeOne» /
		«позначити подані декларації», the tile «Усе в порядку» only if no step is open, nothing is overdue."""
		from beeone_app.company import fop_home

		self.generate()
		home = fop_home.get_home()
		self.assertGreater(home["income"]["year"], 0)
		self.assertFalse([r for r in (home["due"] or {}).get("items", []) if r["overdue"]], home["due"])
		keys = {t["key"]: t["state"] for t in home["tasks"]}
		for key in ("history_taxes", "history_reports", "debt"):
			self.assertNotIn(key, keys)
		open_steps = [t for t in home["tasks"] if t["state"] != "done"]
		self.assertEqual("ok" in keys, not open_steps, keys)
		self.assertEqual(len(home["invoices"]["items"]), 5)

	def test_demo_user_without_system_manager_sees_the_income_on_the_home(self):
		"""AC4 (T-3100): the demo site is opened by a user with the profile «Демо» (no System Manager): the figures are not empty."""
		from beeone_app.company import demo_site, fop_home

		self.generate()
		email = f"demo-{frappe.generate_hash(length=6)}@example.com"
		frappe.get_doc({"doctype": "User", "email": email, "first_name": "Демо", "last_name": "BeeOne", "send_welcome_email": 0}).insert(ignore_permissions=True)
		demo_site.grant(email)
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(email)
		home = fop_home.get_home()
		self.assertGreater((home["income"] or {}).get("year") or 0, 0, home)
		self.assertTrue(home["invoices"], home)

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

	# ---- T-3103: the reset is not stopped by the records of other owners that refer to the demo data

	def foreign_records(self, result):
		"""Records without the demo tag (made by Administrator or by a visitor's income) that refer to the demo data:
		a posted USD invoice with an act, and an extra contract that is the main contract of a non-demo counterparty."""
		from beeone_app.sales import fop_invoice

		frappe.set_user("Administrator")
		foreign = frappe.db.get_value("Counterparty", {"_user_tags": ["like", f"%{first_run.DEMO_TAG}%"], "is_nonresident": 1}, "name")
		invoice = fop_invoice.create_invoice({"counterparty": foreign, "currency": "USD", "no_vat": 1,
			"rows": [{"service": fop_demo.SERVICES[0], "qty": 1, "price": 2000}], "posting_date": nowdate()})["name"]
		act = fop_invoice.create_act(invoice)["name"]
		usd_account = frappe.db.get_value("Sales Invoice for Payment", invoice, "bank_account")
		contract = frappe.get_doc({"doctype": "Counterparty Contract", "counterparty": foreign, "organization": self.org,
			"contract_kind": "with_customer", "contract_date": nowdate(), "settlement_currency": "USD"}).insert(ignore_permissions=True).name
		retail = frappe.get_doc({"doctype": "Counterparty", "counterparty_name": "Роздрібний " + frappe.generate_hash(length=6),
			"counterparty_kind": "individual", "is_customer": 1, "main_contract": contract}).insert(ignore_permissions=True)
		return {"invoice": invoice, "act": act, "contract": contract, "retail": retail.name, "usd_account": usd_account}

	def test_reset_passes_with_untagged_records_that_refer_to_the_demo(self):
		"""T-3103 AC1, AC2: a posted invoice + act of Administrator (USD, 1 × 2000 USD at the rate of the day), an extra
		contract and a non-demo counterparty whose main_contract is that contract do not stop the reset; nothing is left
		that refers to the removed catalogs; the next reset passes too."""
		result = self.generate()
		self.assertTrue(first_run.demo_check(result)["ok"])
		made = self.foreign_records(result)
		self.assertEqual(frappe.db.get_value("Sales Invoice for Payment", made["invoice"], ["docstatus", "currency", "document_amount"]),
			(1, "USD", 2000))
		self.assertEqual(frappe.db.count("Ledger Entry", {"document_type": "Service Act", "document": made["act"]}) > 0, True)
		demo.delete_demo(first_run.demo_provider())
		for doctype, name in (("Sales Invoice for Payment", made["invoice"]), ("Service Act", made["act"]),
			("Counterparty Contract", made["contract"]), ("Bank Account", made["usd_account"]), ("Organization", self.org)):
			self.assertFalse(frappe.db.exists(doctype, name), (doctype, name))
		# the posted documents were cancelled, not left posted: no ledger entries of the removed documents
		self.assertEqual(frappe.db.count("Ledger Entry", {"document": ["in", [made["invoice"], made["act"]]]}), 0)
		# the non-demo counterparty stays and does not refer to the removed contract
		self.assertTrue(frappe.db.exists("Counterparty", made["retail"]))
		self.assertIsNone(frappe.db.get_value("Counterparty", made["retail"], "main_contract"))
		self.assertEqual(frappe.db.count("Counterparty Contract", {"organization": self.org}), 0)
		# the second reset (nothing to delete) and the third (generate + delete) pass
		demo.delete_demo(first_run.demo_provider())
		self.generate()
		demo.delete_demo(first_run.demo_provider())
		self.assertFalse(frappe.db.exists("Organization", self.org))

	def test_untagged_records_without_reference_to_the_demo_are_not_touched(self):
		"""T-3103: the preparation tags only records that refer to the demo data."""
		self.generate()
		other = frappe.get_doc({"doctype": "Counterparty", "counterparty_name": "Чужий " + frappe.generate_hash(length=6),
			"counterparty_kind": "legal_entity", "is_customer": 1}).insert(ignore_permissions=True)
		first_run.demo_prepare()
		self.assertNotIn(first_run.DEMO_TAG, frappe.db.get_value("Counterparty", other.name, "_user_tags") or "")

	def test_failed_delete_of_the_demo_raises_with_the_records_and_the_reason(self):
		"""T-3103 AC3: a record that cannot be deleted does not stop the others, and the reset raises with the reason."""
		self.generate()
		real = frappe.delete_doc

		def refuse(doctype, name, *args, **kwargs):
			if doctype == "Price Type":
				frappe.throw("blocked by a test")
			return real(doctype, name, *args, **kwargs)

		with patch.object(frappe, "delete_doc", refuse):
			with self.assertRaisesRegex(frappe.ValidationError, "Price Type .*blocked by a test"):
				demo.delete_demo(first_run.demo_provider())
		# the other catalogs were deleted in this run: the failure of one record did not stop the deletion
		self.assertEqual(demo.tagged(first_run.DEMO_TAG, "Counterparty"), [])
