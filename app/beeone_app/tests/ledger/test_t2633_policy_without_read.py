# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2633: the ledger policy is a server fact about the organization; it does not depend on the poster's rights.

Source of truth: docs/бухоблік/операція-бухгалтерська.md:218,267 (the check «Організація веде бухоблік на дату»,
posting is for the accountant), docs/бухоблік/параметри-бухобліку.md «Типові запити» (the slice on the document date
is read by the posting rules at every posting). Roles without read on Ledger Policy: Касир, Комірник,
Бухгалтер-обліковець (ledger_policy.json). Real PostgreSQL documents: insert, submit by the role's user, Ledger Entry.
"""

import frappe

from beeone_app.tests.base import HiveFirmTestCase

ACCOUNT = "6851"
AMOUNT = 700


class TestPolicyWithoutRead(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.ledger.resolver import clear_account_cache
        from beeone_app.tests.factories.company import make_cash_box, make_currency, make_organization
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
        from beeone_app.tests.factories.ledger import make_ledger_policy
        from beeone_app.tests.factories.money import make_cash_flow_item

        clear_account_cache()
        self.addCleanup(clear_settings_cache)
        self.addCleanup(frappe.set_user, "Administrator")
        self.currency = make_currency("UAH").name
        self.org = make_organization().name
        make_ledger_policy(organization=self.org, period="2026-01-01", ledger_enabled=1)
        for key, value in {
            "accounting_start_date": "2026-01-01",
            "accounting_currency": self.currency,
            "default_organization": self.org,
        }.items():
            frappe.db.set_single_value("BeeOne Settings", key, value)
        clear_settings_cache()
        self.counterparty = make_counterparty(counterparty_kind="legal_entity").name
        self.contract = make_counterparty_contract(
            counterparty=self.counterparty, organization=self.org, contract_kind="other", settlement_currency=self.currency,
        ).name
        self.box = make_cash_box(organization=self.org, currency=self.currency).name
        self.receipt_flow = make_cash_flow_item(title="Надходження T-2633", direction="receipt").name

    def user_with(self, role):
        from beeone_app.tests.factories.company import make_user

        user = make_user(roles=[role]).name
        self.assertFalse(
            frappe.has_permission("Ledger Policy", "read", user=user), f"{role} has no read on Ledger Policy"
        )
        return user

    def drop_cache(self):
        if hasattr(frappe.local, "ledger_policy_cache"):
            delattr(frappe.local, "ledger_policy_cache")

    def test_policy_on_without_read_right(self):
        """policy_on / ledger_enabled_on give the same answer for a user without read as for the administrator."""
        from beeone_app.ledger.policy import ledger_enabled_on, policy_on, policy_visible

        for role in ("Касир", "Комірник", "Бухгалтер-обліковець"):
            user = self.user_with(role)
            frappe.set_user(user)
            self.drop_cache()
            policy = policy_on(self.org, "2026-01-15")
            self.assertIsNotNone(policy, role)
            self.assertTrue(policy.get("ledger_enabled"), role)
            self.assertTrue(ledger_enabled_on(self.org, "2026-01-15"), role)
            self.assertFalse(ledger_enabled_on(self.org, "2025-12-31"), f"{role}: no policy before 2026-01-01")
            # showing the policy to the user still needs the read right
            self.assertFalse(policy_visible(self.org), role)
            frappe.set_user("Administrator")
        self.drop_cache()
        self.assertTrue(policy_visible(self.org))

    def test_cache_is_not_per_user(self):
        """A value read under one user is the organization's value for the transaction, whoever reads it next."""
        from beeone_app.ledger.policy import ledger_enabled_on

        user = self.user_with("Касир")
        self.drop_cache()
        frappe.set_user(user)
        self.assertTrue(ledger_enabled_on(self.org, "2026-02-01"))
        frappe.set_user("Administrator")
        self.assertEqual(list(frappe.local.ledger_policy_cache), [(self.org, "2026-02-01")])

    def test_cashier_posting_writes_ledger_entries(self):
        """A Cash Receipt submitted by a cashier (no read on Ledger Policy) has its ІР-1 entry."""
        doc = frappe.get_doc({
            "doctype": "Cash Receipt",
            "posting_date": "2026-03-25",
            "posting_time": "10:00:00",
            "operation_kind": "other_settlements",
            "organization": self.org,
            "currency": self.currency,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
            "counterparty": self.counterparty,
            "ledger_account": ACCOUNT,
            "other_contract": self.contract,
            "document_amount": AMOUNT,
            "reflect_in_ledger": 1,
            "cash_box": self.box,
            "cash_flow_item": self.receipt_flow,
            "accepted_from": "Іваненко І. І.",
        }).insert(ignore_permissions=True)
        cashier = self.user_with("Касир")
        self.drop_cache()
        frappe.set_user(cashier)
        doc.reload()
        doc.flags.ignore_permissions = True
        doc.submit()
        frappe.set_user("Administrator")
        rows = frappe.get_all(
            "Ledger Entry", filters={"registrar": doc.name}, fields=["account_dr", "account_cr", "amount"]
        )
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual((rows[0].account_dr, rows[0].account_cr, float(rows[0].amount)), ("301", ACCOUNT, AMOUNT))
