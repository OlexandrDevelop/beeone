"""T-3122: демонабір `medium` проходить експрес-перевірку обліку без помилок.

Source of truth: docs/бухоблік/звіт-експрес-перевірка.md, docs/склад/регістр-запаси-на-складах.md,
docs/компанія/демодані.md (розділ «Експрес-перевірка демо»).

Інтеграційні перевірки йдуть на сайті з уже згенерованим демо (`bench beeone demo --app beeone_app --scale medium`),
без нього пропускаються; юніт-перевірки змін (місяці до початку обліку, списання спецодягу без витрат) — завжди.
"""

import datetime
import unittest
from unittest import mock

import frappe
from frappe.utils import getdate, today

from beeone_app.company.first_run import DEMO_TAG
from beeone_app.ledger import express_check

# Навмисні чернетки вітрини — єдині непроведені документи демо (див. specification «Непроведені документи демо»)
INTENTIONAL_DRAFTS = {
    "Express Waybill",  # ЕН у станах «чернетка», «створена», «в дорозі»…: проводки з'являються після вручення
    "Asset Disposal",  # одне «Проєкт списання зношеного майна»: проведення вивело б майно з експлуатації
    "Asset Revaluation",  # «Проєкт оцінки земельної ділянки»
    "Leased Asset Return",  # повернення першого орендованого активу ще не оформлено
    "Customer Return",  # повернення за відмовою від ЕН (delivery/basis.py): чернетка до оприбуткування товару
}


def has_demo() -> bool:
    return bool(frappe.db.exists("Organization", {"_user_tags": ["like", f"%{DEMO_TAG}%"]}))


class TestDemoExpressCheck(unittest.TestCase):
    def setUp(self):
        if not has_demo():
            self.skipTest("Потрібен сайт із демонабором medium (bench beeone demo --app beeone_app --scale medium)")
        self.org = frappe.db.get_value("Organization", {"_user_tags": ["like", f"%{DEMO_TAG}%"]}, "name")
        first = frappe.db.sql('select min(posting_date) from "tabLedger Entry" where organization = %s', self.org)[0][0]
        self.problems = express_check.run_checks(self.org, first, today())

    def _of(self, code):
        return [p for p in self.problems if p["code"] == code]

    def test_no_errors(self):
        errors = [p for p in self.problems if p["severity"] == express_check.SEVERITY_ERROR]
        self.assertEqual(errors, [], [f"{p['code']}: {p['message']}" for p in errors])

    def test_no_errors_for_the_whole_year(self):
        year = today()[:4]
        errors = [p for p in express_check.run_checks(self.org, f"{year}-01-01", f"{year}-12-31")
            if p["severity"] == express_check.SEVERITY_ERROR]
        self.assertEqual(errors, [], [f"{p['code']}: {p['message']}" for p in errors])

    def test_special_wear_writeoff_posted_without_entries_is_not_an_error(self):
        # дані демо: лот спецодягу списано при передачі повністю (unexpensed = 0), рахунка 029 у плані немає
        names = frappe.get_all("Special Wear Writeoff", filters={"docstatus": 1}, pluck="name")
        self.assertGreaterEqual(len(names), 5)
        self.assertEqual(self._of("no_entries"), [])

    def test_provisions_are_accrued_for_every_month_of_the_ledger(self):
        self.assertEqual(self._of("provisions_missing"), [])
        for kind in ("vacation", "doubtful_debts"):
            months = {
                getdate(d).strftime("%Y-%m")
                for d in frappe.get_all("Provision Accrual", filters={"organization": self.org, "docstatus": 1,
                    "operation_kind": kind}, pluck="posting_date")
            }
            # вересень, жовтень, листопад (завершені) і грудень (поточний, нарахування на останній день)
            self.assertGreaterEqual(len(months), 4, (kind, months))

    def test_account_23_has_no_credit_balance(self):
        from beeone_app.ledger.queries import balance

        total = sum(row["amount"] for row in balance(self.org, ["23"], today()))
        self.assertGreaterEqual(round(total, 2), 0)

    def test_stock_and_warehouse_balances_agree(self):
        from beeone_app.ai.tools import check_stock

        found = [p["message"] for p in check_stock(self.org)["problems"] if "Розбіжність" in p["message"]]
        self.assertEqual(found, [])

    def test_only_intentional_drafts_are_left_unposted(self):
        drafts = self._of("unposted_document")
        self.assertLessEqual(len(drafts), 20)
        self.assertEqual({p["document_type"] for p in drafts} - INTENTIONAL_DRAFTS, set())


class TestExpressCheckUnits(unittest.TestCase):
    def test_months_before_the_start_of_the_ledger_are_not_checked(self):
        def enabled(organization, date):
            return getdate(date) >= datetime.date(2026, 9, 1)

        with mock.patch("beeone_app.ledger.policy.ledger_enabled_on", side_effect=enabled):
            months = express_check._month_starts("2026-08-01", "2026-11-30", "ORG")
            every = express_check._month_starts("2026-08-01", "2026-11-30")
        self.assertEqual(months, [datetime.date(2026, 9, 1), datetime.date(2026, 10, 1), datetime.date(2026, 11, 1)])
        self.assertEqual(len(every), 4)

    def test_a_month_that_has_not_ended_by_today_is_not_closed_or_accrued(self):
        # the period asks for the whole of December, today is 26 December: December is open (closing, depreciation, provisions)
        with mock.patch("beeone_app.ledger.policy.ledger_enabled_on", return_value=True), mock.patch(
            "beeone_app.ledger.express_check.today", return_value="2026-12-26"
        ):
            ended = express_check._month_starts("2026-09-01", "2026-12-31", "ORG", ended=True)
            asked = express_check._month_starts("2026-09-01", "2026-12-31", "ORG")
        self.assertEqual(ended[-1], datetime.date(2026, 11, 1))
        self.assertEqual(asked[-1], datetime.date(2026, 12, 1))

    def test_writeoff_of_fully_expensed_lot_cannot_give_entries(self):
        # рядок 1: вартість 40, не списано 0 — запису немає; рядок 2: не списано 20 — Дт витрат Кт 39 на 20,00
        rows = [frappe._dict(parent="A", unexpensed=0), frappe._dict(parent="B", unexpensed=20)]
        with mock.patch("frappe.db.exists", return_value=False), mock.patch("frappe.get_all", return_value=rows):
            self.assertEqual(express_check._writeoffs_without_expense(["A", "B"]), {"A"})

    def test_off_balance_account_029_makes_the_writeoff_a_document_with_entries(self):
        with mock.patch("frappe.db.exists", return_value=True):
            self.assertEqual(express_check._writeoffs_without_expense(["A"]), set())
