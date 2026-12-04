# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for BUH-004: Register «Ledger Entry» (kind Accounting) and its indexes.

Source: tasks/бухоблік/BUH-004-ledger-entry-structure.md, docs/бухоблік/регістр-бухгалтерський.md.
"""

import importlib
import json
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

ENTRY_JSON = Path(__file__).resolve().parents[2] / "ledger" / "doctype" / "ledger_entry" / "ledger_entry.json"


def _load():
    assert ENTRY_JSON.is_file(), f"DocType definition is missing: {ENTRY_JSON}"
    return json.loads(ENTRY_JSON.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _load()["fields"]}


def _make_organization():
    try:
        from beeone_app.tests.factories.company import make_organization
    except ImportError as exc:
        raise AssertionError(
            "factory make_organization (KOM-005, DocType Organization) is not available: "
            "BUH-004 needs the Organization DocType"
        ) from None
    return make_organization()


def _account(code):
    from beeone_app.tests.factories.ledger import make_ledger_account
    if frappe.db.exists("Ledger Account", code):
        return frappe.get_doc("Ledger Account", code)
    return make_ledger_account(code=code)


class TestBuh004LedgerEntryStructure(HiveFirmTestCase):
    def _register(self):
        from beeone_app.ledger.chart import ensure_chart_of_accounts
        ensure_chart_of_accounts()
        self.assertTrue(frappe.db.exists("Register", "Ledger Entry"), "Register 'Ledger Entry' is missing")
        return frappe.get_doc("Register", "Ledger Entry")

    def test_register_kind_accounting(self):
        data = _load()
        self.assertEqual(data["name"], "Ledger Entry")
        self.assertEqual(data["module"].lower(), "ledger")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        reg = self._register()
        self.assertEqual(reg.register_kind, "Accounting")
        self.assertEqual(reg.registrar_type_field, "registrar_type")
        self.assertEqual(reg.registrar_field, "registrar")
        self.assertEqual(reg.line_no_field, "line_no")
        self.assertEqual(reg.date_field, "posting_date")
        self.assertEqual(reg.time_field, "posting_time")
        self.assertEqual(reg.totals, "Monthly turnovers")
        roles = {row.fieldname: (row.role, bool(row.restrict_rows)) for row in reg.fields}
        self.assertEqual(roles.get("organization"), ("Dimension", True))
        for name in ("account_dr", "account_cr", "currency_dr", "currency_cr"):
            self.assertEqual(roles.get(name), ("Dimension", False), name)
        for name in ("amount", "qty_dr", "qty_cr", "currency_amount_dr", "currency_amount_cr"):
            self.assertEqual(roles.get(name, (None,))[0], "Resource", name)

    def test_system_and_dimension_fields(self):
        f = _fields()
        expected = {
            "registrar_type": ("Link", "DocType"), "registrar": ("Dynamic Link", "registrar_type"),
            "line_no": ("Int", None), "posting_date": ("Date", None), "posting_time": ("Time", None),
            "organization": ("Link", "Organization"),
            "account_dr": ("Link", "Ledger Account"), "account_cr": ("Link", "Ledger Account"),
            "currency_dr": ("Link", "Currency"), "currency_cr": ("Link", "Currency"),
            "content": ("Data", None), "rule_code": ("Data", None), "is_manual": ("Check", None),
        }
        for name, (ftype, options) in expected.items():
            self.assertIn(name, f)
            self.assertEqual(f[name]["fieldtype"], ftype, name)
            if options:
                self.assertEqual(f[name].get("options"), options, name)
        self.assertTrue(f["registrar"].get("reqd"))
        self.assertTrue(f["posting_date"].get("reqd"))
        self.assertEqual(f["line_no"].get("length"), 6)
        self.assertEqual(f["content"].get("length"), 250)
        self.assertEqual(f["rule_code"].get("length"), 40)
        self.assertFalse(f["account_dr"].get("reqd"))
        self.assertFalse(f["account_cr"].get("reqd"))

    def test_all_subconto_fields(self):
        f = _fields()
        for side in ("dr", "cr"):
            for i in (1, 2, 3):
                v, k, t = f"subconto_{side}_{i}", f"subconto_{side}_kind_{i}", f"subconto_{side}_doctype_{i}"
                for name in (v, k, t):
                    self.assertIn(name, f)
                self.assertEqual(f[v]["fieldtype"], "Data", v)
                self.assertEqual(f[v].get("length"), 140, v)
                self.assertEqual(f[k]["fieldtype"], "Link", k)
                self.assertEqual(f[k].get("options"), "Subconto Kind", k)
                self.assertEqual(f[t]["fieldtype"], "Link", t)
                self.assertEqual(f[t].get("options"), "DocType", t)
        self.assertFalse([x for x in _load()["fields"] if x["fieldtype"] in ("Table", "Table MultiSelect")])

    def test_resource_fields(self):
        f = _fields()
        expected = {
            "amount": ("Currency", 2), "currency_amount_dr": ("Currency", 2), "currency_amount_cr": ("Currency", 2),
            "qty_dr": ("Float", 3), "qty_cr": ("Float", 3),
        }
        for name, (ftype, scale) in expected.items():
            self.assertIn(name, f)
            self.assertEqual(f[name]["fieldtype"], ftype, name)
            self.assertIn(str(f[name].get("precision")), (str(scale), "None") if ftype == "Currency" else (str(scale),), name)

    def test_indexes_exist(self):
        _fields()
        self.assertTrue(frappe.db.table_exists("Ledger Entry"), "table of Ledger Entry is missing")
        rows = frappe.db.sql(
            "select indexdef from pg_indexes where tablename = %s", ("tabLedger Entry",), as_dict=False
        )
        defs = [r[0].lower() for r in rows]
        for cols in (
            ("organization", "posting_date"), ("account_dr", "posting_date"),
            ("account_cr", "posting_date"), ("registrar_type", "registrar"),
        ):
            wanted = "(" + ", ".join(f'"{c}"' for c in cols) + ")"
            wanted_plain = "(" + ", ".join(cols) + ")"
            self.assertTrue(
                any(wanted in d or wanted_plain in d for d in defs),
                f"index on {cols} is missing; found {defs}",
            )

    def test_direct_insert_forbidden(self):
        org = _make_organization()
        dr, cr = _account("361"), _account("701")
        doc = frappe.get_doc({
            "doctype": "Ledger Entry", "registrar_type": "Ledger Operation", "registrar": "DIRECT-1",
            "posting_date": "2026-01-15", "organization": org.name if hasattr(org, "name") else org,
            "account_dr": dr.name, "account_cr": cr.name, "amount": 10,
        })
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists("Ledger Entry", {"registrar": "DIRECT-1"}))

    def test_organization_restrict_rows(self):
        data = _load()
        reading = [p["role"] for p in data.get("permissions", []) if p.get("read")]
        self.assertTrue(reading, "Ledger Entry must grant read to accounting roles")
        for p in data.get("permissions", []):
            for right in ("write", "create", "delete", "submit", "cancel"):
                self.assertFalse(p.get(right), f"direct right '{right}' must not be granted to {p['role']}")
        org_a, org_b = _make_organization(), _make_organization()
        a = org_a.name if hasattr(org_a, "name") else org_a
        b = org_b.name if hasattr(org_b, "name") else org_b
        dr, cr = _account("361"), _account("701")
        ea = make_entry = None
        from beeone_app.tests.factories.ledger import make_ledger_entry
        ea = make_ledger_entry(account_dr=dr.name, account_cr=cr.name, organization=a)
        eb = make_ledger_entry(account_dr=dr.name, account_cr=cr.name, organization=b)
        role = reading[0]
        if not frappe.db.exists("Role", role):
            frappe.get_doc({"doctype": "Role", "role_name": role}).insert(ignore_permissions=True)
        email = f"rls_{make_tag()}@example.com"
        frappe.get_doc({
            "doctype": "User", "email": email, "first_name": "Rls", "last_name": "Test", "roles": [{"role": role}],
        }).insert(ignore_permissions=True)
        frappe.get_doc({
            "doctype": "User Permission", "user": email, "allow": "Organization", "for_value": a,
        }).insert(ignore_permissions=True)
        previous = frappe.session.user
        frappe.set_user(email)
        try:
            names = frappe.get_list("Ledger Entry", pluck="name")
        finally:
            frappe.set_user(previous)
        self.assertIn(ea.name, names)
        self.assertNotIn(eb.name, names)

    def test_has_entries_sees_entries(self):
        from beeone_app.ledger import chart
        self.assertTrue(callable(getattr(chart, "has_entries", None)), "chart.has_entries is missing")
        a361, a362, a701 = _account("361"), _account("362"), _account("701")
        from beeone_app.tests.factories.ledger import make_ledger_entry
        self.assertFalse(chart.has_entries("361"))
        make_ledger_entry(account_dr="361", account_cr="701", organization=_org_name())
        self.assertTrue(chart.has_entries("361"))
        self.assertTrue(chart.has_entries("701"))
        self.assertFalse(chart.has_entries("362"))

    def test_registrar_required(self):
        from frappe.beeone.registers.record_set import register_write
        org = _org_name()
        dr, cr = _account("361"), _account("701")
        doc = frappe.get_doc({
            "doctype": "Ledger Entry", "posting_date": "2026-01-15", "organization": org,
            "account_dr": dr.name, "account_cr": cr.name, "amount": 10,
        })
        with register_write():
            with self.assertRaises(frappe.MandatoryError):
                doc.insert()


def _org_name():
    org = _make_organization()
    return org.name if hasattr(org, "name") else org
