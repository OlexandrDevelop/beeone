# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2892: the debt and the overpayment from the cabinet of ДПС (snapshot, reconciliation with Budget Settlement).

Source: docs/звітність/стан-розрахунків-кабінет-дпс.md. The signing service and the HTTP are mocked.
"""

import json
import re
from unittest.mock import MagicMock, patch

import frappe
import requests

from beeone_app.tax_reporting import cabinet_balance, e_filing
from beeone_app.tax_reporting.integrations import dps_cabinet_info, sign_service
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.tax_reporting import make_budget_settlement_entry, make_reporting_setting

SECRET = "TopSecretKeyPassword"
RAW = [
    {"budget_code": "18050400", "tax_name": "Єдиний податок", "debt": 0, "overpayment": 100, "penalty": 3.5, "fine": 0},
    {"budget_code": "11011000", "tax_name": "Військовий збір", "debt": 2480, "overpayment": 0},
]
TWO_ROWS = [
    {"budget_code": "18050400", "debt": 0, "overpayment": 100},
    {"budget_code": "11011000", "debt": 2480, "overpayment": 0},
]


def clear_throttle(org):
    # a rollback reuses the names of the organizations, the redis key of the interval stays
    frappe.cache().delete_value(f"beeone_cabinet_balance:{org.name}")


def make_fop(**setting):
    org = make_organization(legal_entity_kind="individual_entrepreneur")
    make_reporting_setting(organization=org.name, provider="dstu_server", **setting)
    clear_throttle(org)
    return org


def register(org, charge_kind, accrued=0, paid=0):
    make_budget_settlement_entry(organization=org.name, charge_kind=charge_kind, accrued=accrued, paid=paid,
                                 tax_period=f"{frappe.utils.getdate().year}-01-01", date=frappe.utils.nowdate())


class TestAuthHeader(BeeOneTestCase):
    def test_signs_rnokpp_with_cades_bes_and_hides_password(self):
        org = make_fop()
        setting = e_filing.setting_of(org.name)
        key = sign_service.KepKey(b"key", SECRET)
        with patch.object(sign_service, "kep_key", return_value=key), \
                patch.object(sign_service.DstuServerSignature, "sign", return_value=b"SIGNED") as sign:
            header = dps_cabinet_info.auth_header(setting)
        self.assertEqual("U0lHTkVE", header)
        args = sign.call_args.args
        self.assertEqual((org.rnokpp.encode(), "CAdES-BES"), args[1:])
        self.assertIs(key, args[0])

    def test_failure_does_not_leak_password(self):
        org = make_fop()
        setting = e_filing.setting_of(org.name)
        failure = sign_service.SignatureError(f"bad key password {SECRET}")
        with patch.object(sign_service, "kep_key", return_value=sign_service.KepKey(b"key", SECRET)), \
                patch.object(sign_service.DstuServerSignature, "sign", side_effect=failure):
            with self.assertRaises(dps_cabinet_info.CabinetError) as ctx:
                dps_cabinet_info.auth_header(setting)
        self.assertNotIn(SECRET, str(ctx.exception))
        self.assertNotIn(SECRET, frappe.get_traceback())


class TestNormalize(BeeOneTestCase):
    def test_rows(self):
        rows = dps_cabinet_info.normalize({"rows": [{"budget_code": 18050400, "debt": "12.345", "fine": 1}]})
        self.assertEqual([{"budget_code": "18050400", "tax_name": "", "accrued": 0.0, "paid": 0.0, "debt": 12.35,
                           "overpayment": 0.0, "penalty": 0.0, "fine": 1.0}], rows)

    def test_unknown_format(self):
        for raw in ("text", {"a": 1}, [1, 2], [{"debt": 1}]):
            with self.assertRaises(dps_cabinet_info.CabinetError) as ctx:
                dps_cabinet_info.normalize(raw)
            self.assertIn("невідомому форматі", str(ctx.exception))


class TestReconcile(BeeOneTestCase):
    def snapshot(self, org, raw):
        with patch.object(dps_cabinet_info, "get", return_value=raw):
            return cabinet_balance.fetch(org.name)

    def test_all_match_and_mismatch(self):
        org = make_fop()
        register(org, "single_tax", paid=100)
        register(org, "military_levy", accrued=2480)
        self.snapshot(org, RAW)
        rows = cabinet_balance.reconcile(org.name)
        self.assertEqual(["match", "match"], [r["status"] for r in rows])
        self.assertEqual((-100.0, 0.0), (rows[0]["cabinet"], rows[0]["diff"]))
        self.assertEqual(3.5, rows[0]["penalty"])

    def test_paid_not_in_register(self):
        org = make_fop()
        register(org, "single_tax", paid=100)
        register(org, "military_levy", accrued=2480)
        raw = [{**TWO_ROWS[0], "overpayment": 5100}, TWO_ROWS[1]]
        self.snapshot(org, raw)
        single, levy = cabinet_balance.reconcile(org.name)
        self.assertEqual(("mismatch", -5000.0), (single["status"], single["diff"]))
        self.assertEqual(cabinet_balance.HINT_PAID_MORE, single["hints"][0])
        self.assertEqual("match", levy["status"])

    def test_unknown_code(self):
        org = make_fop()
        self.snapshot(org, [{"budget_code": "99999999", "debt": 1}])
        (row,) = cabinet_balance.reconcile(org.name)
        self.assertEqual("unknown", row["status"])


class TestRefresh(BeeOneTestCase):
    def test_base_plan_is_not_refused(self):
        """2026-12-15: the check of the debt in the cabinet is free: the base plan gets to the call of the cabinet."""
        from frappe.beeone import plan_limits

        org = make_fop()
        with patch.dict(frappe.conf, {"beeone_cloud": 1}), patch.object(plan_limits, "plan_name", return_value="Базовий"), \
                patch.object(cabinet_balance, "fetch", return_value=None) as fetch:
            cabinet_balance.refresh(org.name)
        fetch.assert_called_once_with(org.name)

    def test_other_provider(self):
        org = make_organization(legal_entity_kind="individual_entrepreneur")
        make_reporting_setting(organization=org.name)
        clear_throttle(org)
        with patch.object(requests, "get") as http:
            with self.assertRaises(frappe.ValidationError) as ctx:
                cabinet_balance.refresh(org.name)
        self.assertIn("КЕП на сервері", str(ctx.exception))
        http.assert_not_called()

    def test_timeout_keeps_snapshot_and_throttles(self):
        org = make_fop()
        previous = json.dumps({"as_of": "2026-01-01", "rows": []})
        name = e_filing.setting_of(org.name).name
        frappe.db.set_value("Reporting Setting", name, "cabinet_balance", previous)
        with patch.object(dps_cabinet_info, "auth_header", return_value="h"), \
                patch.object(requests, "get", side_effect=requests.Timeout) as http:
            result = cabinet_balance.refresh(org.name)
            cabinet_balance.refresh(org.name)
        self.assertEqual(1, http.call_count)
        self.assertTrue(result["error"])
        self.assertEqual(previous, frappe.db.get_value("Reporting Setting", name, "cabinet_balance"))
        self.assertTrue(frappe.db.get_value("Reporting Setting", name, "cabinet_balance_error"))


class TestProbe(BeeOneTestCase):
    def test_no_payer_codes(self):
        org = make_fop()
        raw = {"payer": {"tin": org.rnokpp, "edrpou": "12345678"}, "note": f"РНОКПП {org.rnokpp}", "rows": RAW}
        response = MagicMock(status_code=200)
        response.json.return_value = raw
        with patch.object(dps_cabinet_info, "auth_header", return_value="h"), patch.object(requests, "get", return_value=response):
            result = cabinet_balance.probe(org.name)
        text = json.dumps(result, ensure_ascii=False)
        self.assertIsNone(re.search(r"(?<!\d)\d{10}(?!\d)", text))
        self.assertNotIn("12345678", text)
        self.assertIn("18050400", text)
