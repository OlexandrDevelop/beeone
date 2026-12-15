# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2886: the wizard step «Як вам зручніше?» (simple FOP mode) and the council rate of the single tax of groups 1–2."""

import secrets
from unittest.mock import patch

import frappe

from beeone_app.company import first_run
from beeone_app.company.tax_parameters import tax_parameter
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_iban, make_rnokpp

STEP = "beeone_app.fop_mode"
SWITCHED = ("use_vat_accounting", "use_payroll", "use_fixed_assets", "use_retail", "use_crm", "use_production")


def _prepare(case):
	"""Patches of a first-run test: an empty base, no commit, no migrate, the answers cleared, an ordinary site."""
	frappe.set_user("Administrator")
	for target, value in ((first_run, "_empty"), (frappe.db, "commit"), ("beeone_app.hooks", "run_after_migrate")):
		p = patch(target, value) if isinstance(target, str) else patch.object(target, value)
		mock = p.start()
		case.addCleanup(p.stop)
		if value == "_empty":
			mock.return_value = True
	frappe.db.set_default(first_run.ANSWERS_KEY, None)
	# an ordinary site: no plan of a sole proprietor in the site config of the test site
	conf = patch.dict(frappe.conf, {"beeone_fop_signup": 0, "beeone_plan": ""})
	conf.start()
	case.addCleanup(conf.stop)


class TestFopFirstRun(BeeOneTestCase):
	def setUp(self):
		super().setUp()
		_prepare(self)

	def _values(self, **values):
		while True:
			code = make_rnokpp(secrets.randbelow(2_000_000))
			if not frappe.db.exists("Organization", {"rnokpp": code}):
				break
		data = {"kind": "individual_entrepreneur", "title": "ФОП " + frappe.generate_hash(length=6), "code": code,
			"proprietor_name": "Петренко Петро Петрович", "tax_system": "simplified_3", "vat_payer": 0,
			"accounting_start_date": str(frappe.db.get_single_value("BeeOne Settings", "accounting_start_date")
				or frappe.utils.get_first_day(frappe.utils.nowdate())),
			"warehouse": "Склад " + frappe.generate_hash(length=6), "department": "Офіс " + frappe.generate_hash(length=6),
			"cash_box": "Каса", "iban": make_iban("300001", secrets.randbelow(10**19)),
			"options": list(SWITCHED)}
		data.update(values)
		return data

	def _needed(self):
		from frappe.beeone import setup

		return [s["id"] for s in setup._needed_steps()]

	def test_simple_mode_switches_options_off(self):
		first_run.create(self._values(mode="simple"))
		self.assertEqual(frappe.db.get_single_value("BeeOne Settings", "use_fop_mode"), 1)
		for option in SWITCHED:
			self.assertEqual(frappe.db.get_single_value("BeeOne Settings", option), 0, option)

	def test_full_mode_keeps_ordinary_menu(self):
		first_run.create(self._values(mode="Повний облік"))
		self.assertEqual(frappe.db.get_single_value("BeeOne Settings", "use_fop_mode"), 0)
		self.assertEqual(frappe.db.get_single_value("BeeOne Settings", "use_payroll"), 1)

	def test_step_needed_only_for_simplified_fop_without_vat(self):
		self.assertNotIn(STEP, self._needed())
		first_run.save_answers({"kind": "ФОП", "title": "ФОП Х", "code": self._values()["code"],
			"proprietor_name": "Іваненко Іван"})
		first_run.save_answers({"tax_system": first_run.TAX_LABELS["simplified_3"], "vat_payer": 0})
		self.assertIn(STEP, self._needed())
		first_run.save_answers({"vat_payer": 1, "vat_number": "1234567890"})
		self.assertNotIn(STEP, self._needed())
		frappe.db.set_default(first_run.ANSWERS_KEY, None)
		first_run.save_answers({"kind": "legal_entity", "title": "ТОВ Х", "code": first_run.DEMO["code"]})
		self.assertNotIn(STEP, self._needed())

	def test_council_rate_creates_organization_parameter(self):
		start = self._values()["accounting_start_date"]
		created = first_run.create(self._values(tax_system="simplified_2", council_rate=15, mode="simple"))
		self.assertEqual(tax_parameter("ep2_rate", created["organization"], start), 15)
		self.assertEqual(frappe.db.get_value("Tax Parameter", {"organization": created["organization"],
			"parameter": "ep2_rate"}, "comment"), "Рішення місцевої ради")

	def test_council_rate_above_limit_points_to_field(self):
		values = self._values(tax_system="simplified_2", council_rate=25)
		self.assertEqual(list(first_run.check_answers(values)), ["council_rate"])
		with self.assertRaises(frappe.ValidationError):
			first_run.create(values)

	def test_ep_rate_override_for_organization_is_allowed(self):
		org = frappe.get_doc({"doctype": "Tax Parameter", "parameter": "ep2_rate", "valid_from": "2001-01-01",
			"value": 12, "organization": frappe.get_all("Organization", pluck="name", limit=1)[0]})
		org.insert(ignore_permissions=True)
		self.assertTrue(org.name)


class TestFopSignupStep(BeeOneTestCase):
	"""2026-12-15: a site of a sole proprietor (plan «ФОП…» or `beeone_fop_signup`) asks one step «Ваш ФОП»."""

	def setUp(self):
		super().setUp()
		_prepare(self)

	_needed = TestFopFirstRun._needed

	def test_one_step_instead_of_the_company_steps(self):
		with patch.dict(frappe.conf, {"beeone_fop_signup": 1}):
			needed = self._needed()
		self.assertIn("beeone_app.fop_start", needed)
		for gone in ("beeone_app.organization", "beeone_app.taxes", STEP, "beeone_app.places", "beeone_app.options"):
			self.assertNotIn(gone, needed)
		self.assertNotIn("beeone_app.fop_start", self._needed())

	def test_plan_name_marks_a_sole_proprietor(self):
		from frappe.beeone import plan_limits

		with patch.object(plan_limits, "plan_name", return_value="ФОП Преміум"):
			self.assertTrue(first_run.fop_signup())
		with patch.object(plan_limits, "plan_name", return_value="Бізнес"):
			self.assertFalse(first_run.fop_signup())

	def test_save_makes_the_simple_fop(self):
		code = make_rnokpp(secrets.randbelow(10**8))
		name = "Коваленко" + frappe.generate_hash(length=5)
		first_run.fop_save({"proprietor_name": f"{name}  Олена Петрівна", "code": code,
			"group": first_run.FOP_GROUPS["simplified_3"], "accounting_start_date": "2026-01-01"})
		org = frappe.db.get_value("Organization", {"rnokpp": code}, ["title", "proprietor_name", "legal_entity_kind"], as_dict=True)
		self.assertEqual(f"ФОП {name} Олена Петрівна", org.title)
		self.assertEqual("individual_entrepreneur", org.legal_entity_kind)
		self.assertEqual(frappe.db.get_single_value("BeeOne Settings", "use_fop_mode"), 1)

	def test_check_points_at_the_field(self):
		errors = first_run.fop_check({"proprietor_name": "Х", "code": "123", "group": first_run.FOP_GROUPS["simplified_3"],
			"accounting_start_date": "2026-01-01"})
		self.assertIn("code", errors)
