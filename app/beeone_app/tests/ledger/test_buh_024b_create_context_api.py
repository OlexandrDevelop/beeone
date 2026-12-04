# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-024b: the real client passes the creation context through api.new_doc_defaults
(docs/бухоблік/план-рахунків.md, «Код» / «Батьківський рахунок» › Заповнення, «Форма елемента»)."""

import json
from pathlib import Path

import frappe

from beeone_app.core import api
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.ledger import make_ledger_account

FORMS_JS = Path(__file__).resolve().parents[2] / "public" / "js" / "beeone_forms.js"


class TestBuh024bCreateContextApi(HiveFirmTestCase):
    def _chart(self):
        """28 and 281 of the chart seeded at install (BUH-031); made only when the database has none."""
        if not frappe.db.exists("Ledger Account", "28"):
            make_ledger_account("28", account_kind="active")
        if not frappe.db.exists("Ledger Account", "281"):
            make_ledger_account("281", parent_account="28", account_kind="active")

    def test_parent_context_gives_code_and_parent(self):
        self._chart()
        doc = api.new_doc_defaults("Ledger Account", context={"parent": "281"})
        self.assertEqual(doc.code, "281")
        self.assertEqual(doc.parent_account, "281")

    def test_group_context_gives_parent_only(self):
        self._chart()
        doc = api.new_doc_defaults("Ledger Account", context={"group": "28"})
        self.assertEqual(doc.parent_account, "28")
        self.assertFalse(doc.code)

    def test_context_as_json_string(self):
        self._chart()
        doc = api.new_doc_defaults("Ledger Account", context=json.dumps({"parent": "281"}))
        self.assertEqual(doc.code, "281")
        self.assertEqual(doc.parent_account, "281")

    def test_unknown_keys_are_dropped(self):
        self._chart()
        seen = {}
        from beeone_app.core import forms

        original = forms.registry.get_on_create

        def spy(doctype):
            handlers = original(doctype)

            def probe(doc):
                seen.update(doc.flags.get("create_context") or {})

            return list(handlers) + [probe]

        forms.registry.get_on_create = spy
        try:
            doc = api.new_doc_defaults(
                "Ledger Account",
                context={"group": "28", "account_kind": "active", "code": "999", "name": "x"},
            )
        finally:
            forms.registry.get_on_create = original
        self.assertEqual(seen, {"group": "28"})
        self.assertEqual(doc.parent_account, "28")
        self.assertFalse(doc.code)
        self.assertEqual(doc.account_kind, "active_passive")

    def test_without_context_unchanged(self):
        self._chart()
        for ctx in (None, {}, "", "{}"):
            doc = api.new_doc_defaults("Ledger Account", context=ctx)
            self.assertFalse(doc.code)
            self.assertFalse(doc.parent_account)
            self.assertEqual(doc.account_kind, "active_passive")
        doc = api.new_doc_defaults("Ledger Account")
        self.assertEqual(doc.account_kind, "active_passive")

    def test_form_dict_is_not_a_channel(self):
        self._chart()
        frappe.form_dict["parent"] = "281"
        try:
            doc = api.new_doc_defaults("Ledger Account")
        finally:
            frappe.form_dict.pop("parent", None)
        self.assertFalse(doc.code)

    def test_unknown_parent_is_ignored(self):
        doc = api.new_doc_defaults("Ledger Account", context={"parent": "no-such"})
        self.assertFalse(doc.code)
        self.assertFalse(doc.parent_account)

    def test_accountant_can_create_with_context(self):
        self._chart()
        with self.as_user(["Бухгалтер"]):
            doc = api.new_doc_defaults("Ledger Account", context={"parent": "281"})
        self.assertEqual(doc.parent_account, "281")

    def test_user_without_read_permission_is_refused(self):
        self._chart()
        with self.as_user([]):
            with self.assertRaises(frappe.PermissionError):
                api.new_doc_defaults("Ledger Account", context={"parent": "281"})

    def test_method_is_whitelisted(self):
        self.assertIn(api.new_doc_defaults, frappe.whitelisted)

    def test_client_passes_route_options_context(self):
        src = FORMS_JS.read_text(encoding="utf-8")
        self.assertIn("route_options", src)
        self.assertIn("create_context", src)
        self.assertRegex(src, r"args:\s*\{[^}]*context")
