# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2870: Ф4 rows 4005 / 4010 — the turnovers of 44 marked «Зміна облікової політики» / «Виправлення помилки»
(П(С)БО 6 п. 4, 8–9); 4095 = 4000 + 4005 + 4010 + 4090."""

import frappe

from beeone_app.tax_reporting.forms import equity
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.ledger import make_ledger_entry, make_ledger_operation, make_ledger_policy


class TestEquityAdjustments(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name
        entry = lambda dr, cr, amount, day, **kw: make_ledger_entry(dr, cr, amount, self.org, day, **kw)  # noqa: E731
        entry("311", "401", 10000, "2025-12-20")
        entry("79", "441", 4000, "2026-12-31")
        entry("441", "671", 1000, "2026-12-31")                                 # dividends, unmarked
        entry("631", "441", 3000, "2026-06-10", equity_change_kind="Error Correction")
        entry("441", "685", 2000, "2026-07-10", equity_change_kind="Policy Change")

    def test_marked_turnovers_go_to_4010_and_4005_not_4290(self):
        m = equity.matrix(self.org, "2026-01-01", "2026-12-31")
        self.assertEqual(m["4010"]["retained"], 3)
        self.assertEqual(m["4005"]["retained"], -2)
        self.assertEqual(m["4290"]["total"], 0)
        self.assertEqual(m["4100"]["retained"], 4)
        self.assertEqual(m["4200"]["retained"], -1)

    def test_adjusted_balance(self):
        m = equity.matrix(self.org, "2026-01-01", "2026-12-31")
        for key in ("retained", "total"):
            self.assertEqual(m["4095"][key], m["4000"][key] + m["4005"][key] + m["4010"][key] + m["4090"][key])
        self.assertEqual(m["4095"]["retained"], 1)
        self.assertEqual(m["4300"]["total"], m["4095"]["total"] + m["4295"]["total"])
        self.assertEqual(m["4300"]["retained"], 4 - 1 + 1)

    def test_operation_flag_reaches_entries(self):
        meta = frappe.get_meta("Ledger Operation")
        self.assertIn("equity_change_kind", [f.fieldname for f in meta.fields])
        self.assertIn("equity_change_kind", [f.fieldname for f in frappe.get_meta("Ledger Entry").fields])

    def test_posted_operation_with_the_flag_goes_to_4010(self):
        org = make_organization().name
        make_ledger_policy(organization=org)
        doc = make_ledger_operation(
            organization=org, posting_date="2026-05-10", equity_change_kind="Error Correction",
            entries=[{"account_dr": "311", "account_cr": "441", "amount": 5000}])
        doc.submit()
        flags = frappe.get_all("Ledger Entry", filters={"registrar": doc.name}, pluck="equity_change_kind")
        self.assertEqual(flags, ["Error Correction"])
        m = equity.matrix(org, "2026-01-01", "2026-12-31")
        self.assertEqual((m["4010"]["retained"], m["4290"]["total"]), (5, 0))
        self.assertEqual(m["4095"]["total"], m["4000"]["total"] + m["4005"]["total"] + m["4010"]["total"] + m["4090"]["total"])

    def test_flag_requires_account_44(self):
        org = make_organization().name
        make_ledger_policy(organization=org)
        doc = make_ledger_operation(
            organization=org, equity_change_kind="Policy Change",
            entries=[{"account_dr": "311", "account_cr": "312", "amount": 5000}])
        with self.assertRaisesRegex(frappe.ValidationError, "лише на операцію з рахунком 44"):
            doc.submit()
