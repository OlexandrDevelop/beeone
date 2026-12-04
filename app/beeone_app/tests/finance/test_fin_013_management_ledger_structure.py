# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for FIN-013: Register «Management Entry» (Accounting) and the totals «Management Totals».

Source of truth: docs/фінанси/регістр-управлінський.md («Призначення», «Структура», «Хто пише»,
«Підсумки та продуктивність»). Where the task text differs from the docs, the docs win (listed in the handoff):
- the task names the accounts `account_debit` / `account_credit`; the docs: `debit_account` / `credit_account`;
- the docs add the subconto type fields `subconto_debit_type_1…3` / `subconto_credit_type_1…3` (Dynamic Link
  options), the service fields `registrar_type`/`registrar`, `posting_date` (Datetime) and `content` (Data 250);
- the columns of Management Totals are not named in the docs (only the key: month, organization, account,
  subconto 1–3, currency): the tests read them from the `beeone_accounting_totals` mapping, not by fixed names.
Not covered here (other tasks): the rules «document → entries», the single-entry normalization of the platform.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

ENTRY = "Management Entry"
TOTALS = "Management Totals"
APP = Path(__file__).resolve().parents[2]
ENTRY_JSON = APP / "finance" / "doctype" / "management_entry" / "management_entry.json"
TOTALS_JSON = APP / "finance" / "doctype" / "management_totals" / "management_totals.json"
UK_CSV = APP / "finance" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)
READ_ROLES = ["Бухгалтер-обліковець", "Керівник"]
NO_READ_ROLES = ["Менеджер з продажу"]
SIDES = ("debit", "credit")


def _load(path):
    assert path.is_file(), f"DocType definition is missing: {path}"
    return json.loads(path.read_text(encoding="utf-8"))


def _fields(path=ENTRY_JSON):
    return {f["fieldname"]: f for f in _load(path)["fields"]}


def _register():
    assert frappe.db.exists("Register", ENTRY), f"Register '{ENTRY}' is missing"
    return frappe.get_doc("Register", ENTRY)


def _entry(**values):
    from beeone_app.tests.factories.finance import make_management_entry

    return make_management_entry(**values)


def _organization():
    from beeone_app.tests.factories.company import make_organization

    return make_organization().name


def _account(**values):
    from beeone_app.tests.factories.finance import make_management_account

    return make_management_account(**values).name


def _mapping():
    """The column mapping of the totals hook for the register (module-level, dotted path of a function)."""
    hooks = frappe.get_hooks("beeone_accounting_totals")
    value = hooks.get(ENTRY) if isinstance(hooks, dict) else None
    if isinstance(value, list):
        value = value[-1] if value else None
    assert value, f"hook beeone_accounting_totals has no entry for '{ENTRY}'"
    if callable(value):
        return value()
    module, _, name = value.rpartition(".")
    return getattr(importlib.import_module(module), name)()


