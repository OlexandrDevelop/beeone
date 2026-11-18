"""FIN-301 layout of the «Скорочений» variant of the management balance sheet.

Rows: section (Актив / Пасив) -> category -> group -> account. Balances are taken from Management Entry up to
and including the balance date (account balance = debit turnover - credit turnover, accounting currency).
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

ENTRY = "Management Entry"
ACCOUNT = "Management Account"

ASSET = "Актив"
LIABILITY = "Пасив"

# accounts whose section follows the sign of the balance
BY_SIGN_ROOTS = {"30", "31", "32", "34"}
RESULT_ROOTS = ("60", "70", "80")
OFF_BALANCE_ROOTS = {"90"}

CURRENT_ASSETS = "Оборотні активи"
FIXED_ASSETS = "Необоротні активи"
CAPITAL = "Капітал"
OBLIGATIONS = "Зобов'язання"

GROUP_CASH = "Гроші"
GROUP_STOCK = "Запаси"
GROUP_SETTLEMENTS = "Розрахунки"
GROUP_CREDITS = "Кредити"
GROUP_LOSS = "Непокритий збиток"
GROUP_AUX = "Допоміжний рахунок"
ROW_CURRENT_RESULT = "Поточний результат"


def _root(code):
    return code.split(".")[0]


def _organization_condition(filters):
    if filters.get("organization"):
        return "and organization = %(org)s", {"org": filters.organization}
    if filters.get("organizations") is not None:
        orgs = list(filters.organizations) or [""]
        return "and organization in %(orgs)s", {"orgs": orgs}
    return "", {}


def get_balances(filters):
    """{account code: debit - credit} on the balance date, organizations summed."""
    condition, values = _organization_condition(filters)
    values["date"] = getdate(filters.as_of_date)
    balances = {}
    for side, sign in (("debit_account", 1), ("credit_account", -1)):
        rows = frappe.db.sql(
            f"""select {side} as account, sum(amount) as total from `tab{ENTRY}`
            where posting_date <= %(date)s {condition} group by {side}""",
            values,
            as_dict=True,
        )
        for row in rows:
            if row.account:
                balances[row.account] = balances.get(row.account, 0) + sign * flt(row.total)
    return balances


def _off_balance_accounts(codes):
    if not codes:
        return set()
    return set(frappe.get_all(ACCOUNT, filters={"name": ["in", list(codes)], "off_balance": 1}, pluck="name"))


def classify(code, net):
    """Return (section, category, group, signed amount shown in that section) of an account balance."""
    root = _root(code)
    if root == "10":
        return ASSET, CURRENT_ASSETS, GROUP_CASH, net
    if root == "20":
        return ASSET, CURRENT_ASSETS, GROUP_STOCK, net
    if root == "40":
        return ASSET, FIXED_ASSETS, None, net
    if root == "41":
        return ASSET, FIXED_ASSETS, None, net  # credit balance of depreciation is shown negative
    if root == "36":
        return LIABILITY, OBLIGATIONS, GROUP_CREDITS, -net
    if root == "33":
        return LIABILITY, OBLIGATIONS, GROUP_SETTLEMENTS, -net
    if root == "50" and code != "50.2":
        return LIABILITY, CAPITAL, None, -net
    if code == "50.2":
        if net > 0:
            return ASSET, None, GROUP_LOSS, net
        return LIABILITY, CAPITAL, None, -net
    if root == "00":
        return (ASSET, None, GROUP_AUX, net) if net > 0 else (LIABILITY, None, GROUP_AUX, -net)
    # active-passive and any other account: by the sign of the balance
    if net >= 0:
        return ASSET, CURRENT_ASSETS, GROUP_SETTLEMENTS, net
    return LIABILITY, OBLIGATIONS, GROUP_SETTLEMENTS, -net


def current_result(balances):
    """Income minus expenses not closed into capital: -(debit - credit) of accounts 60, 70, 80."""
    return -sum(net for code, net in balances.items() if _root(code) in RESULT_ROOTS)


def build_rows(filters):
    """Rows of the «Скорочений» variant: dicts with label, balance, indent, section, account, bold, negative."""
    balances = get_balances(filters)
    off_balance = _off_balance_accounts(balances)
    tree = {}  # section -> category -> group -> [(account, amount)]
    for code in sorted(balances):
        net = flt(balances[code], 2)
        root = _root(code)
        if not net or root in OFF_BALANCE_ROOTS or root in RESULT_ROOTS or code in off_balance:
            continue
        section, category, group, amount = classify(code, net)
        tree.setdefault(section, {}).setdefault(category, {}).setdefault(group, []).append((code, amount))

    if filters.get("include_current_result"):
        result = flt(current_result(balances), 2)
        if result:
            tree.setdefault(LIABILITY, {}).setdefault(CAPITAL, {}).setdefault(None, []).append((None, result))

    rows = []
    totals = {}
    for section in (ASSET, LIABILITY):
        categories = tree.get(section, {})
        total = flt(sum(a for groups in categories.values() for items in groups.values() for _c, a in items), 2)
        totals[section] = total
        rows.append(_row(section, total, 0, section, bold=1))
        for category in sorted(categories, key=lambda c: (c is None, c or "")):
            groups = categories[category]
            cat_total = flt(sum(a for items in groups.values() for _c, a in items), 2)
            indent = 1
            if category:
                rows.append(_row(category, cat_total, 1, section, bold=1))
                indent = 2
            for group in sorted(groups, key=lambda g: (g is None, g or "")):
                items = groups[group]
                if group:
                    rows.append(_row(group, flt(sum(a for _c, a in items), 2), indent, section, bold=1))
                for code, amount in items:
                    label = ROW_CURRENT_RESULT if code is None else code
                    rows.append(_row(label, flt(amount, 2), indent + (1 if group else 0), section, account=code))

    for section in (ASSET, LIABILITY):
        rows.append(_row("Σ " + section, totals[section], 0, section, bold=1))
    rows.append(_row("Актив − Пасив", flt(totals[ASSET] - totals[LIABILITY], 2), 0, None, bold=1, control=1))
    for row in rows:
        total = totals.get(row["section"])
        row["share"] = flt(row["balance"] / total * 100, 1) if total else 0
    return rows


def _row(label, balance, indent, section, bold=0, account=None, control=0):
    return {
        "label": _(label) if not account else label,
        "balance": balance,
        "indent": indent,
        "section": section,
        "account": account,
        "bold": bold,
        "control": control,
        "negative": 1 if balance < 0 else 0,
    }
