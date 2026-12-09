# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BUH-024: Ledger Account «Код» / «Батьківський рахунок» behaviour (docs/бухоблік/план-рахунків.md)."""

import frappe

from beeone_app.core import api, forms
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.ledger import make_ledger_account
from beeone_app.tests.forms import change, copy, new

CONFIRM_TEXT = "Заповнити ознаки і субконто з рахунку 281?"


def _account(code, **values):
    """The account of the chart seeded at install (BUH-031), made only when the database has none."""
    if frappe.db.exists("Ledger Account", code):
        return frappe.get_doc("Ledger Account", code)
    return make_ledger_account(code, **values)


def _kinds(code):
    """The subconto of the account in the chart of the site (281: «Номенклатура», «Склади», «Партії»)."""
    return [r.subconto_kind for r in frappe.get_doc("Ledger Account", code).subconto]


class TestBuh024LedgerAccountCodeParent(BeeOneTestCase):
    def _chart(self):
        _account("28", account_kind="active")
        acc281 = _account(
            "281", parent_account="28", account_kind="active", quantity_accounting=1,
            subconto=["item", "warehouse"], account_name="Товари на складі",
        )
        _account("282", parent_account="28")
        _account("283", parent_account="28")
        return acc281

    def _names(self, filters):
        return set(frappe.get_all("Ledger Account", filters=filters, pluck="name"))

    def test_create_subaccount_defaults(self):
        self._chart()
        doc = new("Ledger Account", context={"parent": "281"})
        self.assertEqual(doc.code, "281")
        self.assertEqual(doc.parent_account, "281")

    def test_create_from_group_sets_parent(self):
        self._chart()
        doc = new("Ledger Account", context={"group": "28"})
        self.assertEqual(doc.parent_account, "28")
        self.assertFalse(doc.code)

    def test_create_without_context_ignores_form_dict(self):
        self._chart()
        frappe.form_dict["parent"] = "281"
        try:
            doc = new("Ledger Account")
        finally:
            frappe.form_dict.pop("parent", None)
        self.assertFalse(doc.code)
        self.assertFalse(doc.parent_account)

    def test_default_kind_active_passive(self):
        doc = new("Ledger Account")
        self.assertEqual(doc.account_kind, "active_passive")
        self.assertFalse(doc.code)

    def test_copy_clears_code(self):
        acc = self._chart()
        frappe.db.set_value("Ledger Account", "281", "is_predefined", 1)
        acc.reload()
        copied = copy(acc)
        self.assertFalse(copied.code)
        self.assertEqual(copied.account_name, "Товари на складі")
        self.assertEqual(copied.parent_account, "28")
        self.assertEqual(copied.account_kind, "active")
        self.assertEqual(copied.quantity_accounting, 1)
        self.assertEqual([r.subconto_kind for r in copied.subconto], _kinds("281"))
        self.assertEqual(int(copied.is_predefined or 0), 0)

    def test_code_suggests_longest_parent(self):
        self._chart()
        doc = new("Ledger Account")
        change(doc, "code", "2811")
        self.assertEqual(doc.parent_account, "281")

    def test_code_no_prefix_no_parent(self):
        self._chart()
        doc = new("Ledger Account")
        change(doc, "code", "9999")
        self.assertFalse(doc.parent_account)

    def test_code_keeps_existing_parent(self):
        self._chart()
        doc = new("Ledger Account")
        doc.parent_account = "28"
        doc.code = "2811"
        api.field_changed(doc, "code")
        self.assertEqual(doc.parent_account, "28")

    def test_parent_fills_flags_and_subconto(self):
        self._chart()
        doc = new("Ledger Account")
        change(doc, "parent_account", "281")
        self.assertEqual(doc.quantity_accounting, 1)
        self.assertEqual(doc.account_kind, "active")
        self.assertEqual([r.subconto_kind for r in doc.subconto], _kinds("281"))

    def test_parent_asks_confirmation_if_subconto_filled(self):
        self._chart()
        make_ledger_account("5555", subconto=["other_kind"])
        doc = new("Ledger Account")
        doc.append("subconto", {"subconto_kind": "other_kind", "turnover_only": 0})
        doc.parent_account = "281"
        with self.assertRaises(forms.NeedConfirmation) as ctx:
            api.field_changed(doc, "parent_account")
        self.assertEqual(ctx.exception.text, CONFIRM_TEXT)
        api.field_changed(doc, "parent_account", confirmed=[ctx.exception.key])
        self.assertEqual([r.subconto_kind for r in doc.subconto], _kinds("281"))

    def test_parent_choice_excludes_self_and_children(self):
        self._chart()
        doc = {"doctype": "Ledger Account", "name": "28", "code": "28", "off_balance": 0}
        names = self._names(api.choice_filters(doc, "parent_account"))
        for code in ("28", "281", "282", "283"):
            self.assertNotIn(code, names)

    def test_parent_choice_off_balance_match(self):
        _account("02", off_balance=1)
        _account("03", off_balance=1)
        _account("10", off_balance=0)
        balance_doc = {"doctype": "Ledger Account", "code": "11", "off_balance": 0}
        names = self._names(api.choice_filters(balance_doc, "parent_account"))
        self.assertNotIn("02", names)
        self.assertIn("10", names)
        off_doc = {"doctype": "Ledger Account", "code": "04", "off_balance": 1}
        names = self._names(api.choice_filters(off_doc, "parent_account"))
        self.assertIn("02", names)
        self.assertNotIn("10", names)
        for name in names:
            self.assertEqual(frappe.db.get_value("Ledger Account", name, "off_balance"), 1)

    def test_new_subaccount_defaults_api(self):
        from beeone_app.ledger.doctype.ledger_account import ledger_account_form as form_module

        self.assertEqual(form_module.new_subaccount_defaults("361"), {"code": "361", "parent_account": "361"})
        self.assertIn(form_module.new_subaccount_defaults, frappe.whitelisted)
