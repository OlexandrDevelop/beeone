# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""GRO-003: Acquiring Terminal («Еквайрингові договори») — structure.

Source of truth: docs/гроші/еквайрингові-договори.md.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Acquiring Terminal"
ACCOUNTANT = "Бухгалтер-обліковець"
HEAD = "Керівник"
CASHIER = "Касир"
SALES_MANAGER = "Менеджер з продажу"

APP_ROOT = Path(__file__).resolve().parent.parent.parent
JSON_PATH = APP_ROOT / "money" / "doctype" / "acquiring_terminal" / "acquiring_terminal.json"
UK_CSV = APP_ROOT / "money" / "translations" / "uk.csv"


def _meta_json():
    if not JSON_PATH.is_file():
        raise AssertionError(f"DocType JSON is missing: {JSON_PATH}")
    return json.loads(JSON_PATH.read_text(encoding="utf-8"))


def _fields():
    return {f["fieldname"]: f for f in _meta_json().get("fields", []) if f.get("fieldname")}


def _factory():
    try:
        from beeone_app.tests.factories.money import make_acquiring_terminal
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_acquiring_terminal is missing in beeone_app.tests.factories.money") from exc
    return make_acquiring_terminal


def _uk():
    with open(UK_CSV, encoding="utf-8", newline="") as handle:
        return [row for row in csv.reader(handle) if len(row) >= 2]


def _is_set(value):
    return bool(int(value or 0))


