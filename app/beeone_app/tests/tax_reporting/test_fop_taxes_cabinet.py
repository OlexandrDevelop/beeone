# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2898: the block «Стан у кабінеті ДПС» of the page «Податки»: the snapshot against reconcile(), the lock without
Premium, no HTTP on loading. The HTTP of the cabinet is mocked."""

import json
from unittest.mock import patch

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tax_reporting import cabinet_balance
from beeone_app.tax_reporting.integrations import dps_cabinet_info
from beeone_app.tax_reporting.page.fop_taxes import fop_taxes as page
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.tax_reporting import make_budget_settlement_entry, make_reporting_setting, make_tax_parameter

VALUES = {"min_wage": 8647, "living_wage": 3328, "ssc_rate": 22, "military_levy_ep12_share": 10,
          "military_levy_ep3_rate": 1, "ep1_rate": 10, "ep2_rate": 20, "ep3_rate_no_vat": 5, "ep3_rate_vat": 3}
SNAPSHOT = {"as_of": "2026-12-01", "rows": [
    {"budget_code": "18050400", "tax_name": "Єдиний податок", "accrued": 0, "paid": 0, "debt": 0, "overpayment": 100,
     "penalty": 3.5, "fine": 0},
    {"budget_code": "11011000", "tax_name": "Військовий збір", "accrued": 0, "paid": 0, "debt": 0, "overpayment": 0,
     "penalty": 0, "fine": 0},
]}


class TestFopTaxesCabinet(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(clear_settings_cache)
        for name, value in VALUES.items():
            if not frappe.db.exists("Tax Parameter", {"parameter": name, "valid_from": "2026-01-01",
                                                      "organization": ["is", "not set"]}):
                make_tax_parameter(parameter=name, value=value, valid_from="2026-01-01")
        self.org = make_organization(legal_entity_kind="individual_entrepreneur").name
        frappe.cache().delete_value(f"beeone_cabinet_balance:{self.org}")
        frappe.db.set_single_value("BeeOne Settings", "default_organization", self.org)
        clear_settings_cache()

    def setting(self, snapshot=SNAPSHOT, **extra):
        values = {"cabinet_balance": json.dumps(snapshot, ensure_ascii=False), **extra} if snapshot else extra
        return make_reporting_setting(organization=self.org, provider="dstu_server", **values)

    def test_rows_equal_reconcile(self):
        self.setting()
        cabinet = page.get_taxes(self.org, 2026)["cabinet"]
        self.assertEqual("2026-12-01", cabinet["as_of"])
        self.assertFalse(cabinet["locked"])
        self.assertEqual(cabinet_balance.reconcile(self.org), cabinet["rows"])
        self.assertEqual(2, len(cabinet["rows"]))
        self.assertIn("error", cabinet)

    def test_mismatch_row_has_hint(self):
        self.setting()
        cabinet = page.get_taxes(self.org, 2026)["cabinet"]
        row = next(r for r in cabinet["rows"] if r["budget_code"] == "18050400")
        self.assertEqual("mismatch", row["status"])
        self.assertEqual(-100, row["cabinet"])
        self.assertIn(cabinet_balance.HINT_PAID_MORE, row["hints"])

    def test_match_row(self):
        self.setting()
        cabinet = page.get_taxes(self.org, 2026)["cabinet"]
        row = next(r for r in cabinet["rows"] if r["budget_code"] == "11011000")
        self.assertEqual(("match", []), (row["status"], row["hints"]))

    def test_error_is_returned(self):
        self.setting(cabinet_balance_error="Кабінет недоступний")
        self.assertEqual("Кабінет недоступний", page.get_taxes(self.org, 2026)["cabinet"]["error"])

    def test_no_snapshot(self):
        self.setting(snapshot=None)
        cabinet = page.get_taxes(self.org, 2026)["cabinet"]
        self.assertEqual(([], None, False), (cabinet["rows"], cabinet["as_of"], cabinet["key_missing"]))

    def test_no_key(self):
        make_reporting_setting(organization=self.org, provider="other")
        cabinet = page.get_taxes(self.org, 2026)["cabinet"]
        self.assertTrue(cabinet["key_missing"])
        self.assertEqual([], cabinet["rows"])

    def test_basic_plan_is_locked_without_http(self):
        self.setting()
        with patch("beeone_app.company.fop_mode.fop_premium", return_value=False), \
                patch.object(cabinet_balance, "refresh") as refresh, \
                patch.object(cabinet_balance, "fetch") as fetch, \
                patch.object(cabinet_balance, "reconcile") as reconcile, \
                patch.object(dps_cabinet_info, "get") as http:
            cabinet = page.get_taxes(self.org, 2026)["cabinet"]
        self.assertTrue(cabinet["locked"])
        self.assertEqual([], cabinet["rows"])
        for mock in (refresh, fetch, reconcile, http):
            mock.assert_not_called()

    def test_loading_does_not_call_network(self):
        self.setting()
        with patch.object(dps_cabinet_info, "get") as http, patch.object(cabinet_balance, "fetch") as fetch:
            page.get_taxes(self.org, 2026)
        http.assert_not_called()
        fetch.assert_not_called()
