# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import re

import frappe
from frappe import _
from frappe.model.document import Document

from hivefirm.ledger import chart

MAX_SUBACCOUNT_LEVELS = 3
PREDEFINED_LOCKED_FIELDS = (
    "code",
    "account_kind",
    "is_group",
    "off_balance",
    "quantity_accounting",
    "currency_accounting",
    "parent_account",
)


class LedgerAccount(Document):
    def before_insert(self):
        code = (self.code or "").strip()
        if code and frappe.db.exists("Ledger Account", code):
            frappe.throw(_("Account with code {0} already exists").format(code), frappe.DuplicateEntryError)

    def validate(self):
        self.code = (self.code or "").strip()
        self.display_title = f"{self.code} {self.account_name}".strip()
        if len(self.get("subconto") or []) > 3:
            frappe.throw("A ledger account can have at most three subconto kinds")
        self._check_code_and_name()
        before = None if self.is_new() else self.get_doc_before_save()
        self._check_parent(before)
        self._check_locks(before)

    def on_trash(self):
        if self.is_predefined:
            frappe.throw(_("A predefined account cannot be deleted"))
        if chart.has_entries(self.name):
            frappe.throw(_("Account {0} is used in entries and cannot be deleted").format(self.name))

    def _check_code_and_name(self):
        if self.code and not re.fullmatch(r"[0-9]+", self.code):
            frappe.throw(_("Account code may contain digits only"))
        if not (self.account_name or "").strip():
            frappe.throw(_("Account name is not filled in"))

    def _check_parent(self, before):
        parent = self.parent_account
        if not parent:
            return
        if not str(self.code).startswith(parent):
            frappe.throw(_("Subaccount code must start with the account code {0}").format(parent))
        if before and before.parent_account == parent:
            return
        if chart.has_entries(parent):
            frappe.throw(
                _("Account {0} has entries; first move them to subaccounts (by an accounting operation)").format(
                    parent
                )
            )
        levels, node, seen = 0, parent, set()
        while node and node not in seen:
            seen.add(node)
            levels += 1
            node = frappe.db.get_value("Ledger Account", node, "parent_account")
        if levels > MAX_SUBACCOUNT_LEVELS:
            frappe.throw(_("No more than three levels of subaccounts are allowed"))
        parent_off_balance = frappe.db.get_value("Ledger Account", parent, "off_balance")
        if int(parent_off_balance or 0) != int(self.off_balance or 0):
            frappe.throw(_("Subaccount must be off-balance, like account {0}").format(parent))

    def _check_locks(self, before):
        if not before:
            return
        if before.code != self.code and chart.has_entries(before.code):
            frappe.throw(_("Account {0} is used in entries; the code cannot be changed").format(before.code))
        if before.is_predefined:
            for field in PREDEFINED_LOCKED_FIELDS:
                if (before.get(field) or "") != (self.get(field) or ""):
                    frappe.throw(_("Field {0} of a predefined account cannot be changed").format(field))
