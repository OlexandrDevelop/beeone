# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2731: the first run of an empty base — the wizard and the demo data (docs/адміністрування/перший-запуск.md).

The shared test site is not empty: «the base is empty» is patched, and the commits of the server methods are switched
off so that the tearDown rollback removes everything. `run_after_migrate` (the predefined elements a base without
`migrate` lacks) is skipped: the test site is migrated. The screen, the wizard page and the demo job are the core's
(`frappe.beeone.setup`); the app gives the steps (`beeone_setup_steps`) and the demo provider (`beeone_demo`).
"""

import secrets
from decimal import Decimal
from unittest.mock import patch

import frappe

from beeone_app.company import first_run
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_edrpou, make_iban, make_rnokpp


def _d(value) -> Decimal:
	return Decimal(str(value or 0))


class TestFirstRun(BeeOneTestCase):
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

	def _code(self):
		while True:
			code = make_edrpou(secrets.randbelow(2_000_000))
			if not frappe.db.exists("Organization", {"edrpou": code}):
				return code

	def _values(self, **values):
		data = {"kind": "legal_entity", "title": "ТОВ Перший запуск " + frappe.generate_hash(length=6),
			"code": self._code(), "tax_system": "general", "vat_payer": 1, "vat_number": "123456789012",
			# the shared site has posted documents: its start of accounting stays
			"accounting_start_date": str(frappe.db.get_single_value("BeeOne Settings", "accounting_start_date")
				or frappe.utils.get_first_day(frappe.utils.nowdate())),
			"warehouse": "Склад " + frappe.generate_hash(length=6), "department": "Офіс " + frappe.generate_hash(length=6),
			"cash_box": "Каса", "iban": make_iban("300001", secrets.randbelow(10**19)), "options": ["use_payroll"]}
		data.update(values)
		return data

	def test_steps_and_demo_provider_are_plugged_in(self):
		from frappe.beeone import demo, setup

		ids = [step["id"] for step in setup.get_steps()]
		mine = ["beeone_app.organization", "beeone_app.taxes", "beeone_app.fop_mode", "beeone_app.start", "beeone_app.places", "beeone_app.options"]
		self.assertEqual([i for i in ids if i.startswith("beeone_app.")], mine)
		self.assertLess(ids.index("frappe.regional"), ids.index(mine[0]))
		self.assertEqual([s["id"] for s in setup._needed_steps() if s["id"] in mine], [i for i in mine if i != "beeone_app.fop_mode"])
		with patch.object(first_run, "_empty", return_value=False):
			self.assertFalse([s for s in setup._needed_steps() if s["id"] in mine], "a base with an organization needs no steps")
		provider = demo.get_providers()["beeone_app"]
		self.assertEqual((provider["tag"], provider["root_doctype"]), ("beeone-demo", "Organization"))
		self.assertIn("postgres", provider["databases"])

	def test_step_errors_point_to_fields(self):
		self.assertEqual(first_run.check_answers({**self._values(), "code": "1234"}), {"code": "ЄДРПОУ має містити 8 цифр"})
		self.assertEqual(first_run.check_answers(self._values(vat_number="1")), {"vat_number": "ІПН платника ПДВ має містити 10 або 12 цифр"})
		# an error of an earlier step (no name of the organization yet): the error of the whole step
		self.assertEqual(list(first_run.check_answers({"vat_payer": 1, "vat_number": "1"})), [""])
		self.assertEqual(first_run.check_answers(self._values()), {})
		# the steps keep the answers; the select labels map to values
		first_run.save_answers({"kind": "ФОП", "title": "ФОП Тест", "code": make_rnokpp(312345678), "proprietor_name": "Тест Т. Т."})
		self.assertEqual(first_run.load_answers()["kind"], "ФОП")
		self.assertEqual(first_run._merged()["kind"], "individual_entrepreneur")

	def test_wizard_checks(self):
		cases = (
			({"title": " "}, "Вкажіть назву організації"),
			({"code": "1234"}, "ЄДРПОУ має містити 8 цифр"),
			({"kind": "individual_entrepreneur", "code": make_rnokpp(312345678)}, "Вкажіть ПІБ підприємця"),
			({"kind": "individual_entrepreneur", "code": "123"}, "РНОКПП має містити 10 цифр"),
			({"tax_system": "simplified_2"}, "Юридична особа не може бути платником єдиного податку 1–2 групи"),
			({"vat_number": "12"}, "ІПН платника ПДВ має містити 10 або 12 цифр"),
			({"options": ["use_everything"]}, "Невідомі можливості: use_everything"),
			({"vat_return_periodicity": "quarter"}, "Квартальна декларація з ПДВ доступна лише платникам єдиного податку 3 групи"),
		)
		for values, message in cases:
			with self.subTest(message=message):
				with self.assertRaises(frappe.ValidationError) as caught:
					first_run.validate(self._values(**values))
				self.assertIn(message, str(caught.exception))
		with self.assertRaises(frappe.ValidationError):
			first_run.validate(self._values(iban="UA000000000000000000000000000"))
		fop = first_run.validate(self._values(kind="individual_entrepreneur", code=make_rnokpp(312345678),
			proprietor_name="Іваненко І. І.", tax_system="simplified_3", vat_payer=0))
		self.assertIsNone(fop.vat_number)
		self.assertEqual(fop.single_tax_rate, 5)
		self.assertIn("use_payroll", fop.options)
		self.assertIn("use_vat_accounting", first_run.validate(self._values()).options)

	def test_not_empty_base_is_refused(self):
		with patch.object(first_run, "_empty", return_value=False):
			with self.assertRaises(frappe.ValidationError) as caught:
				first_run.demo_generate({}, 42)
			self.assertIn("Демодані завантажуються лише в порожню базу", str(caught.exception))
			with self.assertRaises(frappe.ValidationError) as caught:
				first_run.validate(self._values())
			self.assertIn("Перший запуск уже виконано", str(caught.exception))

	def test_wizard_then_receipt_and_sale_post(self):
		"""AC: after the wizard a purchase receipt and a sale are posted without other settings."""
		from beeone_app.company.settings import get_setting

		created = frappe._dict(first_run.create(self._values()))
		self.assertEqual(get_setting("default_organization"), created.organization)
		self.assertEqual(get_setting("default_warehouse"), created.warehouse)
		self.assertTrue(get_setting("use_payroll"))
		self.assertTrue(get_setting("use_vat_accounting"))
		self.assertEqual(frappe.db.get_value("Organization", created.organization, "main_bank_account"), created.bank_account)
		policy = frappe.db.get_value("Accounting Policy", {"organization": created.organization},
			["tax_system", "vat_payer", "cost_method"], as_dict=True)
		self.assertEqual((policy.tax_system, policy.vat_payer, policy.cost_method), ("general", 1, "fifo"))

		# the demo posts the same documents for the organization of the wizard
		demo = first_run._Demo(created)
		demo.catalogs()
		receipt = demo.receipt(0, "09:00:00", demo.suppliers[0], [(0, 10)])
		sale = demo.shipment(0, "10:00:00", demo.customers[0], [(0, 4)])
		for doc in (receipt, sale):
			self.assertEqual(doc.docstatus, 1)
			self.assertTrue(frappe.db.exists("Ledger Entry", {"registrar_type": doc.doctype, "registrar": doc.name}),
				f"{doc.doctype} has no ledger entries")
		cost = frappe.db.get_value("Ledger Entry", {"registrar": sale.name, "account_dr": "902"}, "amount")
		self.assertEqual(_d(cost), Decimal("480"))  # 4 × 120 by FIFO

	def test_demo_data_fill_reports(self):
		"""AC: the demo data: the trial balance is balanced, the stock balance and the sales report are not empty."""
		from frappe.desk.query_report import run

		unique = {k: v for k, v in self._values().items() if k in ("code", "title", "warehouse", "department", "iban",
			"accounting_start_date")}
		with patch.dict(first_run.DEMO, unique):
			result = first_run.demo_generate({}, 42)
		self.assertTrue(first_run.demo_check(result)["ok"], first_run.demo_check(result))
		documents, org = result["documents"], result["organization"]
		self.assertIn(first_run.DEMO_TAG, frappe.db.get_value("Organization", org, "_user_tags") or "")
		self.assertIn(first_run.DEMO_TAG, frappe.db.get_value("Sales Shipment", documents[2]["name"], "_user_tags") or "")
		kinds = [d["doctype"] for d in documents]
		for doctype, count in (("Purchase Receipt", 2), ("Sales Shipment", 3), ("Bank Receipt", 2), ("Cash Receipt", 1),
			("Bank Payment", 2), ("Hire Transfer Dismissal", 1), ("Payroll Accrual", 1)):
			self.assertEqual(kinds.count(doctype), count, doctype)
		for d in documents:
			self.assertEqual(frappe.db.get_value(d["doctype"], d["name"], "docstatus"), 1, d["name"])
		start, end = str(frappe.utils.get_first_day(frappe.utils.nowdate())), frappe.utils.nowdate()
		trial = run("Ledger Trial Balance", filters={"organization": org, "from_date": start, "to_date": end})["result"]
		top = [r for r in trial if isinstance(r, dict) and not r.get("indent") and r.get("account_code")]
		self.assertEqual(round(sum(_d(r["turnover_dr"]) for r in top), 2), round(sum(_d(r["turnover_cr"]) for r in top), 2))
		balances = {r["account_code"]: _d(r["closing_dr"]) - _d(r["closing_cr"]) for r in top}
		self.assertEqual(balances["28"], Decimal("12810"))
		self.assertGreater(balances["31"], 0)  # the bank: customers' payments are more than the payments to suppliers
		stock = run("Stock Balance Report", filters={"organization": org, "date_from": start, "date_to": end})["result"]
		self.assertTrue(stock, "the stock balance is empty")
		sales = run("Sales Report", filters={"organization": org, "date_from": start, "date_to": end})["result"]
		self.assertTrue(sales, "the sales report is empty")
