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


QUANTITY_ROOTS = {"40"}
QUANTITY_ACCOUNTS = {"20.1"}
NO_SUBCONTO = "Без субконто"


def get_detail_balances(filters):
    """{(account code, subconto 1): [debit - credit amount, debit - credit quantity]} on the balance date."""
    condition, values = _organization_condition(filters)
    values["date"] = getdate(filters.as_of_date)
    balances = {}
    for side, sign in (("debit", 1), ("credit", -1)):
        rows = frappe.db.sql(
            f"""select {side}_account as account, coalesce(subconto_{side}_1, '') as subconto,
            sum(amount) as total, sum(coalesce(quantity_{side}, 0)) as qty from `tab{ENTRY}`
            where posting_date <= %(date)s {condition} group by {side}_account, coalesce(subconto_{side}_1, '')""",
            values,
            as_dict=True,
        )
        for row in rows:
            if row.account:
                cell = balances.setdefault((row.account, row.subconto or None), [0, 0])
                cell[0] += sign * flt(row.total)
                cell[1] += sign * flt(row.qty)
    return balances


def _quantity_accounts(codes):
    """Accounts shown with a quantity: flagged quantity_accounting, plus 20.1 and 40 of the contract."""
    flagged = set()
    if codes:
        flagged = set(
            frappe.get_all(ACCOUNT, filters={"name": ["in", list(codes)], "quantity_accounting": 1}, pluck="name")
        )
    return {c for c in codes if c in flagged or _root(c) in QUANTITY_ROOTS or c in QUANTITY_ACCOUNTS}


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


def _subconto_label(subconto):
    return subconto if subconto else _(NO_SUBCONTO)


def _collect(filters, balances):
    """tree: section -> category -> group -> [item]; item = {account, amount, quantity, children}."""
    off_balance = _off_balance_accounts(balances)
    tree = {}

    expand = filters.get("expand_by") == "Субконто"
    details = {}
    if expand:
        for (code, sub), (amount, qty) in get_detail_balances(filters).items():
            details.setdefault(code, {})[sub] = (amount, qty)
    quantity_accounts = _quantity_accounts(balances) if expand else set()

    for code in sorted(balances):
        net = flt(balances[code], 2)
        root = _root(code)
        if not net or root in OFF_BALANCE_ROOTS or root in RESULT_ROOTS or code in off_balance:
            continue
        if not expand:
            section, category, group, amount = classify(code, net)
            item = {"account": code, "amount": amount, "quantity": None, "children": []}
            tree.setdefault(section, {}).setdefault(category, {}).setdefault(group, []).append(item)
            continue

        subs = {s: (flt(a, 2), flt(q, 3)) for s, (a, q) in details.get(code, {}).items() if flt(a, 2) or flt(q, 3)}
        with_quantity = code in quantity_accounts
        if root in BY_SIGN_ROOTS:
            placed = {}  # the sign is decided by the expansion row, an account may fall into both sections
            for sub, (sub_net, sub_qty) in subs.items():
                if not sub_net:
                    continue
                section, category, group, amount = classify(code, sub_net)
                placed.setdefault((section, category, group), []).append((sub, amount, sub_qty))
            groups = list(placed.items())
        else:
            section, category, group, amount = classify(code, net)
            factor = 1 if net == amount else -1
            groups = [((section, category, group), [(s, factor * a, q) for s, (a, q) in subs.items() if a or q])]
        for (section, category, group), rows in groups:
            total = flt(sum(r[1] for r in rows), 2)
            qty_total = flt(sum(r[2] for r in rows), 3) if with_quantity else None
            only_blank = len(rows) == 1 and rows[0][0] is None
            children = []
            if not only_blank:
                for sub, amount, sub_qty in sorted(rows, key=lambda r: (r[0] is None, r[0] or "")):
                    children.append(
                        {
                            "label": _subconto_label(sub),
                            "amount": flt(amount, 2),
                            "quantity": flt(sub_qty, 3) if with_quantity and sub_qty else None,
                        }
                    )
            item = {"account": code, "amount": total, "quantity": qty_total, "children": children}
            tree.setdefault(section, {}).setdefault(category, {}).setdefault(group, []).append(item)
    return tree


def _add_current_result(tree, balances):
    result = flt(current_result(balances), 2)
    if result:
        item = {"account": None, "amount": result, "quantity": None, "children": []}
        tree.setdefault(LIABILITY, {}).setdefault(CAPITAL, {}).setdefault(None, []).append(item)


def _tree_on(filters, include_result):
    balances = get_balances(filters)
    tree = _collect(filters, balances)
    if include_result:
        _add_current_result(tree, balances)
    return tree


def _leaves(tree):
    """{(account, subconto label or None): (section, category, group, amount, quantity)} of one date."""
    no_subconto = _(NO_SUBCONTO)
    leaves = {}
    for section, categories in tree.items():
        for category, groups in categories.items():
            for group, items in groups.items():
                for item in items:
                    place = (section, category, group)
                    if not item["children"]:
                        leaves[(item["account"], None)] = place + (item["amount"], item["quantity"])
                    for child in item["children"]:
                        sub = None if child["label"] == no_subconto else child["label"]
                        leaves[(item["account"], sub)] = place + (child["amount"], child["quantity"])
    return leaves


