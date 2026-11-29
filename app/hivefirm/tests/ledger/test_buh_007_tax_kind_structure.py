# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
import json
from pathlib import Path
import sys

_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

import frappe

from hivefirm.tests.base import HiveFirmTestCase

APP_ROOT = Path(__file__).resolve().parents[2]
JSON_PATH = APP_ROOT / "ledger" / "doctype" / "tax_kind" / "tax_kind.json"


class TestBuh007TaxKindStructure(HiveFirmTestCase):
    """Контракт BUH-007 з tasks/бухоблік/BUH-007-tax-kind-structure.md і docs/бухоблік/податки-і-збори.md."""

    def _json(self) -> dict:
        self.assertTrue(JSON_PATH.is_file(), f"DocType 'Tax Kind' definition is missing: {JSON_PATH}")
        return json.loads(JSON_PATH.read_text(encoding="utf-8"))

    def _factories(self):
        return importlib.import_module("hivefirm.tests.factories.ledger")

    def _require_doctype(self):
        self.assertTrue(JSON_PATH.is_file(), f"DocType 'Tax Kind' is not implemented: {JSON_PATH} is missing")
        self.assertTrue(frappe.db.exists("DocType", "Tax Kind"), "DocType 'Tax Kind' is not installed")

    def _account_641(self):
        self._require_doctype()
        if frappe.db.exists("Ledger Account", "6415"):  # 641 is a group with the subaccounts of 1C (T-2557)
            return frappe.get_doc("Ledger Account", "6415")
        if frappe.db.exists("Ledger Account", "641"):
            return frappe.get_doc("Ledger Account", "641")
        return self._factories().make_ledger_account(code="641")

    def _user_with_roles(self, email, roles):
        frappe.set_user("Administrator")
        user = frappe.get_doc({
            "doctype": "User", "email": email, "first_name": "Buh007", "last_name": "Test",
            "roles": [{"role": role} for role in roles],
        })
        user.insert(ignore_permissions=True)
        return user

    def test_doctype_fields(self):
        data = self._json()
        self.assertEqual(data["name"], "Tax Kind")
        self.assertEqual(data["module"].lower(), "ledger")
        self.assertEqual(data["autoname"], "field:code")
        self.assertFalse(data.get("is_submittable"))
        self.assertFalse(data.get("is_tree"))
        fields = {f["fieldname"]: f for f in data["fields"]}
        self.assertEqual(fields["code"]["fieldtype"], "Data")
        self.assertEqual(fields["code"].get("length"), 20)
        self.assertTrue(fields["code"].get("reqd"))
        self.assertEqual(fields["tax_name"]["fieldtype"], "Data")
        self.assertEqual(fields["tax_name"].get("length"), 150)
        self.assertTrue(fields["tax_name"].get("reqd"))
        self.assertTrue(fields["tax_name"].get("unique"))
        self.assertEqual(fields["account"]["fieldtype"], "Link")
        self.assertEqual(fields["account"].get("options"), "Ledger Account")
        self.assertTrue(fields["account"].get("reqd"))
        self.assertEqual(fields["budget_code"]["fieldtype"], "Data")
        self.assertEqual(fields["budget_code"].get("length"), 8)
        self.assertFalse(fields["budget_code"].get("reqd"))
        for name in ("is_predefined", "deletion_mark"):
            self.assertEqual(fields[name]["fieldtype"], "Check", name)
            self.assertTrue(fields[name].get("hidden"), name)
        # no owner / hierarchy fields
        for name in ("parent_tax_kind", "owner_ref", "lft", "rgt"):
            self.assertNotIn(name, fields)
        # list view: Код, Найменування, Рахунок обліку; sorted by tax_name
        for name in ("tax_name", "account"):
            self.assertTrue(fields[name].get("in_list_view"), name)
        self.assertEqual(data.get("sort_field"), "tax_name")
        # the live meta must agree with the file
        meta = frappe.get_meta("Tax Kind")
        self.assertEqual(meta.get_field("account").options, "Ledger Account")
        self.assertEqual(meta.get_field("budget_code").length, 8)
        controller = importlib.import_module("hivefirm.ledger.doctype.tax_kind.tax_kind")
        from hivefirm.core.catalog import HiveFirmCatalog
        self.assertTrue(issubclass(controller.TaxKind, HiveFirmCatalog))

    def test_name_is_code(self):
        self._account_641()
        doc = frappe.get_doc({
            "doctype": "Tax Kind", "code": "excise", "tax_name": "Акцизний податок", "account": self._account_641().name,
        }).insert(ignore_permissions=True)
        self.assertEqual(doc.name, "excise")
        self.assertEqual(frappe.get_doc("Tax Kind", "excise").tax_name, "Акцизний податок")

    def test_name_is_code_requires_code_and_unique_tax_name(self):
        self._account_641()
        with self.assertRaises(frappe.exceptions.ValidationError):
            frappe.get_doc({"doctype": "Tax Kind", "tax_name": "Без коду", "account": self._account_641().name}).insert(
                ignore_permissions=True)
        frappe.get_doc({
            "doctype": "Tax Kind", "code": "dup_a", "tax_name": "Однакова назва", "account": self._account_641().name,
        }).insert(ignore_permissions=True)
        with self.assertRaises(frappe.exceptions.DuplicateEntryError):
            frappe.get_doc({
                "doctype": "Tax Kind", "code": "dup_b", "tax_name": "Однакова назва", "account": self._account_641().name,
            }).insert(ignore_permissions=True)

    def test_title_and_search(self):
        data = self._json()
        self.assertEqual(data.get("title_field"), "tax_name")
        self.assertEqual(data.get("search_fields"), "code,tax_name")
        self._account_641()
        frappe.get_doc({
            "doctype": "Tax Kind", "code": "eco_tax", "tax_name": "Екологічний податок", "account": self._account_641().name,
        }).insert(ignore_permissions=True)
        self.assertEqual(frappe.get_doc("Tax Kind", "eco_tax").get_title(), "Екологічний податок")
        meta = frappe.get_meta("Tax Kind")
        self.assertEqual(meta.title_field, "tax_name")
        self.assertEqual(meta.search_fields, "code,tax_name")

    def test_permissions(self):
        data = self._json()
        perms = {row["role"]: row for row in data["permissions"]}
        for role in ("Бухгалтер", "Адміністратор"):
            for right in ("read", "write", "create"):
                self.assertTrue(perms[role].get(right), f"{role}: {right}")
        for role, row in perms.items():
            if role not in {"Бухгалтер", "Адміністратор", "Керівник", "Accounts User", "System Manager"}:
                self.assertFalse(row.get("read"), role)
            if role in {"Керівник", "Accounts User"}:
                self.assertFalse(row.get("write") or row.get("create"), role)
        self.assertFalse(data.get("permissions") and any(r.get("if_owner") or r.get("permlevel") for r in data["permissions"]))
        self._account_641()
        accountant = self._user_with_roles("buh007-acc@example.com", ["Бухгалтер"])
        outsider = self._user_with_roles("buh007-out@example.com", [])
        try:
            frappe.set_user(accountant.name)
            doc = frappe.get_doc({
                "doctype": "Tax Kind", "code": "role_tax", "tax_name": "Роль податок", "account": self._account_641().name,
            })
            doc.insert()
            self.assertTrue(frappe.db.exists("Tax Kind", "role_tax"))
            doc.budget_code = "14010100"
            doc.save()
            self.assertEqual(frappe.db.get_value("Tax Kind", "role_tax", "budget_code"), "14010100")

            frappe.set_user(outsider.name)
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({
                    "doctype": "Tax Kind", "code": "out_tax", "tax_name": "Чужий податок", "account": self._account_641().name,
                }).insert()
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc("Tax Kind", "role_tax").save()
            self.assertFalse(frappe.db.exists("Tax Kind", "out_tax"))
        finally:
            frappe.set_user("Administrator")
            for user in (accountant, outsider):
                frappe.delete_doc("User", user.name, ignore_permissions=True, force=True)

    def test_desk_and_factory(self):
        from hivefirm.tests.base import desk_names
        ledger_items = desk_names(importlib.import_module("hivefirm.ledger.platform").DESK["ledger"])
        self.assertIn("Tax Kind", ledger_items)
        for existing in ("Subconto Kind", "Ledger Account"):
            self.assertIn(existing, ledger_items)
        make_tax_kind = getattr(self._factories(), "make_tax_kind", None)
        self.assertTrue(callable(make_tax_kind), "make_tax_kind factory is missing")
        first = make_tax_kind()
        self.assertTrue(first.name)
        self.assertEqual(first.account, self._account_641().name)
        self.assertTrue(frappe.db.exists("Tax Kind", first.name))
        second = make_tax_kind()
        self.assertNotEqual(first.name, second.name)
        self.assertNotEqual(first.tax_name, second.tax_name)
        custom = make_tax_kind(code="custom_tax", tax_name="Власний", budget_code="11021000")
        self.assertEqual(custom.name, "custom_tax")
        self.assertEqual(custom.budget_code, "11021000")

    def test_translations(self):
        path = APP_ROOT / "ledger" / "translations" / "uk.csv"
        self.assertTrue(path.is_file())
        with open(path, "r", encoding="utf-8", newline="") as handle:
            translations = {row[0]: row[1] for row in csv.reader(handle) if len(row) >= 2}
        for source in ("Tax Kind", "Code", "Tax Name", "Account", "Budget Code"):
            self.assertTrue(translations.get(source, "").strip(), f"uk.csv: no translation for {source!r}")
        labels = {f["label"] for f in self._json()["fields"] if f.get("label")}
        for label in labels:
            self.assertTrue(translations.get(label, "").strip(), f"uk.csv: no translation for label {label!r}")