class TestFin013ManagementLedgerStructure(HiveFirmTestCase):
    @contextmanager
    def _user(self, roles):
        from beeone_app.tests.factories.company import make_user

        user = make_user(roles=list(roles))
        previous = frappe.session.user
        frappe.set_user(user.name)
        try:
            yield user.name
        finally:
            frappe.set_user(previous)

    # ------------------------------------------------------------------ structure

    def test_entry_doctype_fields(self):
        data = _load(ENTRY_JSON)
        self.assertEqual(data["name"], ENTRY)
        self.assertEqual(str(data["module"]).lower(), "finance")
        self.assertFalse(data.get("istable"))
        self.assertFalse(data.get("issingle"))
        f = _fields()
        expected = {
            "registrar_type": ("Link", "DocType"),
            "registrar": ("Dynamic Link", "registrar_type"),
            "posting_date": ("Datetime", None),
            "organization": ("Link", "Organization"),
            "debit_account": ("Link", "Management Account"),
            "credit_account": ("Link", "Management Account"),
            "amount": ("Currency", None),
            "quantity_debit": ("Float", None),
            "quantity_credit": ("Float", None),
            "currency": ("Link", "Currency"),
            "currency_amount_debit": ("Currency", None),
            "currency_amount_credit": ("Currency", None),
            "content": ("Data", None),
        }
        for name, (fieldtype, options) in expected.items():
            with self.subTest(field=name):
                self.assertIn(name, f)
                self.assertEqual(f[name]["fieldtype"], fieldtype)
                if options:
                    self.assertEqual(f[name].get("options"), options)
        self.assertEqual(str(f["amount"].get("precision")), "2")
        self.assertEqual(str(f["currency_amount_debit"].get("precision")), "2")
        self.assertEqual(str(f["currency_amount_credit"].get("precision")), "2")
        self.assertEqual(str(f["quantity_debit"].get("precision")), "3")
        self.assertEqual(str(f["quantity_credit"].get("precision")), "3")
        self.assertEqual(f["content"].get("length"), 250)
        self.assertTrue(f["registrar"].get("reqd"))
        self.assertTrue(f["posting_date"].get("reqd"))
        # one-sided (off-balance) entries are allowed: neither account is mandatory
        self.assertFalse(f["debit_account"].get("reqd"))
        self.assertFalse(f["credit_account"].get("reqd"))
        # the names of the task text are not the docs' names
        for wrong in ("account_debit", "account_credit"):
            self.assertNotIn(wrong, f)

    def test_subconto_fields_presence(self):
        f = _fields()
        for side in SIDES:
            for i in (1, 2, 3):
                value, kind = f"subconto_{side}_{i}", f"subconto_{side}_type_{i}"
                with self.subTest(field=value):
                    self.assertIn(value, f)
                    self.assertEqual(f[value]["fieldtype"], "Dynamic Link")
                    self.assertEqual(f[value].get("options"), kind)
                    self.assertIn(kind, f)
                    self.assertEqual(f[kind]["fieldtype"], "Link")
                    self.assertEqual(f[kind].get("options"), "DocType")
        self.assertFalse([x for x in _load(ENTRY_JSON)["fields"] if x["fieldtype"] in ("Table", "Table MultiSelect")])

    def test_register_is_accounting(self):
        reg = _register()
        self.assertEqual(reg.register_kind, "Accounting")
        self.assertEqual(reg.register_doctype, ENTRY)
        self.assertEqual(reg.registrar_field, "registrar")
        self.assertEqual(reg.registrar_type_field, "registrar_type")
        self.assertEqual(reg.date_field, "posting_date")
        self.assertEqual(reg.totals, "Monthly turnovers")
        self.assertEqual(reg.totals_doctype, TOTALS)
        roles = {row.fieldname: (row.role, bool(row.restrict_rows)) for row in reg.fields}
        self.assertEqual(roles.get("organization"), ("Dimension", True))
        for name in ("debit_account", "credit_account"):
            self.assertEqual(roles.get(name), ("Dimension", False), name)
        for name in ("amount", "quantity_debit", "quantity_credit", "currency_amount_debit", "currency_amount_credit"):
            self.assertEqual(roles.get(name, (None,))[0], "Resource", name)

    def test_chart_of_accounts_of_management_account(self):
        name = frappe.db.get_value("Chart of Accounts", {"account_doctype": "Management Account"}, "name")
        self.assertTrue(name, "no Chart of Accounts record for DocType 'Management Account'")
        chart = frappe.get_doc("Chart of Accounts", name)
        self.assertEqual(chart.code_field, "code")
        self.assertEqual(chart.group_field, "is_group")
        self.assertEqual(chart.off_balance_field, "off_balance")

    def test_index_present(self):
        _fields()
        self.assertTrue(frappe.db.table_exists(ENTRY), "table of Management Entry is missing")
        rows = frappe.db.sql("select indexdef from pg_indexes where tablename = %s", ("tab" + ENTRY,))
        defs = [r[0].lower() for r in rows]
        wanted = ("organization", "posting_date", "debit_account", "credit_account")
        self.assertTrue(
            any(all(col in d for col in wanted) for d in defs),
            f"index on {wanted} is missing; found {defs}",
        )

    # ------------------------------------------------------------------ totals

    def test_totals_table_exists(self):
        data = _load(TOTALS_JSON)
        self.assertEqual(data["name"], TOTALS)
        self.assertEqual(str(data["module"]).lower(), "finance")
        self.assertFalse(data.get("istable"))
        self.assertTrue(frappe.db.exists("DocType", TOTALS), "DocType Management Totals is not installed")
        meta = frappe.get_meta(TOTALS)
        totals = _mapping()["totals"]
        self.assertEqual(_mapping()["chart"], "Management Account")
        for column in ("period", "organization", "account", "currency", "debit", "credit"):
            self.assertIn(column, totals, f"mapping has no totals column '{column}'")
            self.assertTrue(meta.has_field(totals[column]), f"{TOTALS} has no field {totals[column]}")
        self.assertEqual(len(totals["subconto"]), 3)
        for column in totals["subconto"]:
            self.assertTrue(meta.has_field(column), column)
        self.assertEqual(meta.get_field(totals["organization"]).options, "Organization")
        self.assertEqual(meta.get_field(totals["account"]).options, "Management Account")
        self.assertEqual(meta.get_field(totals["currency"]).options, "Currency")

    def test_hook_maps_entry_columns(self):
        mapping = _mapping()
        self.assertEqual(mapping["amount"], "amount")
        self.assertEqual(mapping["organization"], "organization")
        self.assertEqual(mapping["account"], {"debit": "debit_account", "credit": "credit_account"})
        self.assertEqual(
            mapping["subconto"],
            {
                "debit": ["subconto_debit_1", "subconto_debit_2", "subconto_debit_3"],
                "credit": ["subconto_credit_1", "subconto_credit_2", "subconto_credit_3"],
            },
        )
        self.assertEqual(mapping["quantity"], {"debit": "quantity_debit", "credit": "quantity_credit"})
        self.assertEqual(mapping["currency"], {"debit": "currency", "credit": "currency"})
        self.assertEqual(
            mapping["currency_amount"], {"debit": "currency_amount_debit", "credit": "currency_amount_credit"}
        )

    def test_totals_follow_entries(self):
        from frappe.utils import flt

        totals = _mapping()["totals"]
        org, dr, cr = _organization(), _account(), _account()
        self.assertFalse(frappe.get_all(TOTALS, filters={totals["organization"]: org}))
        _entry(organization=org, debit_account=dr, credit_account=cr, amount=250, date="2026-03-10")
        _entry(organization=org, debit_account=dr, credit_account=cr, amount=50, date="2026-03-20")
        rows = frappe.get_all(
            TOTALS,
            filters={totals["organization"]: org, totals["account"]: dr},
            fields=[totals["period"], totals["debit"], totals["credit"]],
        )
        self.assertEqual(len(rows), 1, "one month, one account: one totals row")
        self.assertEqual(flt(rows[0][totals["debit"]]), 300)
        self.assertEqual(flt(rows[0][totals["credit"]]), 0)
        self.assertEqual(str(rows[0][totals["period"]])[:7], "2026-03")
        rows = frappe.get_all(
            TOTALS, filters={totals["organization"]: org, totals["account"]: cr}, fields=[totals["credit"]]
        )
        self.assertEqual(sum(flt(r[totals["credit"]]) for r in rows), 300)

    def test_totals_rebuild(self):
        from frappe.beeone import accounting_totals
        from frappe.utils import flt

        totals = _mapping()["totals"]
        org, dr, cr = _organization(), _account(), _account()
        _entry(organization=org, debit_account=dr, credit_account=cr, amount=70, date="2026-04-05")
        before = sorted(
            (str(r[totals["account"]]), flt(r[totals["debit"]]), flt(r[totals["credit"]]))
            for r in frappe.get_all(
                TOTALS, filters={totals["organization"]: org}, fields=[totals["account"], totals["debit"], totals["credit"]]
            )
        )
        self.assertTrue(before)
        accounting_totals.rebuild(ENTRY, org, None)
        after = sorted(
            (str(r[totals["account"]]), flt(r[totals["debit"]]), flt(r[totals["credit"]]))
            for r in frappe.get_all(
                TOTALS, filters={totals["organization"]: org}, fields=[totals["account"], totals["debit"], totals["credit"]]
            )
        )
        self.assertEqual(before, after)

    # ------------------------------------------------------------------ factory and stored values

    def test_factory_make_entry(self):
        from frappe.utils import flt

        org, dr, cr = _organization(), _account(), _account()
        entry = _entry(organization=org, debit_account=dr, credit_account=cr, amount=125.5, content="проба", date="2026-05-02")
        stored = frappe.get_doc(ENTRY, entry.name)
        self.assertEqual(stored.organization, org)
        self.assertEqual(stored.debit_account, dr)
        self.assertEqual(stored.credit_account, cr)
        self.assertEqual(flt(stored.amount), 125.5)
        self.assertEqual(stored.content, "проба")
        self.assertEqual(str(stored.posting_date)[:10], "2026-05-02")
        self.assertTrue(stored.registrar)

    def test_factory_defaults_are_idempotent(self):
        first, second = _entry(), _entry()
        self.assertNotEqual(first.name, second.name)
        self.assertNotEqual(first.organization, second.organization)
        self.assertTrue(first.debit_account and first.credit_account)
        self.assertNotEqual(first.debit_account, first.credit_account)

    def test_negative_amount_is_storno(self):
        from frappe.utils import flt

        entry = _entry(amount=-40)
        self.assertEqual(flt(frappe.db.get_value(ENTRY, entry.name, "amount")), -40)

    def test_quantity_and_currency_resources(self):
        from frappe.utils import flt
        from beeone_app.tests.factories.company import make_currency

        currency = make_currency("USD").name
        dr = _account(quantity_accounting=1, currency_accounting=1)
        cr = _account(quantity_accounting=1, currency_accounting=1)
        entry = _entry(
            debit_account=dr, credit_account=cr, amount=400, quantity_debit=2.5, quantity_credit=2.5,
            currency=currency, currency_amount_debit=10, currency_amount_credit=10,
        )
        stored = frappe.get_doc(ENTRY, entry.name)
        self.assertEqual(flt(stored.quantity_debit), 2.5)
        self.assertEqual(flt(stored.quantity_credit), 2.5)
        self.assertEqual(stored.currency, currency)
        self.assertEqual(flt(stored.currency_amount_debit), 10)
        self.assertEqual(flt(stored.currency_amount_credit), 10)

    def test_subconto_values_are_stored(self):
        kinds = [{"reference_doctype": "Organization", "is_dynamic": 0, "turnover_only": 0}]
        dr = _account(subconto=list(kinds))
        cr = _account(subconto=list(kinds))
        sub_dr, sub_cr = _organization(), _organization()
        entry = _entry(
            debit_account=dr, credit_account=cr,
            subconto_debit_type_1="Organization", subconto_debit_1=sub_dr,
            subconto_credit_type_1="Organization", subconto_credit_1=sub_cr,
        )
        stored = frappe.get_doc(ENTRY, entry.name)
        self.assertEqual((stored.subconto_debit_type_1, stored.subconto_debit_1), ("Organization", sub_dr))
        self.assertEqual((stored.subconto_credit_type_1, stored.subconto_credit_1), ("Organization", sub_cr))
        self.assertFalse(stored.subconto_debit_2)
        self.assertFalse(stored.subconto_credit_3)

    # ------------------------------------------------------------------ rights

    def test_direct_insert_forbidden(self):
        org = _organization()
        doc = frappe.get_doc(
            {
                "doctype": ENTRY, "registrar_type": "Month Closing", "registrar": "DIRECT-FIN013",
                "posting_date": "2026-01-15 10:00:00", "organization": org,
                "debit_account": _account(), "credit_account": _account(), "amount": 10,
            }
        )
        with self.assertRaises(frappe.PermissionError):
            doc.insert()
        self.assertFalse(frappe.db.exists(ENTRY, {"registrar": "DIRECT-FIN013"}))

    def test_read_only_roles(self):
        entry = _entry()
        data = _load(ENTRY_JSON)
        for permission in data.get("permissions", []):
            for right in ("write", "create", "delete", "submit", "cancel"):
                self.assertFalse(permission.get(right), f"{right} must not be granted to {permission['role']}")
        for role in READ_ROLES:
            with self.subTest(role=role), self._user([role]):
                self.assertTrue(frappe.has_permission(ENTRY, "read", doc=entry.name))
                self.assertIn(entry.name, frappe.get_list(ENTRY, filters={"name": entry.name}, pluck="name"))
                self.assertFalse(frappe.has_permission(ENTRY, "create"))
                self.assertFalse(frappe.has_permission(ENTRY, "write", doc=entry.name))
                self.assertFalse(frappe.has_permission(ENTRY, "delete", doc=entry.name))
        for role in NO_READ_ROLES:
            with self.subTest(no_read=role), self._user([role]):
                self.assertFalse(frappe.has_permission(ENTRY, "read"))
                with self.assertRaises(PERMISSION_ERRORS):
                    frappe.get_list(ENTRY, filters={"name": entry.name}, pluck="name")
        self.assertTrue(frappe.db.exists(ENTRY, entry.name))

    def test_rls_by_organization(self):
        org_a, org_b = _organization(), _organization()
        a, b = _entry(organization=org_a), _entry(organization=org_b)
        with self._user(["Бухгалтер-обліковець"]) as email:
            frappe.set_user("Administrator")
            frappe.get_doc(
                {"doctype": "User Permission", "user": email, "allow": "Organization", "for_value": org_a}
            ).insert(ignore_permissions=True)
            frappe.set_user(email)
            visible = frappe.get_list(ENTRY, filters={"name": ["in", [a.name, b.name]]}, pluck="name")
        self.assertEqual(visible, [a.name])

    def test_administrator_sees_all(self):
        org_a, org_b = _organization(), _organization()
        a, b = _entry(organization=org_a), _entry(organization=org_b)
        visible = frappe.get_list(ENTRY, filters={"name": ["in", [a.name, b.name]]}, pluck="name")
        self.assertCountEqual(visible, [a.name, b.name])

    def test_totals_rls_and_read_only(self):
        totals = _mapping()["totals"]
        org_a, org_b = _organization(), _organization()
        _entry(organization=org_a)
        _entry(organization=org_b)
        with self._user(["Бухгалтер-обліковець"]) as email:
            frappe.set_user("Administrator")
            frappe.get_doc(
                {"doctype": "User Permission", "user": email, "allow": "Organization", "for_value": org_a}
            ).insert(ignore_permissions=True)
            frappe.set_user(email)
            organizations = set(
                frappe.get_list(
                    TOTALS, filters={totals["organization"]: ["in", [org_a, org_b]]}, pluck=totals["organization"]
                )
            )
            self.assertFalse(frappe.has_permission(TOTALS, "create"))
            self.assertFalse(frappe.has_permission(TOTALS, "write"))
        self.assertEqual(organizations, {org_a})

    # ------------------------------------------------------------------ platform and translations

    def test_desk_entries(self):
        from beeone_app.finance.platform import DESK

        self.assertIn(ENTRY, desk_names(DESK["finance"]))
        self.assertIn(TOTALS, desk_names(DESK["finance"]))

    def test_platform_hooks(self):
        hooks = frappe.get_hooks("has_permission")
        self.assertIn(
            "beeone_app.finance.doctype.management_entry.management_entry.has_permission", hooks.get(ENTRY, [])
        )
        self.assertIn(
            "beeone_app.finance.doctype.management_entry.management_entry.permission_query_conditions",
            frappe.get_hooks("permission_query_conditions").get(ENTRY, []),
        )
        controller = frappe.get_module("beeone_app.finance.doctype.management_entry.management_entry")
        self.assertTrue(hasattr(controller, "ManagementEntry"), "controller class must be ManagementEntry")

    def test_titles_uk(self):
        with UK_CSV.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        by_source = {}
        for row in rows:
            by_source.setdefault(row[0], set()).add(row[1] if len(row) > 1 else "")
        for doctype in (ENTRY, TOTALS):
            with self.subTest(doctype=doctype):
                self.assertTrue(
                    [t for t in by_source.get(doctype, set()) if t and t != doctype],
                    f"no uk translation of '{doctype}'",
                )
        for path in (ENTRY_JSON, TOTALS_JSON):
            for field in _load(path)["fields"]:
                label = field.get("label")
                with self.subTest(field=field["fieldname"]):
                    self.assertTrue(label, f"{field['fieldname']} has no label")
                    self.assertTrue(
                        [t for t in by_source.get(label, set()) if t], f"no uk translation of '{label}'"
                    )