def _merge_trees(tree, compare_tree):
    """Join the two dates by (account, subconto); a row is shown in the section of its sign on the balance date
    (on the compare date when the balance is 0), the other date is expressed in that section."""
    now, before = _leaves(tree), _leaves(compare_tree)
    items = {}
    for key in sorted(set(now) | set(before), key=lambda k: (k[0] is None, k[0] or "", k[1] is None, k[1] or "")):
        a, b = now.get(key), before.get(key)
        base = a if a and a[3] else (b or a)
        amount = flt(a[3], 2) if a else 0.0
        compare = 0.0
        if b:
            compare = flt(b[3] if b[0] == base[0] else -b[3], 2)
        if not amount and not compare:
            continue
        place = base[:3] + (key[0],)
        item = items.setdefault(place, {"account": key[0], "leaves": []})
        item["leaves"].append((key[1], amount, compare, a[4] if a else None))

    merged = {}
    for (section, category, group, _account), item in items.items():
        leaves = item["leaves"]
        quantities = [q for _s, _a, _c, q in leaves if q is not None]
        children = []
        if any(sub is not None for sub, *_rest in leaves):
            for sub, amount, compare, quantity in leaves:
                label = _subconto_label(sub)
                children.append({"label": label, "amount": amount, "compare": compare, "quantity": quantity})
        merged.setdefault(section, {}).setdefault(category, {}).setdefault(group, []).append(
            {
                "account": item["account"],
                "amount": flt(sum(x[1] for x in leaves), 2),
                "compare": flt(sum(x[2] for x in leaves), 2),
                "quantity": flt(sum(quantities), 3) if quantities else None,
                "children": children,
            }
        )
    return merged


def build_rows(filters):
    """Rows of the «Скорочений» and, with expand_by = Субконто, «Детальний» variants.

    Dicts with label, balance, share, quantity, indent, section, account, bold, negative; with compare_date also
    balance_compare and change (balance - balance_compare, no sign change for the liability).
    """
    include_result = filters.get("include_current_result")
    tree = _tree_on(filters, include_result)
    compare = bool(filters.get("compare_date"))
    if compare:
        compare_filters = frappe._dict(filters)
        compare_filters.as_of_date = filters.compare_date
        tree = _merge_trees(tree, _tree_on(compare_filters, include_result))

    def amount_of(items):
        return flt(sum(i["amount"] for i in items), 2)

    def compare_of(items):
        return flt(sum(i.get("compare") or 0 for i in items), 2) if compare else None

    def sum_over(categories, of):
        return flt(sum(of(items) for groups in categories.values() for items in groups.values()), 2)

    rows = []
    totals = {}
    compare_totals = {}
    for section in (ASSET, LIABILITY):
        categories = tree.get(section, {})
        total = sum_over(categories, amount_of)
        totals[section] = total
        compare_totals[section] = sum_over(categories, compare_of) if compare else None
        rows.append(_row(section, total, 0, section, bold=1, compare=compare_totals[section]))
        for category in sorted(categories, key=lambda c: (c is None, c or "")):
            groups = categories[category]
            cat_total = flt(sum(amount_of(items) for items in groups.values()), 2)
            cat_compare = flt(sum(compare_of(items) for items in groups.values()), 2) if compare else None
            indent = 1
            if category:
                rows.append(_row(category, cat_total, 1, section, bold=1, compare=cat_compare))
                indent = 2
            for group in sorted(groups, key=lambda g: (g is None, g or "")):
                items = groups[group]
                if group:
                    rows.append(_row(group, amount_of(items), indent, section, bold=1, compare=compare_of(items)))
                level = indent + (1 if group else 0)
                for item in items:
                    code = item["account"]
                    label = ROW_CURRENT_RESULT if code is None else code
                    rows.append(
                        _row(
                            label,
                            flt(item["amount"], 2),
                            level,
                            section,
                            account=code,
                            quantity=item["quantity"],
                            compare=item.get("compare") if compare else None,
                        )
                    )
                    for child in item["children"]:
                        rows.append(
                            _row(
                                child["label"],
                                child["amount"],
                                level + 1,
                                section,
                                account=code,
                                quantity=child["quantity"],
                                subconto=1,
                                compare=child.get("compare") if compare else None,
                            )
                        )

    for section in (ASSET, LIABILITY):
        rows.append(_row("Σ " + section, totals[section], 0, section, bold=1, compare=compare_totals[section]))
    control_compare = flt(compare_totals[ASSET] - compare_totals[LIABILITY], 2) if compare else None
    rows.append(
        _row("Актив − Пасив", flt(totals[ASSET] - totals[LIABILITY], 2), 0, None, bold=1, control=1, compare=control_compare)
    )
    for row in rows:
        total = totals.get(row["section"])
        row["share"] = flt(row["balance"] / total * 100, 1) if total and not row["control"] else None
    return rows


def _row(label, balance, indent, section, bold=0, account=None, control=0, quantity=None, subconto=0, compare=None):
    row = {
        "label": _(label) if not account else label,
        "quantity": quantity,
        "subconto": subconto,
        "balance": balance,
        "indent": indent,
        "section": section,
        "account": account,
        "bold": bold,
        "control": control,
        "negative": 1 if balance < 0 else 0,
    }
    if compare is not None:
        row["balance_compare"] = compare
        row["change"] = flt(balance - compare, 2)
    return row
