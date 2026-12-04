# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-025: Ledger Account server checks (code, name, parent, depth, entries protection).

Source: docs/бухоблік/план-рахунків.md (Поведінка полів; Перевірки при записі),
tasks/бухоблік/BUH-025-ledger-account-code-checks.md.

The Ledger Entry register does not exist yet (BUH-004), so "account has entries"
is simulated by patching ``beeone_app.ledger.chart.has_entries``.
"""

import importlib
from unittest.mock import patch

import frappe

from beeone_app.tests.base import HiveFirmTestCase


def _entries_on(*codes):
    return patch("beeone_app.ledger.chart.has_entries", side_effect=lambda account: str(account) in codes, create=True)


class TestBuh025LedgerAccountCodeChecks(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self._prev_lang = getattr(frappe.local, "lang", None)
        frappe.local.lang = "uk"

    def tearDown(self):
        frappe.local.lang = self._prev_lang or "en"
        super().tearDown()

    def _doc(self, code, name="Тестовий рахунок", **values):
        return frappe.get_doc({
            "doctype": "Ledger Account",
            "code": code,
            "account_name": name,
            "account_kind": "active_passive",
            **values,
        })

    def _make(self, code, **values):
        doc = self._doc(code, **values)
        doc.insert(ignore_permissions=True)
        return doc

    def _account(self, code, **values):
        """The account of the chart seeded at install (BUH-031: 28, 281, 361, 02), made only when the database has none."""
        if frappe.db.exists("Ledger Account", code):
            return frappe.get_doc("Ledger Account", code)
        return self._make(code, **values)

    def test_code_digits_only(self):
        self.assertFrappeError(self._make, "Код рахунку може містити лише цифри", "28A")

    def test_code_max_10(self):
        self._make("1234567890")
        with self.assertRaises(frappe.ValidationError):
            self._make("12345678901")
        self.assertFalse(frappe.db.exists("Ledger Account", "12345678901"))

    def test_code_unique(self):
        self._account("281")
        self.assertFrappeError(self._make, "Рахунок з кодом 281 уже існує", "281")

    def test_name_required(self):
        self.assertFrappeError(self._make, "Не заповнено найменування рахунку", "289", name="")

    def test_subaccount_code_prefix(self):
        self._account("281")
        self.assertFrappeError(
            self._make, "Код субрахунку має починатися з коду рахунку 281", "2911", parent_account="281"
        )

    def test_subaccount_valid_is_saved(self):
        self._account("281")
        child = self._make("2811", parent_account="281")
        self.assertEqual(child.parent_account, "281")

    def test_parent_with_entries(self):
        self._account("361")
        with _entries_on("361"):
            self.assertFrappeError(
                self._make,
                "На рахунку 361 є проводки; спершу перенесіть їх на субрахунки (бухгалтерською операцією)",
                "3611",
                parent_account="361",
            )
        self.assertFalse(frappe.db.exists("Ledger Account", "3611"))

    def test_depth_limit(self):
        self._account("28")
        self._account("281", parent_account="28")
        self._make("2811", parent_account="281")
        self._make("28111", parent_account="2811")
        self.assertFrappeError(
            self._make, "Допускається не більше трьох рівнів субрахунків", "281111", parent_account="28111"
        )
        self.assertFalse(frappe.db.exists("Ledger Account", "281111"))

    def test_off_balance_must_match_parent(self):
        self._account("02", off_balance=1)
        # 021 is seeded too: the free code 029 keeps the check on a new subaccount
        self.assertFrappeError(
            self._make, "Субрахунок має бути забалансовим, як рахунок 02", "029", parent_account="02", off_balance=0
        )

    def test_code_change_blocked_with_entries(self):
        account = self._make("3611")
        account.code = "3612"
        with _entries_on("3611"):
            self.assertFrappeError(
                account.save, "Рахунок 3611 використовується в проводках; код змінити не можна"
            )
        self.assertEqual(frappe.db.get_value("Ledger Account", "3611", "code"), "3611")

    def test_code_change_allowed_without_entries(self):
        account = self._make("3611")
        account.code = "3612"
        with _entries_on():
            try:
                account.save(ignore_permissions=True)
            except frappe.ValidationError as exc:
                self.assertNotIn("змінити не можна", str(exc))

    def test_predefined_fields_locked(self):
        self._account("281", is_predefined=1, account_kind="active")
        account = frappe.get_doc("Ledger Account", "281")
        account.account_kind = "passive"
        with self.assertRaises(frappe.ValidationError):
            account.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value("Ledger Account", "281", "account_kind"), "active")

        account = frappe.get_doc("Ledger Account", "281")
        account.account_name = "Нова назва"
        account.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value("Ledger Account", "281", "account_name"), "Нова назва")

    def test_predefined_delete_blocked(self):
        self._account("281", is_predefined=1)
        with self.assertRaises(frappe.ValidationError):
            frappe.delete_doc("Ledger Account", "281", ignore_permissions=True)
        self.assertTrue(frappe.db.exists("Ledger Account", "281"))

    def test_used_delete_blocked(self):
        self._make("3611")
        with _entries_on("3611"):
            self.assertFrappeError(
                frappe.delete_doc,
                "Рахунок 3611 використовується в проводках і не може бути видалений",
                "Ledger Account",
                "3611",
                ignore_permissions=True,
            )
        self.assertTrue(frappe.db.exists("Ledger Account", "3611"))

    def test_unused_user_account_can_be_deleted(self):
        self._make("3611")
        with _entries_on():
            frappe.delete_doc("Ledger Account", "3611", ignore_permissions=True)
        self.assertFalse(frappe.db.exists("Ledger Account", "3611"))

    def test_has_entries_function(self):
        chart = importlib.import_module("beeone_app.ledger.chart")
        self.assertTrue(callable(getattr(chart, "has_entries", None)), "beeone_app.ledger.chart.has_entries is missing")
        self._account("281")
        # Until the Ledger Entry register (BUH-004) exists there are no entries.
        self.assertIs(chart.has_entries("281"), False)
