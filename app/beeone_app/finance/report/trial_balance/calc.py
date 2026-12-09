"""Trial Balance calculation by accounts (FIN-341): opening balance, turnovers, closing balance.

Turnovers and balances come from ``frappe.beeone.accounting_query`` over the register «Management Entry»;
it reads whole months from Management Totals and the edge days from the entries (see ``periods.split``).
Subconto levels (FIN-342) expand an account row into subconto rows; quantity, currency amounts,
off-balance accounts and «Лише з рухом» are FIN-343, presentation is FIN-344.

A cell of numbers is [opening, turnover Dr, turnover Cr] for the amount, then for the quantity, then for
the currency amount (debit +, credit −), and the set of currencies met in it.
"""

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, flt, getdate

from beeone_app.ledger.report import structure

REGISTER = "Management Entry"
SHOW_TURNOVER = "Обороти"
SHOW_BALANCE = "Тільки сальдо"
SHOW_BOTH = "Обороти і сальдо"

AMOUNTS = (
    "opening_debit",
    "opening_credit",
    "turnover_debit",
    "turnover_credit",
    "closing_debit",
    "closing_credit",
)
QUANTITY = "quantity_"
CURRENCY_AMOUNT = "currency_amount_"
MOVEMENT = ("turnover_debit", "turnover_credit")


def _organizations(filters):
    """The chosen organization, else every organization the user may read."""
    if filters.get("organization"):
        return [filters.organization]
    return frappe.get_list("Organization", pluck="name", limit_page_length=0)


def _chart():
    return frappe.get_all(
        "Management Account",
        filters={"deletion_mark": 0},
        fields=["name", "code", "parent_account", "is_group", "off_balance", "quantity_accounting", "currency_accounting"],
        order_by="code",
        limit_page_length=0,
    )


def split_balance(net, precision=2):
    """Net balance (debit minus credit) -> (debit, credit); one of the two is zero."""
    net = flt(net, precision)
    return (net, 0.0) if net > 0 else (0.0, -net)


def _new_cell():
    return [0.0] * 9 + [set()]


def _merge_cells(cells):
    out = _new_cell()
    for cell in cells:
        for i in range(9):
            out[i] += cell[i]
        out[9] |= cell[9]
    return out


def _leaf_row(account, cell, has_quantity=False, has_currency=False):
    """One row: opening, turnover and closing = opening + turnover (debit +, credit −).

    Quantity (3 places) only for a quantitative account, currency amount only for a currency one.
    """
    row = {"account": account.name if account else None, "indent": 0}
    for offset, prefix, precision, wanted in ((0, "", 2, True), (3, QUANTITY, 3, has_quantity), (6, CURRENCY_AMOUNT, 2, has_currency)):
        if not wanted:
            continue
        opening, debit, credit = cell[offset], flt(cell[offset + 1], precision), flt(cell[offset + 2], precision)
        row[prefix + "opening_debit"], row[prefix + "opening_credit"] = split_balance(opening, precision)
        row[prefix + "turnover_debit"], row[prefix + "turnover_credit"] = debit, credit
        row[prefix + "closing_debit"], row[prefix + "closing_credit"] = split_balance(flt(opening, precision) + debit - credit, precision)
    if has_currency:
        row["_currencies"] = set(cell[9])
    return row


def _numbers(row):
    for field in AMOUNTS:
        for prefix in ("", QUANTITY, CURRENCY_AMOUNT):
            yield prefix + field, row.get(prefix + field)


def _is_empty(row):
    """No balance and no turnover in any indicator: such a row is never shown."""
    return not any(value for _field, value in _numbers(row))


def _has_movement(row):
    return any(value for field, value in _numbers(row) if field.endswith(MOVEMENT))


def _has_measure(row):
    """A value of the quantity or the currency amount."""
    return any(value for field, value in _numbers(row) if field.startswith((QUANTITY, CURRENCY_AMOUNT)))


def _hidden(row, only_with_movement):
    return _is_empty(row) or (only_with_movement and not _has_movement(row))


def _add(target, row):
    for field, value in _numbers(row):
        if value is None:
            continue
        precision = 3 if field.startswith(QUANTITY) else 2
        target[field] = flt(target.get(field, 0) + value, precision)
    if row.get("_currencies"):
        target.setdefault("_currencies", set()).update(row["_currencies"])


def _finish(rows):
    """Currency amount of a row that mixes currencies is left blank; the service key goes away."""
    for row in rows:
        currencies = row.pop("_currencies", None)
        if currencies and len(currencies) > 1:
            for field in AMOUNTS:
                row.pop(CURRENCY_AMOUNT + field, None)
    return rows


