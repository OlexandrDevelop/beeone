"""T-2900: the mobile screen «Мій ФОП» — first in the FOP mode, figures of `desk_widgets/fop.py`, locked without the right."""

import frappe
from frappe.utils import getdate, nowdate

from beeone_app.company.settings import clear_settings_cache
from beeone_app.desk_widgets import fop
from beeone_app.mobile import screens
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.company.test_fop_widgets import VALUES
from beeone_app.tests.factories.company import make_organization, make_user
from beeone_app.tests.factories.tax_reporting import make_tax_book_entry, make_tax_parameter
from beeone_app.tests.reports.dataset import make_report_policy


class TestFopMobile(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, "Administrator")
        self.addCleanup(clear_settings_cache)
        self.today = getdate(nowdate())
        self.org = make_organization(legal_entity_kind="individual_entrepreneur").name
        for name, value in VALUES.items():
            if not frappe.db.exists("Tax Parameter", {"parameter": name, "valid_from": "2026-01-01",
                                                      "organization": ["is", "not set"]}):
                make_tax_parameter(parameter=name, value=value, valid_from="2026-01-01")
        make_report_policy(organization=self.org, tax_system="simplified_3", vat_payer=0, ssc_self_payer=1,
                           single_tax_rate=5, ssc_base_kind="minimum")
        self.set_options(default_organization=self.org, use_fop_mode=1)

    def set_options(self, **values):
        for name, value in values.items():
            frappe.db.set_single_value("BeeOne Settings", name, value)
        clear_settings_cache()

    def test_fop_mode_puts_the_screen_first(self):
        first = screens.screens()[0]
        self.assertEqual(
            {"id": "fop", "label": "Мій ФОП", "tab": "today", "data": "beeone_app.mobile.screens.fop_screen",
             "requires": "Tax Book Entry"}, first)

    def test_without_fop_mode_the_list_is_unchanged(self):
        self.set_options(use_fop_mode=0)
        self.assertEqual(["today", "money", "sales", "approvals", "debts"], [s["id"] for s in screens.screens()])

    def test_figures_equal_the_widget_functions(self):
        make_tax_book_entry(organization=self.org, entry_date=self.today, amount=12345)
        blocks = screens.fop_screen()["blocks"]
        income, limit, due = fop.income(), fop.limit(), fop.due()
        kpis = next(b for b in blocks if b["type"] == "kpis")
        self.assertEqual([income["quarter"], income["year"]], [i["value"] for i in kpis["items"]])
        kpi = next(b for b in blocks if b["type"] == "kpi" and b["label"].startswith("Ліміт"))
        self.assertEqual(f"{limit['share']:g}%", kpi["text"])
        listing = next(b for b in blocks if b["type"] == "list")
        self.assertEqual([i["amount"] for i in due["items"]], [i["value"] for i in listing["items"][:-1]])
        pay = listing["items"][-1]
        self.assertEqual((due["total"], "/app/fop-taxes"), (pay["value"], pay["href"]))
        self.assertFalse([b for b in blocks if b["type"] == "locked"])

    def test_without_the_right_the_block_is_locked(self):
        frappe.set_user(make_user(roles=["Ініціатор"]).name)
        blocks = screens.fop_screen()["blocks"]
        self.assertEqual(4, len([b for b in blocks if b["type"] == "locked"]))
        self.assertEqual(blocks, [b for b in blocks if b["type"] == "locked"])
