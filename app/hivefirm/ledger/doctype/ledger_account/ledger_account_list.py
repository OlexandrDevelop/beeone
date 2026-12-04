# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-028: Ledger Account list tree and picker (docs/бухоблік/план-рахунків.md, «Форми»)."""

import frappe

DOCTYPE = "Ledger Account"
LEDGER_ENTRY = "Ledger Entry"

# Інструкція № 291; клас 8 порожній і в списку не показується.
CLASS_NAMES = {
    "0": "Забалансові рахунки",
    "1": "Необоротні активи",
    "2": "Запаси",
    "3": "Грошові кошти та їх еквіваленти, розрахунки та інші активи",
    "4": "Власний капітал",
    "5": "Довгострокові зобов'язання",
    "6": "Поточні зобов'язання",
    "7": "Доходи і результати діяльності",
    "8": "Витрати за елементами",
    "9": "Витрати діяльності",
}
KIND_LABELS = {"active": "А", "passive": "П", "active_passive": "АП"}


def _used_accounts():
    if not frappe.db.table_exists(LEDGER_ENTRY):
        return set()
    used = set()
    for column in ("account_dr", "account_cr"):
        used.update(frappe.get_all(LEDGER_ENTRY, pluck=column, distinct=True))
    used.discard(None)
    return used


def _row(account, kind_names):
    kinds = [kind_names.get(r.subconto_kind, r.subconto_kind) for r in account.get("subconto") or []]
    kinds += [""] * (3 - len(kinds))
    return {
        "code": account.code,
        "name": account.name,
        "account_name": account.account_name,
        "parent_account": account.parent_account,
        "is_group": int(account.is_group or 0),
        "account_kind": account.account_kind,
        "kind": KIND_LABELS.get(account.account_kind, ""),
        "quantity_accounting": int(account.quantity_accounting or 0),
        "currency_accounting": int(account.currency_accounting or 0),
        "off_balance": int(account.off_balance or 0),
        "subconto_1": kinds[0],
        "subconto_2": kinds[1],
        "subconto_3": kinds[2],
    }


@frappe.whitelist()
def account_tree(only_used=False, show_off_balance=True):
    """Accounts grouped by class 0–9 (non-empty classes only), sorted by code as a string."""
    only_used = frappe.parse_json(only_used) if isinstance(only_used, str) else only_used
    show_off_balance = frappe.parse_json(show_off_balance) if isinstance(show_off_balance, str) else show_off_balance
    used = _used_accounts() if only_used else None
    kind_names = dict(frappe.get_all("Subconto Kind", fields=["name", "kind_name"], as_list=True))
    accounts = [frappe.get_doc(DOCTYPE, n) for n in frappe.get_all(DOCTYPE, pluck="name")]
    accounts.sort(key=lambda a: str(a.code))
    rows = [_row(a, kind_names) for a in accounts if not a.get("deletion_mark")]
    if not show_off_balance:
        rows = [r for r in rows if not r["off_balance"] and not r["code"].startswith("0")]
    if used is not None:
        keep = set(used)
        by_name = {r["name"]: r for r in rows}
        for name in list(used):  # keep the group chain of a used account
            node = by_name.get(name)
            while node and node["parent_account"]:
                keep.add(node["parent_account"])
                node = by_name.get(node["parent_account"])
        rows = [r for r in rows if r["name"] in keep]
    tree = []
    for digit, title in CLASS_NAMES.items():
        children = [r for r in rows if r["code"][:1] == digit]
        if children:
            tree.append({"class": digit, "title": title, "accounts": children})
    return tree


@frappe.whitelist()
def class_name(digit):
    return CLASS_NAMES.get(str(digit))


@frappe.whitelist()
def picker_search(txt="", for_entry=True, limit=50):
    """Picker search: code from the start of the string, or account name; groups are excluded for entries."""
    txt = (txt or "").strip()
    filters = {}
    if frappe.parse_json(for_entry) if isinstance(for_entry, str) else for_entry:
        filters["is_group"] = 0
    or_filters = None
    if txt:
        or_filters = [["code", "like", f"{txt}%"], ["account_name", "like", f"%{txt}%"]]
    rows = frappe.get_all(
        DOCTYPE,
        filters=filters,
        or_filters=or_filters,
        fields=["name", "code", "account_name", "is_group"],
        limit_page_length=int(limit),
    )
    rows.sort(key=lambda r: str(r.code))
    return rows