def _read(groups, organizations, start, end, currency, by_currency, levels, types, data, cur_data):
    """Turnovers and opening balances of the groups into data[account][path] and cur_data[account][currency]."""
    if not groups:
        return
    turnovers = aq.acc_turnover(REGISTER, start, add_days(end, 1), groups, organizations, currency, by_currency, n_levels=levels)
    balances = aq.acc_balance(REGISTER, add_days(start, -1), groups, organizations, currency, by_currency, n_levels=levels)

    def cells(name, values, cur):
        path = values[: len(types.get(name, ()))][:levels]
        found = [data.setdefault(name, {}).setdefault(path, _new_cell())]
        if by_currency and cur:
            found.append(cur_data.setdefault(name, {}).setdefault(cur, _new_cell()))
        return found

    for (name, values, cur), vec in turnovers.items():
        for cell in cells(name, values, cur):
            cell[1] += vec[0]
            cell[2] += vec[1]
            cell[4] += vec[2]
            cell[5] += vec[3]
            cell[7] += vec[4]
            cell[8] += vec[5]
            if cur and (vec[4] or vec[5]):
                cell[9].add(cur)
    for (name, values, cur), bal in balances.items():
        for cell in cells(name, values, cur):
            cell[0] += bal["amount"]
            cell[3] += bal["quantity"]
            cell[6] += bal["currency_amount"]
            if cur and bal["currency_amount"]:
                cell[9].add(cur)


def calculate(filters):
    """Rows of the report by accounts: groups of accounts -> accounts by code, then the total row «Разом»."""
    start, end = getdate(filters.period_from), getdate(filters.period_to)
    organizations = _organizations(filters)
    if not organizations:
        return []

    chart = _chart()
    by_name = {a.name: a for a in chart}
    if filters.get("preset_accounts") and not filters.get("accounts"):
        return []
    if filters.get("accounts"):
        wanted = set(filters.accounts)
        root = filters.get("account")
    else:
        wanted = {a.name for a in chart if not a.is_group}
        root = None
    leaves = [a for a in chart if a.name in wanted and not a.is_group]
    if not filters.get("show_off_balance"):
        leaves = [a for a in leaves if not a.off_balance]
    if not leaves:
        return []

    levels = int(filters.get("subconto_levels") or 0)
    types = _subconto_types([a.name for a in leaves])
    wanted_filters = [(i, filters.get(f"subconto_{i + 1}")) for i in range(3) if filters.get(f"subconto_{i + 1}")]
    by_group = {}
    for account in leaves:
        count = len(types.get(account.name, ()))
        if any(i >= count for i, _value in wanted_filters):
            continue  # the account has no such subconto: the filter excludes it
        used = min(levels, count)
        by_group.setdefault((used, count if wanted_filters else None, bool(account.currency_accounting)), []).append(account.name)
    if not by_group:
        return []
    plain, in_currency = [], []
    for (used, _count, is_currency), names in by_group.items():
        group = aq.Group(
            names,
            level_slots=list(range(used)) + [None] * (levels - used),
            filters=[(i, [value]) for i, value in wanted_filters],
        )
        (in_currency if is_currency else plain).append(group)

    # data[account][path of subconto values] and cur_data[account][currency]: a cell of numbers each
    data, cur_data = {}, {}
    _read(plain, organizations, start, end, None, False, levels, types, data, cur_data)
    # the currency parameter limits only the currency accounts; they are read per currency
    _read(in_currency, organizations, start, end, filters.get("currency") or None, True, levels, types, data, cur_data)

    # «Документ-реєстратор» among the levels: the movements of the period by their documents under the deepest rows
    documents = None
    if filters.get("_by_registrar"):
        accounts = [name for names in by_group.values() for name in names]
        documents = _registrar_cells(
            [a for a in leaves if a.name in set(accounts)], levels, types, wanted_filters, organizations, start, end,
            filters.get("currency") or None,
        )

    only_moving = bool(filters.get("only_with_movement"))
    # «Сума» off: an account with neither quantity nor currency amount has nothing to show
    measured_only = not structure.with_amount(filters)
    leaf_rows = {}
    sub_rows = {}
    for account in leaves:
        cells = data.get(account.name, {})
        if wanted_filters and not cells:
            continue
        row = _leaf_row(account, _merge_cells(cells.values()), account.quantity_accounting, account.currency_accounting)
        if _hidden(row, only_moving) or (measured_only and not _has_measure(row)):
            continue
        leaf_rows[account.name] = row
        subs = _currency_rows(cur_data.get(account.name, {}), account, only_moving)
        if levels and cells and types.get(account.name):
            subs += _subconto_rows(types[account.name], cells, levels, only_moving, account, documents)
        elif documents is not None:
            subs += _registrar_rows(documents, account, (), cells, 0)
        if subs:
            sub_rows[account.name] = subs

    # groups: ancestors of the shown accounts; with an account filter only the group itself and below
    group_rows = {}
    for name, leaf in leaf_rows.items():
        parent = by_name[name].parent_account
        while parent and parent in by_name:
            if root and not _is_under(by_name, parent, root):
                break
            group_rows.setdefault(parent, {"account": parent, "indent": 0, "is_group": 1})
            _add(group_rows[parent], leaf)
            parent = by_name[parent].parent_account

    rows = _tree(by_name, leaf_rows, group_rows, sub_rows)

    total = {"account": None, "subconto": _("Total"), "is_total": 1}
    for account in leaves:
        if account.name in leaf_rows and not account.off_balance:
            _add(total, {f: leaf_rows[account.name][f] for f in AMOUNTS})  # quantity and currency are not totalled
    for field in AMOUNTS:
        total.setdefault(field, 0.0)
    rows.append(total)
    return _apply_show(_finish(rows), filters.get("show"))


