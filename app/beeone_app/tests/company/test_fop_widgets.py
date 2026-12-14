# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2887: the desktop «Мій ФОП» — six widgets (docs/фоп/режим-фоп.md §6.1) against the sources they stand for."""

from unittest.mock import patch

import frappe
from frappe.beeone import shell
from frappe.utils import add_days, flt, getdate, nowdate

from beeone_app.company.settings import clear_settings_cache
from beeone_app.desk_widgets import fop
from beeone_app.tax_reporting import fop_taxes
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization, make_user
from beeone_app.tests.factories.tax_reporting import make_tax_book_entry, make_tax_parameter
from beeone_app.tests.reports.dataset import make_report_policy

ORDER = ["actions", "income", "limit", "due", "reports", "receipts"]
VALUES = {"min_wage": 8647, "living_wage": 3328, "ssc_rate": 22, "military_levy_ep12_share": 10,
          "military_levy_ep3_rate": 1, "ep1_rate": 10, "ep2_rate": 20, "ep3_rate_no_vat": 5, "ep3_rate_vat": 3,
          "ep1_income_limit": 1444000, "ep2_income_limit": 7211000, "ep3_income_limit": 10091000}


class TestFopWidgets(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(clear_settings_cache)
        self.today = getdate(nowdate())
        self.org = make_organization(legal_entity_kind="individual_entrepreneur").name
        for name, value in VALUES.items():
            if not frappe.db.exists("Tax Parameter", {"parameter": name, "valid_from": "2026-01-01",
                                                      "organization": ["is", "not set"]}):
                make_tax_parameter(parameter=name, value=value, valid_from="2026-01-01")
        make_report_policy(organization=self.org, tax_system="simplified_3", vat_payer=0, ssc_self_payer=1,
                           single_tax_rate=5, ssc_base_kind="minimum")
        self.set_options(default_organization=self.org)

    def set_options(self, **values):
        for name, value in values.items():
            frappe.db.set_single_value("BeeOne Settings", name, value)
        clear_settings_cache()

    def quarter_start(self):
        return self.today.replace(month=3 * ((self.today.month - 1) // 3) + 1, day=1)

    # ------------------------------------------------------------------ the default desktop

    def test_fop_mode_gives_six_widgets_in_order_to_a_new_user(self):
        user = make_user(roles=["Адміністратор"]).name
        self.set_options(use_fop_mode=1)
        types = [w["type"] for w in shell.widget_catalog(user)["default"]]
        self.assertEqual([f"beeone_app.fop_{name}" for name in ORDER], types)
        registered = {t["type"] for t in shell.widget_catalog(user)["types"]}
        self.assertTrue(set(types) <= registered)

    def test_manager_and_system_manager_get_the_set_too(self):
        self.set_options(use_fop_mode=1)
        for role in ("Керівник", "System Manager"):
            user = make_user(roles=[role]).name
            self.assertEqual(6, len([w for w in shell.widget_catalog(user)["default"] if "fop_" in w["type"]]))

    def test_without_fop_mode_there_is_no_fop_set(self):
        self.set_options(use_fop_mode=0)
        user = make_user(roles=["Адміністратор"]).name
        self.assertEqual([], [w for w in shell.widget_catalog(user)["default"] if "fop_" in w["type"]])
        self.assertEqual([], [w for w in shell.widget_catalog("Administrator")["default"] if "fop_" in w["type"]])

    # ------------------------------------------------------------------ income

    def test_income_sums_the_quarter_in_hryvnias(self):
        start = self.quarter_start()
        make_tax_book_entry(organization=self.org, entry_date=start, amount=1000)
        make_tax_book_entry(organization=self.org, entry_date=start, amount=flt(500 * 41.00, 2))  # 500 USD at 41,00
        make_tax_book_entry(organization=self.org, entry_date=start, entry_kind="non_income", amount=777)
        make_tax_book_entry(organization=self.org, entry_date=add_days(start, -1), amount=300)  # the previous quarter
        data = fop.income()
        self.assertEqual(21500.00, data["quarter"])
        self.assertEqual(300.0, data["previous"])
        self.assertEqual(21500.00 + (300.0 if start.year == add_days(start, -1).year else 0), data["year"])
        self.assertEqual(12, len(data["months"]))
        self.assertEqual(21500.00, data["months"][start.month - 1])

    def test_income_without_organization_is_empty(self):
        self.set_options(default_organization=None)
        with patch.object(fop, "organization", return_value=None):
            self.assertEqual({"empty": 1}, fop.income())

    # ------------------------------------------------------------------ limit

    def test_limit_levels(self):
        for share, level in ((79.9, "ok"), (0, "ok"), (80.0, "warning"), (95.0, "warning"), (95.1, "danger"), (120, "danger")):
            with self.subTest(share=share):
                self.assertEqual(level, fop.level(share))
        self.assertIsNone(fop.level(None))

    def test_limit_widget_takes_the_share_of_the_group_limit(self):
        cap = flt(frappe.get_attr("beeone_app.finance.report.income_expense_cash_report.limits.get_income_limit")(self.org, self.today))
        self.assertTrue(cap)
        for share, level in ((79.9, "ok"), (80.0, "warning"), (95.1, "danger")):
            with self.subTest(share=share):
                frappe.db.delete("Tax Book Entry", {"organization": self.org})
                make_tax_book_entry(organization=self.org, entry_date=self.today, amount=round(cap * share / 100, 2))
                data = fop.limit()
                self.assertEqual(share, data["share"])
                self.assertEqual(level, data["level"])
                self.assertEqual(cap, data["limit"])
        self.assertIn("291.4", data["hint"])

    # ------------------------------------------------------------------ due

    def test_due_equals_the_obligations_of_the_same_date(self):
        make_tax_book_entry(organization=self.org, entry_date=self.today.replace(month=1, day=10), amount=148000)
        expected = sorted([r for r in fop_taxes.obligations(self.org, self.today.year, self.today) if r["due"] > 0],
                          key=lambda r: (r["deadline"], r["charge_kind"]))
        data = fop.due()
        self.assertEqual([r["due"] for r in expected[:3]], [i["amount"] for i in data["items"]])
        self.assertEqual([str(r["deadline"]) for r in expected[:3]], [i["deadline"] for i in data["items"]])
        self.assertEqual(flt(sum(r["due"] for r in expected), 2), data["total"])
        self.assertEqual("fop-taxes", data["route"])
        self.assertTrue(data["items"][0]["label"].startswith(("ЄП", "ВЗ", "ЄСВ")))

    # ------------------------------------------------------------------ actions, reports, receipts

    def test_actions_offer_the_bank_only_until_it_is_connected(self):
        with patch("beeone_app.money.bank_exchange.settings.find_rule", return_value=None):
            keys = [a["key"] for a in fop.actions()["items"]]
        self.assertEqual(["invoice", "income", "bank", "reports"], keys)
        frappe.db.set_value("Organization", self.org, "main_bank_account", None)
        with patch("beeone_app.money.bank_exchange.settings.find_rule", return_value="Rule"):
            data = fop.actions()
        self.assertEqual(["invoice", "income", "reports"], [a["key"] for a in data["items"]])
        self.assertEqual(["fop-invoice", "fop-income", "fop-reports"], [a["route"] for a in data["items"]])

    def test_reports_shows_the_first_row_of_the_calendar(self):
        data = fop.reports()
        self.assertTrue(data.get("title") or data.get("empty"))
        if data.get("title"):
            self.assertGreaterEqual(getdate(data["deadline"]), self.today)
            self.assertEqual("fop-reports", data["route"])

    def test_receipts_are_the_last_ten_with_the_mark(self):
        for i in range(12):
            make_tax_book_entry(organization=self.org, entry_date=add_days(self.today, -i), amount=10 + i,
                                entry_kind="non_income" if i == 0 else "income")
        make_tax_book_entry(organization=self.org, entry_date=self.today, entry_kind="expense", amount=5)
        items = fop.receipts()["items"]
        self.assertEqual(10, len(items))
        self.assertEqual(str(self.today), items[0]["date"])
        self.assertEqual([0] + [1] * 9, [i["income"] for i in items])
        self.assertEqual(10.0, items[0]["amount"])

    def test_widget_data_goes_through_the_shell(self):
        self.set_options(use_fop_mode=1)
        result = shell.widget_data([{"id": "a", "type": "beeone_app.fop_actions"}, {"id": "l", "type": "beeone_app.fop_limit"}])
        self.assertIn("items", result["a"])
        self.assertNotIn("error", result["l"])
