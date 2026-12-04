# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Субрахунки другого порядку як в 1С (T-2557): рахунок-група не має власних проводок.

Правило документа може назвати рахунок-групу (112, 372, 641, 643, …): запис проводки (`entry_writer`) ставить
субрахунок, як типові проводки 1С — 641 за видом податку, 372/685 за валютою, решта за `POSTING_SUBACCOUNT`.
`move_entries` переносить на субрахунки проводки, що вже лежать на групі (патч t2557); проводки, перенесені з 1С,
кладе на субрахунки 1С `beeone_app.migration.utp.ledger_import.split_subaccounts`.
"""

import frappe

from beeone_app.ledger.data.accounts_subaccounts import POSTING_SUBACCOUNT, TAX_SUBACCOUNTS

TAX_GROUP = "641"
TAX_KIND = "tax_kind"


def _children(account):
    return frappe.get_all("Ledger Account", filters={"parent_account": account}, pluck="name")


def _tax_subaccount(tax_kind):
    if not tax_kind:
        return None
    account = frappe.db.get_value("Tax Kind", tax_kind, "account")
    if account and account in _children(TAX_GROUP):
        return account
    return TAX_SUBACCOUNTS.get(tax_kind)


def posting_account(account, currency=None, tax_kind=None):
    """The account an entry is written on: a group of `POSTING_SUBACCOUNT` with subaccounts gives its subaccount."""
    if account not in POSTING_SUBACCOUNT or not _children(account):
        return account
    national, foreign = POSTING_SUBACCOUNT[account]
    if account == TAX_GROUP:
        return _tax_subaccount(tax_kind) or national
    from beeone_app.ledger.postings.common import is_foreign

    return foreign if is_foreign(currency) else national


def _subconto_value(subconto, kind):
    value = (subconto or {}).get(kind)
    return value[1] if isinstance(value, (list, tuple)) else value


def resolve_entry(entry):
    """Put the subaccounts into an entry of a posting rule (a copy; the rule's dict stays as it was)."""
    entry = dict(entry)
    for side in ("dr", "cr"):
        account = entry.get(f"account_{side}")
        if account in POSTING_SUBACCOUNT:
            entry[f"account_{side}"] = posting_account(
                account, entry.get(f"currency_{side}"), _subconto_value(entry.get(f"subconto_{side}"), TAX_KIND)
            )
    return entry


def _stored_tax_kind(row, side):
    for i in (1, 2, 3):
        if row.get(f"subconto_{side}_kind_{i}") == TAX_KIND:
            return row.get(f"subconto_{side}_{i}")
    return None


def move_entries(dry=True, skip_rule_codes=("1С",)):
    """Move the entries standing on a group of `POSTING_SUBACCOUNT` to its subaccount; rebuild the totals.

    The entries of 1C (rule_code «1С») are skipped: they go to the subaccounts of 1C by the 1C dump.
    """
    groups = [g for g in POSTING_SUBACCOUNT if _children(g)]
    if not groups:
        return {"moved": 0}
    rows = frappe.db.sql(
        """select name, organization, posting_date, account_dr, account_cr, currency_dr, currency_cr, rule_code,
            subconto_dr_kind_1, subconto_dr_1, subconto_dr_kind_2, subconto_dr_2, subconto_dr_kind_3, subconto_dr_3,
            subconto_cr_kind_1, subconto_cr_1, subconto_cr_kind_2, subconto_cr_2, subconto_cr_kind_3, subconto_cr_3
        from `tabLedger Entry` where account_dr in %(g)s or account_cr in %(g)s""",
        {"g": tuple(groups)},
        as_dict=True,
    )
    moved, organizations = 0, {}
    for row in rows:
        if row.rule_code in skip_rule_codes:
            continue
        values = {}
        for side in ("dr", "cr"):
            account = row.get(f"account_{side}")
            if account in groups:
                values[f"account_{side}"] = posting_account(account, row.get(f"currency_{side}"), _stored_tax_kind(row, side))
        if values:
            moved += 1
            first = organizations.get(row.organization)
            organizations[row.organization] = min(first, row.posting_date) if first else row.posting_date
            if not dry:
                frappe.db.set_value("Ledger Entry", row.name, values, update_modified=False)
    if not dry:
        rebuild(organizations)
    return {"moved": moved, "organizations": sorted(organizations)}


def rebuild(organizations):
    """Rebuild the totals of the organizations whose entries moved."""
    from beeone_app.ledger.totals import rebuild_totals

    for organization in organizations:
        rebuild_totals(organization)