def _is_under(by_name, name, root):
    """True when `name` is `root` or one of its descendants."""
    while name and name in by_name:
        if name == root:
            return True
        name = by_name[name].parent_account
    return False


def _tree(by_name, leaf_rows, group_rows, sub_rows=None):
    """Flatten group -> account (-> subconto rows) in code order, indent by depth."""
    sub_rows = sub_rows or {}
    shown = set(leaf_rows) | set(group_rows)
    children = {}
    for name in shown:
        children.setdefault(by_name[name].parent_account if by_name[name].parent_account in shown else None, []).append(name)
    out = []

    def walk(parent, depth):
        for name in sorted(children.get(parent, []), key=lambda n: by_name[n].code or n):
            row = group_rows.get(name) or leaf_rows[name]
            row["indent"] = depth
            out.append(row)
            for sub in sub_rows.get(name, ()):
                sub["indent"] += depth + 1
                out.append(sub)
            walk(name, depth + 1)

    walk(None, 0)
    return out


def _apply_show(rows, show):
    """«Тільки сальдо» drops turnover_*; «Обороти» drops opening_* and closing_* (also of quantity and currency)."""
    drop = {SHOW_BALANCE: ("turnover_",), SHOW_TURNOVER: ("opening_", "closing_")}.get(show, ())
    if drop:
        for row in rows:
            for field, _value in _numbers(row):
                if field.removeprefix(QUANTITY).removeprefix(CURRENCY_AMOUNT).startswith(drop):
                    row.pop(field, None)
    return rows


UNSPECIFIED = "<не вказано>"


def _subconto_types(accounts):
    """{account: [reference_doctype by row order]} of the Management Account Subconto tables."""
    out = {}
    if not accounts:
        return out
    rows = frappe.get_all(
        "Management Account Subconto",
        filters={"parent": ["in", accounts], "parenttype": "Management Account"},
        fields=["parent", "reference_doctype"],
        order_by="idx",
        limit_page_length=0,
    )
    for r in rows:
        out.setdefault(r.parent, []).append(r.reference_doctype)
    return out


def _titles(doctype, names):
    """{name: presentation} of the values: the title field of the DocType, else the name."""
    names = [n for n in names if n]
    if not names:
        return {}
    field = frappe.get_meta(doctype).title_field
    if not field or field == "name":
        return {n: n for n in names}
    found = frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", field], limit_page_length=0)
    out = {r.name: r.get(field) or r.name for r in found}
    return {n: out.get(n, n) for n in names}


def _subconto_rows(types, cells, levels, only_with_movement, account, documents=None):
    """Subconto rows of one account, depth first, siblings by presentation ascending.

    Every row is the sum of its descendants; its sign is its own (opening + turnover per row).
    Empty value -> «<не вказано>». `indent` here is relative to the account row. With `documents`
    («Документ-реєстратор», `_registrar_cells`) the rows of the deepest level carry their documents.
    """
    depth = min(levels, len(types))
    titles = {}
    for i in range(depth):
        titles[i] = _titles(types[i], {path[i] for path in cells if len(path) > i})

    out = []

    def walk(prefix):
        i = len(prefix)
        values = {path[i] for path in cells if path[: i] == prefix and len(path) > i}
        for value in sorted(values, key=lambda v: ((v == ""), (titles[i].get(v) or v).casefold())):
            path = prefix + (value,)
            row = _leaf_row(
                None,
                _merge_cells(c for p, c in cells.items() if p[: i + 1] == path),
                account.quantity_accounting,
                account.currency_accounting,
            )
            row["account"] = None
            row["subconto"] = titles[i].get(value) or value or UNSPECIFIED
            row["subconto_type"] = types[i]
            row["indent"] = i
            if not _hidden(row, only_with_movement):
                out.append(row)
                if i + 1 < depth:
                    walk(path)
                elif documents is not None:
                    out.extend(_registrar_rows(documents, account, path, cells, i + 1))

    walk(())
    return out