class TestGro003AcquiringTerminalStructure(HiveFirmTestCase):
    # -- structure ---------------------------------------------------------------------------

    def test_doctype_fields(self):
        data = _meta_json()
        self.assertEqual(data["name"], DOCTYPE)
        self.assertEqual(data["module"], "Money")
        fields = _fields()

        expected = {
            "title": ("Data", None),
            "organization": ("Link", "Organization"),
            "acquirer": ("Link", "Counterparty"),
            "acquirer_contract": ("Link", "Counterparty Contract"),
            "bank_account": ("Link", "Bank Account"),
            "currency": ("Link", "Currency"),
            "terminal_id": ("Data", None),
            "commission_percent": ("Float", None),
            "commission_expense_item": ("Link", "Income Expense Item"),
            "commission_withheld": ("Check", None),
            "retail_point": ("Link", "Business Unit"),
            "is_inactive": ("Check", None),
            "comment": ("Text", None),
            "deletion_mark": ("Check", None),
            "code": ("Data", None),
        }
        for name, (fieldtype, options) in expected.items():
            with self.subTest(field=name):
                self.assertIn(name, fields)
                self.assertEqual(fields[name]["fieldtype"], fieldtype)
                if options:
                    self.assertEqual(fields[name].get("options"), options)

        self.assertEqual(int(fields["code"]["length"]), 9)
        self.assertTrue(_is_set(fields["code"].get("read_only")))
        self.assertEqual(int(fields["title"]["length"]), 100)
        self.assertEqual(int(fields["terminal_id"]["length"]), 20)
        self.assertEqual(int(fields["commission_percent"]["precision"]), 2)
        for name in ("title", "organization", "acquirer", "bank_account", "currency", "commission_withheld"):
            with self.subTest(reqd=name):
                self.assertTrue(_is_set(fields[name].get("reqd")))
        for name in ("acquirer_contract", "terminal_id", "commission_percent", "retail_point", "comment"):
            with self.subTest(optional=name):
                self.assertFalse(_is_set(fields[name].get("reqd")))
        self.assertTrue(_is_set(fields["currency"].get("read_only")))
        self.assertEqual(str(fields["commission_withheld"].get("default")), "1")
        # «commission > 0» is checked by GRO-265, so the item is not statically mandatory
        self.assertFalse(_is_set(fields["commission_expense_item"].get("reqd")))
        self.assertEqual(
            [f for f in _meta_json().get("fields", []) if f.get("fieldtype") in ("Table", "Table MultiSelect")], []
        )

    def test_extra_commission_fields(self):
        fields = _fields()
        for name in ("commission_percent_debit", "commission_percent_credit"):
            with self.subTest(field=name):
                self.assertIn(name, fields)
                self.assertEqual(fields[name]["fieldtype"], "Float")
                self.assertEqual(int(fields[name]["precision"]), 2)
                self.assertFalse(_is_set(fields[name].get("reqd")))
                # empty must mean «use commission_percent», not 0
                self.assertIn(fields[name].get("default"), (None, ""))

    def test_class_flags(self):
        data = _meta_json()
        self.assertFalse(_is_set(data.get("is_submittable")))
        self.assertFalse(_is_set(data.get("is_tree")))
        self.assertIn("deletion_mark", _fields())
        try:
            module = importlib.import_module("beeone_app.money.doctype.acquiring_terminal.acquiring_terminal")
        except ImportError as exc:
            raise AssertionError("Controller module acquiring_terminal is missing") from exc
        from beeone_app.core.catalog import HiveFirmCatalog

        controller = getattr(module, "AcquiringTerminal", None)
        self.assertIsNotNone(controller, "class AcquiringTerminal is missing")
        self.assertTrue(issubclass(controller, HiveFirmCatalog))
        self.assertEqual(frappe.get_meta(DOCTYPE).get_field("code").fieldtype, "Data")

    def test_search_and_title_fields(self):
        data = _meta_json()
        self.assertEqual(data.get("title_field"), "title")
        search = [s.strip() for s in (data.get("search_fields") or "").split(",") if s.strip()]
        self.assertIn("title", search)
        self.assertIn("terminal_id", search)

    def test_code_autonumber(self):
        make = _factory()
        before = frappe.db.count(DOCTYPE)
        first = make()
        second = make()
        for doc in (first, second):
            self.assertEqual(len(doc.code), 9)
            self.assertTrue(doc.code.isdigit())
            self.assertEqual(doc.name, doc.code)
        self.assertEqual(int(second.code), int(first.code) + 1)
        if before == 0:
            self.assertEqual(first.code, "000000001")

    # -- permissions with real actions -------------------------------------------------------

    def test_permissions_json(self):
        perms = {p["role"]: p for p in _meta_json().get("permissions", []) if p.get("permlevel", 0) == 0}
        for role in (ACCOUNTANT, HEAD):
            with self.subTest(role=role):
                for ptype in ("read", "create", "write", "delete"):
                    self.assertTrue(_is_set(perms[role].get(ptype)), ptype)
        for ptype in ("create", "write", "delete"):
            self.assertFalse(_is_set(perms[CASHIER].get(ptype)), ptype)
        self.assertTrue(_is_set(perms[CASHIER].get("read")))
        self.assertTrue(_is_set(perms.get("Адміністратор", {}).get("read")))
        self.assertNotIn(SALES_MANAGER, perms)

    def test_permissions_by_role_with_real_actions(self):
        make = _factory()
        template = make()
        foreign = make()
        other = make()

        for role in (ACCOUNTANT, HEAD):
            with self.subTest(role=role), self.as_user([role]):
                doc = frappe.get_doc(
                    {
                        "doctype": DOCTYPE,
                        "title": f"Термінал {frappe.generate_hash(length=8)}",
                        "organization": template.organization,
                        "acquirer": template.acquirer,
                        "bank_account": template.bank_account,
                        "commission_withheld": 1,
                    }
                ).insert()
                doc.comment = "edited"
                doc.save()
                doc.reload()
                self.assertEqual(doc.comment, "edited")
                frappe.delete_doc(DOCTYPE, doc.name)
                self.assertFalse(frappe.db.exists(DOCTYPE, doc.name))

        with self.as_user([CASHIER]):
            self.assertIn(foreign.name, frappe.get_list(DOCTYPE, pluck="name"))
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=foreign.name))
            for ptype in ("create", "write", "delete"):
                with self.subTest(cashier=ptype):
                    self.assertFalse(frappe.has_permission(DOCTYPE, ptype))
            record = frappe.get_doc(DOCTYPE, foreign.name)
            record.comment = "cashier edit"
            with self.assertRaises(frappe.PermissionError):
                record.save()
            with self.assertRaises(frappe.PermissionError):
                frappe.delete_doc(DOCTYPE, other.name)

        with self.as_user([SALES_MANAGER]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=other.name))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_list(DOCTYPE, pluck="name")
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, other.name).check_permission("read")

        with self.as_user([]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read"))

    # -- platform ----------------------------------------------------------------------------

    def test_desk_registration(self):
        platform = importlib.import_module("beeone_app.money.platform")
        self.assertIn(DOCTYPE, desk_names(platform.DESK["money"]))
        self.assertNotIn(DOCTYPE, platform.POSTED_EDITABLE)
        # existing registrations are kept
        self.assertIn("Cash Flow Item", desk_names(platform.DESK["money"]))
        self.assertIn("Cash Payment", desk_names(platform.DESK["money"]))

    def test_factory(self):
        make = _factory()
        doc = make(commission_percent=1.5)
        saved = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(saved.commission_percent, 1.5)
        self.assertTrue(saved.organization)
        self.assertTrue(saved.acquirer)
        self.assertTrue(saved.bank_account)
        self.assertEqual(saved.currency, frappe.db.get_value("Bank Account", saved.bank_account, "currency"))
        self.assertEqual(frappe.db.get_value("Bank Account", saved.bank_account, "owner"), saved.organization)
        self.assertEqual(saved.commission_withheld, 1)
        self.assertEqual(frappe.db.get_value("Counterparty", saved.acquirer, "is_group"), 0)

        explicit = make(commission_percent=0, commission_withheld=0, terminal_id="T-" + frappe.generate_hash(length=6))
        self.assertEqual(explicit.commission_withheld, 0)
        self.assertEqual(explicit.commission_percent, 0)
        self.assertNotEqual(explicit.name, doc.name)

    # -- translations ------------------------------------------------------------------------

    def test_titles_uk(self):
        rows = _uk()
        translations = {}
        for row in rows:
            translations.setdefault(row[0], set()).add(row[1])
        self.assertIn("Еквайрингові договори", translations.get(DOCTYPE, set()))

        fields = _fields()
        expected = {
            "acquirer": "Еквайр (контрагент-банк)",
            "bank_account": "Банківський рахунок для зарахування",
            "commission_percent": "Комісія еквайра, %",
            "commission_withheld": "Утримувати комісію при зарахуванні",
        }
        for name, text in expected.items():
            with self.subTest(field=name):
                label = fields[name]["label"]
                self.assertIn(text, translations.get(label, set()), f"label {label!r} is not translated to {text!r}")

        # every visible label of the doctype is translated
        for name, field in fields.items():
            if field.get("fieldtype") in ("Section Break", "Column Break") or field.get("hidden"):
                continue
            with self.subTest(label=name):
                self.assertIn(field["label"], translations)

        for row in rows:
            if row[0] == DOCTYPE:
                # Frappe applies only plain rows or DocType contexts; a module tag in the third column is never looked up (0ab259d4)
                self.assertEqual(row[2] if len(row) > 2 else "", "")
