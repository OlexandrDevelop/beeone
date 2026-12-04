# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import json
import re

import frappe
from frappe import _
from frappe.model.document import Document

from beeone_app.ledger import chart

MAX_SUBACCOUNT_LEVELS = 3
MAX_SUBCONTO = 3
REBUILD_FLAG = "hf_ledger_totals_rebuild_accounts"
# flag -> label used in the «used in entries» message (docs/бухоблік/план-рахунків.md, BUH-026)
ENTRY_LOCKED_FLAGS = {
    "off_balance": "Забалансовий",
    "quantity_accounting": "Кількісний облік",
    "currency_accounting": "Валютний облік",
}
PREDEFINED_LOCKED_FIELDS = (
    "code",
    "account_kind",
    "is_group",
    "off_balance",
    "quantity_accounting",
    "currency_accounting",
    "parent_account",
)


def currency_accounting_enabled():
    """True when the database keeps accounts in currencies (option «Облік у валютах», `use_multi_currency`)."""
    from beeone_app.company.settings import is_enabled

    return is_enabled("use_multi_currency")


def refresh_is_group(account):
    """Set `is_group` of `account` from the presence of its subaccounts (no modified-stamp change)."""
    if not account or not frappe.db.exists("Ledger Account", account):
        return
    has_children = 1 if frappe.db.exists("Ledger Account", {"parent_account": account}) else 0
    if int(frappe.db.get_value("Ledger Account", account, "is_group") or 0) != has_children:
        frappe.db.set_value("Ledger Account", account, "is_group", has_children, update_modified=False)


def _subconto_title(kind):
    return frappe.db.get_value("Subconto Kind", kind, "kind_name") or kind


def _subconto_signature(doc):
    return [(r.subconto_kind, int(r.turnover_only or 0)) for r in doc.get("subconto") or []]


def rebuild_needed(account):
    """Flag that the register totals must be rebuilt after `turnover_only` of `account` changed.

    The flag is read by the «Перевірка регістрів» page (administration/перевірка-регістрів.md).
    """
    accounts = set(json.loads(frappe.db.get_default(REBUILD_FLAG) or "[]"))
    accounts.add(account)
    frappe.db.set_default(REBUILD_FLAG, json.dumps(sorted(accounts)))
    frappe.msgprint(_("Rebuild the register totals (processing «Register check») after changing «Turnover only»"))


class LedgerAccount(Document):
    def onload(self):
        self.set_onload("currency_accounting_enabled", bool(currency_accounting_enabled()))

    def before_insert(self):
        code = (self.code or "").strip()
        if code and frappe.db.exists("Ledger Account", code):
            frappe.throw(_("Account with code {0} already exists").format(code), frappe.DuplicateEntryError)

    def validate(self):
        self.code = (self.code or "").strip()
        self.display_title = f"{self.code} {self.account_name}".strip()
        self._check_code_and_name()
        before = None if self.is_new() else self.get_doc_before_save()
        self._check_subconto(before)
        self._check_parent(before)
        self._check_locks(before)
        self._check_flag_changes(before)
        self.is_group = 1 if self._has_subaccounts() else 0

    def _check_subconto(self, before):
        """BUH-027: up to three distinct kinds, numbered 1-3; frozen for predefined accounts and accounts with entries."""
        rows = self.get("subconto") or []
        if len(rows) > MAX_SUBCONTO:
            frappe.throw(_("A ledger account can have at most three subconto"))
        for number, row in enumerate(rows, 1):
            row.idx = number
            if not row.subconto_kind:
                frappe.throw(_("Subconto kind is not filled in row {0}").format(number))
        seen = set()
        for row in rows:
            if row.subconto_kind in seen:
                frappe.throw(_("Subconto kind «{0}» is specified twice").format(_subconto_title(row.subconto_kind)))
            seen.add(row.subconto_kind)
        if not before:
            return
        if _subconto_signature(before) == _subconto_signature(self):
            return
        if before.is_predefined:
            frappe.throw(_("Field {0} of a predefined account cannot be changed").format("subconto"))
        if chart.has_entries(before.code):
            frappe.throw(_("Account {0} is used in entries; the subconto composition cannot be changed").format(before.code))
        if [t for _k, t in _subconto_signature(before)] != [t for _k, t in _subconto_signature(self)]:
            rebuild_needed(self.code)

    def after_insert(self):
        refresh_is_group(self.parent_account)

    def on_update(self):
        before = self.get_doc_before_save()
        if before and before.parent_account and before.parent_account != self.parent_account:
            refresh_is_group(before.parent_account)
        refresh_is_group(self.parent_account)

    def after_delete(self):
        refresh_is_group(self.parent_account)

    def _has_subaccounts(self):
        own = self.name or self.code
        return bool(own and frappe.db.exists("Ledger Account", {"parent_account": own}))

    def _check_flag_changes(self, before):
        if not before:
            return
        for field, label in ENTRY_LOCKED_FLAGS.items():
            if int(before.get(field) or 0) != int(self.get(field) or 0) and chart.has_entries(before.code):
                frappe.throw(
                    _("Account {0} is used in entries; the flag «{1}» cannot be changed").format(before.code, _(label))
                )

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
        if chart.has_entries(parent) and not self.flags.split_parent:
            # split_parent: the installer of the subaccounts moves the entries of the parent itself (T-2557)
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
                if field == "is_group":  # computed by the server
                    continue
                if (before.get(field) or "") != (self.get(field) or ""):
                    frappe.throw(_("Field {0} of a predefined account cannot be changed").format(field))