def _currency_rows(by_currency, account, only_with_movement):
    """Rows of a currency account by currency, under the account row, in the order of the currency code."""
    out = []
    for code in sorted(by_currency):
        row = _leaf_row(None, by_currency[code], account.quantity_accounting, True)
        row["account"] = None
        row["subconto"] = code
        row["subconto_type"] = "Currency"
        if not _hidden(row, only_with_movement):
            out.append(row)
    return out


def _registrar_cells(accounts, levels, types, wanted_filters, organizations, start, end, currency):
    """«Документ-реєстратор» (administration/report/registrar_level): the turnovers of the period by account, path of
    subconto values (as the cells of `calculate`) and document: {(account, path): {key: [cell, (date, time)]}}, the
    key "<registrar type>\x1f<registrar>". The entries are read on both sides, as `accounting_query` does."""
    from beeone_app.administration.report import registrar_level

    out = {}
    if not accounts:
        return out
    info = {a.name: a for a in accounts}
    for side, offset in (("debit", 1), ("credit", 2)):
        conditions = [
            "posting_date >= %(start)s", "posting_date < %(end)s", f"{side}_account in %(accounts)s",
        ]
        values = {"start": start, "end": add_days(end, 1), "accounts": tuple(info)}
        if organizations:
            conditions.append("organization in %(organizations)s")
            values["organizations"] = tuple(organizations)
        for i, value in wanted_filters:
            conditions.append(f"subconto_{side}_{i + 1} = %(subconto_{i})s")
            values[f"subconto_{i}"] = value
        if currency:  # the currency parameter limits only the currency accounts
            conditions.append(f"(currency = %(currency)s or {side}_account in %(plain)s)")
            values["currency"] = currency
            values["plain"] = tuple([a for a, acc in info.items() if not acc.currency_accounting] or [""])
        subconto = ", ".join(f"subconto_{side}_{i}" for i in (1, 2, 3))
        rows = frappe.db.sql(
            f"""select {side}_account as account, {subconto}, currency, registrar_type, registrar,
                    min(posting_date) as moment, sum(amount) as amount, sum(quantity_{side}) as quantity,
                    sum(currency_amount_{side}) as currency_amount
                from `tabManagement Entry` where {" and ".join(conditions)}
                group by {side}_account, {subconto}, currency, registrar_type, registrar""",
            values,
            as_dict=True,
        )
        for r in rows:
            used = min(levels, len(types.get(r.account, ())))
            path = tuple(r.get(f"subconto_{side}_{i + 1}") or "" for i in range(used))
            key = f"{r.registrar_type}{registrar_level.SEP}{r.registrar}"
            entry = out.setdefault((r.account, path), {}).setdefault(key, [_new_cell(), None])
            cell = entry[0]
            cell[offset] += flt(r.amount)
            cell[3 + offset] += flt(r.quantity)
            cell[6 + offset] += flt(r.currency_amount)
            if r.currency and r.currency_amount:
                cell[9].add(r.currency)
            moment = (str(r.moment)[:10], str(r.moment)[11:19])
            entry[1] = min(entry[1], moment) if entry[1] else moment
    return out


def _registrar_rows(documents, account, path, cells, indent):
    """The rows «Документ-реєстратор» under the row of `path` of an account: «Залишок на початок» (when there is one)
    and the documents of the period in their order; the balances run, the opening of a document is the closing of the
    one before (registrar_level). `indent` is relative to the account row."""
    from beeone_app.administration.report import registrar_level

    found = documents.get((account.name, path)) or {}
    whole = _merge_cells(c for p, c in cells.items() if p[: len(path)] == path)
    if not found and not any(whole[i] for i in (1, 2, 4, 5, 7, 8)):
        return []
    titles = registrar_level.titles(set(found))
    running = [whole[0], whole[3], whole[6]]
    out = []

    def add(label, cell, key):
        for n, offset in enumerate((0, 3, 6)):
            cell[offset] = running[n]
            running[n] += cell[offset + 1] - cell[offset + 2]
        row = _leaf_row(None, cell, account.quantity_accounting, account.currency_accounting)
        row.update({"account": None, "subconto": label, "subconto_type": None, "indent": indent, registrar_level.KEY: key})
        if key:
            row["bo_document"] = registrar_level.document(key, label)
        out.append(row)

    if any(running):
        add(titles[""], _new_cell(), "")
    for key, (cell, _moment) in sorted(found.items(), key=lambda pair: pair[1][1]):
        add(titles.get(key, key), cell, key)
    return out
