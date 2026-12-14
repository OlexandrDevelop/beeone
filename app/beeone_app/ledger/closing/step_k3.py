# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Period closing step К3 «Розподіл виробничих витрат» (BUH-115, docs/бухоблік/закриття-періоду.md, «К3»).

(1) The debit balance of 91 goes to 23 between the nomenclature groups with an output in the month, in proportion to
the direct costs of the month (the debit turnover of 23 by group without the entries of К3); the share of a group goes on
to the cost of its output (Дт 26 Кт 23, by the products of the output of the month) and the part of the products sold goes
to the cost of sales (Дт 90х Кт 26, НП(С)БО 16 п. 11); (2) the overhead that is not allocated (no output, no base, a credit
balance) is the cost of sales of the month: Дт 901 / 903 Кт 91 (НП(С)БО 16 п. 16), so 91 has no balance after the step; with a normal
capacity in the Ledger Policy the fixed overhead of a group is allocated within the share actual output / normal capacity
and the rest goes the same way (п. 16); the variable overhead is allocated in full;
(3) the balance of 23 of the service groups with the income 703 in the month is closed to 903; (4) the balance of 23 of
the production groups without output stays as work in progress.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

import frappe
from frappe import _
from frappe.utils import get_first_day, get_last_day, getdate

from beeone_app.ledger.chart import LEDGER_ENTRY
from beeone_app.ledger.entry_writer import write_entries

RULE_CODE = "К3"
OVERHEAD, PRODUCTION, FINISHED, COST_OF_SERVICES, SERVICE_INCOME = "91", "23", "26", "903", "703"
COST_OF_PRODUCTS, COST_OF_SALES = "901", "90"
GROUP, ITEM, DEPARTMENT = "item_category", "income_expense_item", "department"
PRODUCT, WAREHOUSE, BATCH = "item", "warehouse", "batch"
CENT = Decimal("0.01")
SLOTS = (1, 2, 3)


class StepResult(NamedTuple):
    state: str
    messages: list
    entries_count: int = 0
    entries_amount: Decimal = Decimal(0)


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _slot(account: str, kind: str) -> int:
    """The subconto slot (1-based) of the kind on the account, from the chart."""
    kinds = frappe.get_all(
        "Ledger Account Subconto",
        filters={"parent": account, "parenttype": "Ledger Account"},
        pluck="subconto_kind",
        order_by="idx",
    )
    return kinds.index(kind) + 1


def _own_k3(doc) -> str:
    """SQL condition that leaves out the earlier entries of К3 of this document (they are replaced)."""
    return "not (registrar_type = %(rt)s and registrar = %(rn)s and rule_code = %(rule)s)"


def _params(doc, first_day, last_day) -> dict:
    return {
        "org": doc.organization, "first": first_day, "last": last_day,
        "rt": doc.doctype, "rn": doc.name, "rule": RULE_CODE,
    }


def _balances(doc, account: str, kinds: tuple, last_day) -> dict:
    """Debit-positive balance of the account at the end of the month by the subconto kinds, К3 of this document left out."""
    slots = [_slot(account, kind) for kind in kinds]
    result: dict = {}
    for key, amount in _grouped(account, kinds, slots, doc, last_day, "dr"):
        result[key] = result.get(key, Decimal(0)) + amount
    for key, amount in _grouped(account, kinds, slots, doc, last_day, "cr"):
        result[key] = result.get(key, Decimal(0)) - amount
    return result


def _grouped(account, kinds, slots, doc, last_day, side, first_day=None, corr=None):
    """(subconto tuple, sum) of the entries of the account on the side by the subconto kinds."""
    other = "cr" if side == "dr" else "dr"
    columns = ", ".join(f"subconto_{side}_{slot}" for slot in slots)
    where = f"organization = %(org)s and account_{side} = %(acc)s and posting_date <= %(last)s and {_own_k3(doc)}"
    values = {**_params(doc, first_day, last_day), "acc": account}
    if first_day:
        where += " and posting_date >= %(first)s"
    if corr:
        where += f" and account_{other} = %(corr)s"
        values["corr"] = corr
    rows = frappe.db.sql(
        f"select {columns}, sum(amount) from `tabLedger Entry` where {where} group by {columns}", values
    )
    return [(tuple(row[:-1]), _d(row[-1])) for row in rows]


def _split(total: Decimal, bases: list[tuple]) -> list[tuple]:
    """Share the total in proportion to the bases, to the cent; the last one takes the rest so that the sum is the total."""
    whole = sum((base for _key, base in bases), Decimal(0))
    shares, given = [], Decimal(0)
    for index, (key, base) in enumerate(bases):
        share = total - given if index == len(bases) - 1 else (total * base / whole).quantize(CENT, rounding=ROUND_HALF_UP)
        given += share
        shares.append((key, share))
    return shares


def _policy_capacity(doc, last_day) -> tuple[dict, set]:
    """({group: normal output}, {variable expense items}) of the Ledger Policy valid at the end of the month (НП(С)БО 16 п. 16);
    no normal capacity in the policy gives ({}, set()) and К3 allocates the whole overhead."""
    name = frappe.db.get_value(
        "Ledger Policy", {"organization": doc.organization, "period": ["<=", last_day]}, "name", order_by="period desc"
    )
    if not name:
        return {}, set()
    filters = {"parent": name, "parenttype": "Ledger Policy"}
    capacity = {
        row.item_category: _d(row.quantity)
        for row in frappe.get_all("Ledger Policy Capacity", filters, ["item_category", "quantity"])
        if _d(row.quantity) > 0
    }
    if not capacity:
        return {}, set()
    variable = set(
        frappe.get_all("Ledger Policy Overhead Item", {**filters, "cost_kind": "variable"}, pluck="income_expense_item")
    )
    return capacity, variable


def _output_quantities(doc, first_day, last_day) -> dict:
    """{group: quantity} of the output of the month: the quantity of Дт 26 Кт 23 by the group of 23."""
    group_slot = _slot(PRODUCTION, GROUP)
    rows = frappe.db.sql(
        f"""select subconto_cr_{group_slot}, sum(qty_dr) from `tabLedger Entry`
        where organization = %(org)s and account_dr = %(fin)s and account_cr = %(prod)s
        and posting_date between %(first)s and %(last)s and {_own_k3(doc)} group by subconto_cr_{group_slot}""",
        {**_params(doc, first_day, last_day), "fin": FINISHED, "prod": PRODUCTION},
    )
    return {group: _d(quantity) for group, quantity in rows if group}


def _load_factors(doc, first_day, last_day, groups) -> tuple[dict, set]:
    """({group: share of the fixed overhead that goes to 23}, {variable items}): the actual output / the normal capacity of
    the group, at most 1 (НП(С)БО 16 п. 16); a group without a normal capacity has no entry (the whole overhead goes to 23)."""
    capacity, variable = _policy_capacity(doc, last_day)
    if not capacity:
        return {}, set()
    output = _output_quantities(doc, first_day, last_day)
    factors = {}
    for group in groups:
        if group in capacity:
            factors[group] = min(Decimal(1), output.get(group, Decimal(0)) / capacity[group])
    return factors, variable


def _allocation_entries(doc, first_day, last_day, messages) -> tuple[list[dict], set, list[tuple]]:
    """(1) 91 -> 23 between the groups with an output in the month; also returns those groups and the balances of 91 that
    are not allocated [((СДВ, П), balance)]."""
    # (СДВ; П) of 91 and the groups of 23 in the order of the chart's slots
    overhead = _balances(doc, OVERHEAD, (ITEM, DEPARTMENT), last_day)
    group_slot = _slot(PRODUCTION, GROUP)
    released = {
        key[0]
        for key, amount in _grouped(
            PRODUCTION, (GROUP,), (group_slot,), doc, last_day, "cr", first_day=first_day, corr=FINISHED
        )
        if key[0] and amount > 0
    }
    direct = {
        key[0]: amount
        for key, amount in _grouped(PRODUCTION, (GROUP,), (group_slot,), doc, last_day, "dr", first_day=first_day)
        if key[0] in released and amount > 0
    }
    bases = sorted(direct.items())
    factors, variable = _load_factors(doc, first_day, last_day, [group for group, _base in bases])
    entries, unallocated, unabsorbed = [], [], {}
    for (item, department), balance in sorted(overhead.items(), key=lambda pair: tuple(str(v) for v in pair[0])):
        if not balance:
            continue
        if balance < 0:
            messages.append(
                _("Кредитове сальдо рахунку 91 ({0}) не розподілено: зменшує собівартість реалізації").format(
                    f"{-balance:.2f}".replace(".", ",")
                )
            )
            unallocated.append(((item, department), balance))
            continue
        if not bases:
            unallocated.append(((item, department), balance))
            continue
        for group, share in _split(balance, bases):
            factor = factors.get(group, Decimal(1)) if item not in variable else Decimal(1)
            if factor < 1:
                # the fixed overhead above the actual output / normal capacity is not allocated: the cost of sales
                absorbed = (share * factor).quantize(CENT, rounding=ROUND_HALF_UP)
                unabsorbed[(item, department)] = unabsorbed.get((item, department), Decimal(0)) + share - absorbed
                share = absorbed
                if not share:
                    continue
            entries.append(
                {
                    "account_dr": PRODUCTION,
                    "account_cr": OVERHEAD,
                    "amount": share,
                    "subconto_dr": {GROUP: group, ITEM: item, DEPARTMENT: department},
                    "subconto_cr": {ITEM: item, DEPARTMENT: department},
                    "content": "Розподіл загальновиробничих витрат",
                    "rule_code": RULE_CODE,
                }
            )
    unallocated += [(key, amount) for key, amount in sorted(unabsorbed.items(), key=str) if amount]
    return entries, released, unallocated


def _has_services(doc, first_day, last_day) -> bool:
    """The month has an income from works and services (703) or a cost of them (903)."""
    for account, side in ((SERVICE_INCOME, "cr"), (COST_OF_SERVICES, "dr")):
        found = frappe.db.sql(
            f"""select 1 from `tabLedger Entry` where organization = %(org)s and account_{side} = %(acc)s
            and posting_date between %(first)s and %(last)s and {_own_k3(doc)} limit 1""",
            {**_params(doc, first_day, last_day), "acc": account},
        )
        if found:
            return True
    return False


def _unallocated_entries(doc, first_day, last_day, unallocated) -> list[dict]:
    """(2) The overhead that is not allocated is the cost of sales of the month (НП(С)БО 16 п. 16): Дт 903 Кт 91 when the
    month has works or services, else Дт 901 Кт 91; a credit balance the other way round."""
    if not unallocated:
        return []
    cost_account = COST_OF_SERVICES if _has_services(doc, first_day, last_day) else COST_OF_PRODUCTS
    entries = []
    for (item, department), balance in unallocated:
        overhead_side = {ITEM: item, DEPARTMENT: department}
        entry = {
            "amount": abs(balance),
            "content": "Нерозподілені постійні загальновиробничі витрати",
            "rule_code": RULE_CODE,
        }
        if balance > 0:
            entry |= {"account_dr": cost_account, "account_cr": OVERHEAD, "subconto_cr": overhead_side}
        else:
            entry |= {"account_dr": OVERHEAD, "account_cr": cost_account, "subconto_dr": overhead_side}
        entries.append(entry)
    return entries


def _finished_columns(side: str) -> str:
    """Columns of the product key on 26: item, warehouse, batch and the document type of the batch (a dynamic subconto)."""
    slots = [_slot(FINISHED, kind) for kind in (PRODUCT, WAREHOUSE, BATCH)]
    return ", ".join([f"subconto_{side}_{slot}" for slot in slots] + [f"subconto_{side}_doctype_{slots[-1]}"])


def _finished_key(row) -> tuple:
    """(item, warehouse, (document type, batch) or None) of the columns of _finished_columns."""
    item, warehouse, batch, doctype = row
    return (item, warehouse, (doctype, batch) if batch else None)


def _output_rows(doc, first_day, last_day, keep_empty=False) -> dict:
    """{group: [((product, warehouse, batch), amount)]} of the output of the month: Дт 26 Кт 23, К3 of this document left out."""
    group_slot = _slot(PRODUCTION, GROUP)
    columns = _finished_columns("dr")
    rows = frappe.db.sql(
        f"""select subconto_cr_{group_slot}, {columns}, sum(amount) from `tabLedger Entry`
        where organization = %(org)s and account_dr = %(fin)s and account_cr = %(prod)s
        and posting_date between %(first)s and %(last)s and {_own_k3(doc)}
        group by subconto_cr_{group_slot}, {columns}""",
        {**_params(doc, first_day, last_day), "fin": FINISHED, "prod": PRODUCTION},
    )
    result: dict = {}
    for row in rows:
        amount = _d(row[-1])
        if (row[0] or keep_empty) and amount > 0:
            result.setdefault(row[0], []).append((_finished_key(row[1:-1]), amount))
    return {group: sorted(items, key=lambda pair: tuple(str(v) for v in pair[0])) for group, items in result.items()}


def _output_entries(doc, first_day, last_day, allocation) -> tuple[list[dict], dict]:
    """(1) The overhead given to a group goes on to the products of its output in proportion to their output cost:
    Дт 26 (product) Кт 23 (group; СДВ; П). Returns the entries and {(product, warehouse, batch): amount}."""
    outputs = _output_rows(doc, first_day, last_day)
    entries, given = [], {}
    for allocated in allocation:
        group = allocated["subconto_dr"][GROUP]
        if group not in outputs:
            continue
        for key, share in _split(allocated["amount"], outputs[group]):
            if not share:
                continue
            given[key] = given.get(key, Decimal(0)) + share
            entries.append(
                {
                    "account_dr": FINISHED,
                    "account_cr": PRODUCTION,
                    "amount": share,
                    "subconto_dr": _product_subconto(key),
                    "subconto_cr": dict(allocated["subconto_dr"]),
                    "content": "Загальновиробничі витрати у собівартості випуску",
                    "rule_code": RULE_CODE,
                }
            )
    return entries, given


def _variance_entries(doc, first_day, last_day, own) -> tuple[list[dict], dict]:
    """(1a) The credit balance of 23 of a group with an output in the month (the output was costed above the costs
    accumulated on 23, e.g. the labour by the operations norm that no payroll entry debited) is the variance of the
    output cost: Дт 23 Кт 26 (product) brings 26 to the actual costs; the part sold goes back from 90х in _sale_entries.
    `own` are the entries of К3 made before (allocation, output). Returns the entries and {product key: -amount}."""
    group_slot = _slot(PRODUCTION, GROUP)
    cells = _balances(doc, PRODUCTION, (GROUP, ITEM, DEPARTMENT), last_day)
    for entry in own:
        for side, sign in (("dr", 1), ("cr", -1)):
            if entry[f"account_{side}"] == PRODUCTION:
                sub = entry[f"subconto_{side}"]
                key = (sub.get(GROUP), sub.get(ITEM), sub.get(DEPARTMENT))
                cells[key] = cells.get(key, Decimal(0)) + sign * entry["amount"]
    by_group: dict = {}
    for key, amount in cells.items():
        by_group[key[0]] = by_group.get(key[0], Decimal(0)) + amount
    # a product without an item category has the empty group: its output is corrected as well
    outputs = _output_rows(doc, first_day, last_day, keep_empty=True)
    entries, given = [], {}
    for group, net in sorted(by_group.items(), key=lambda pair: str(pair[0])):
        if net >= 0 or group not in outputs:
            continue
        credit = sorted(((key, -amount) for key, amount in cells.items() if key[0] == group and amount < 0), key=str)
        for (_group, item, department), part in _split(-net, credit):
            for product, share in _split(part, outputs[group]):
                if not share:
                    continue
                given[product] = given.get(product, Decimal(0)) - share
                entries.append(
                    {
                        "account_dr": PRODUCTION,
                        "account_cr": FINISHED,
                        "amount": share,
                        "subconto_dr": {GROUP: group, ITEM: item, DEPARTMENT: department},
                        "subconto_cr": _product_subconto(product),
                        "content": "Коригування собівартості випуску до фактичних витрат",
                        "rule_code": RULE_CODE,
                    }
                )
    return entries, given


def _product_subconto(key) -> dict:
    return {kind: value for kind, value in zip((PRODUCT, WAREHOUSE, BATCH), key) if value}


def _earlier_overhead(doc, last_day) -> dict:
    """{(product, warehouse, batch): amount} of the overhead on 26 left by the К3 of the earlier closings."""
    result: dict = {}
    for side, sign in (("dr", 1), ("cr", -1)):
        columns = _finished_columns(side)
        rows = frappe.db.sql(
            f"""select {columns}, sum(amount) from `tabLedger Entry`
            where organization = %(org)s and account_{side} = %(fin)s and rule_code = %(rule)s
            and posting_date <= %(last)s and {_own_k3(doc)} group by {columns}""",
            {**_params(doc, None, last_day), "fin": FINISHED},
        )
        for row in rows:
            key = _finished_key(row[:-1])
            result[key] = result.get(key, Decimal(0)) + sign * _d(row[-1])
    return {key: amount for key, amount in result.items() if amount}


def _sold_share(doc, product, first_day, last_day) -> tuple[Decimal, list[tuple]]:
    """The share of the product sold in the month (sold / (opening + received), at most 1) and the sales rows
    [((account, subconto), quantity)] of the month: Дт 90х Кт 26 less the returns Дт 26 Кт 90х."""
    product_slot = _slot(FINISHED, PRODUCT)
    values = {**_params(doc, first_day, last_day), "fin": FINISHED, "product": product, "sale": f"{COST_OF_SALES}%"}
    fields = ", ".join(
        f"subconto_{{side}}_kind_{slot}, subconto_{{side}}_doctype_{slot}, subconto_{{side}}_{slot}" for slot in SLOTS
    )
    sales: dict = {}
    for side, other, sign in (("dr", "cr", 1), ("cr", "dr", -1)):
        # the sale credits 26 and debits 90х; a return the other way round
        rows = frappe.db.sql(
            f"""select account_{side}, {fields.format(side=side)}, sum(qty_{other}) from `tabLedger Entry`
            where organization = %(org)s and account_{other} = %(fin)s and subconto_{other}_{product_slot} = %(product)s
            and account_{side} like %(sale)s and posting_date between %(first)s and %(last)s and {_own_k3(doc)}
            group by account_{side}, {fields.format(side=side)}""",
            values,
        )
        for row in rows:
            key = (row[0], tuple(row[1:-1]))
            sales[key] = sales.get(key, Decimal(0)) + sign * _d(row[-1])
    sales = {key: qty for key, qty in sales.items() if qty > 0}
    sold = sum(sales.values(), Decimal(0))
    if not sold:
        return Decimal(0), []
    # the quantity the month could sell: the opening balance and the receipts of the month (not the returns from sales)
    available = frappe.db.sql(
        f"""select coalesce(sum(case when account_dr = %(fin)s and account_cr != %(fin)s
                and (posting_date < %(first)s or account_cr not like %(sale)s) then qty_dr else 0 end), 0)
            - coalesce(sum(case when account_cr = %(fin)s and account_dr != %(fin)s and posting_date < %(first)s
                then qty_cr else 0 end), 0)
        from `tabLedger Entry` where organization = %(org)s and posting_date <= %(last)s and {_own_k3(doc)}
        and ((account_dr = %(fin)s and subconto_dr_{product_slot} = %(product)s)
            or (account_cr = %(fin)s and subconto_cr_{product_slot} = %(product)s))""",
        values,
    )[0][0]
    available = _d(available)
    share = Decimal(1) if available <= sold else sold / available
    return share, sorted(sales.items(), key=lambda pair: (pair[0][0], tuple(str(v) for v in pair[0][1])))


def _sales_subconto(raw) -> dict:
    subconto = {}
    for index in range(0, len(raw), 3):
        kind, doctype, value = raw[index : index + 3]
        if not kind or not value:
            continue
        subconto[kind] = (doctype, value) if frappe.get_cached_value("Subconto Kind", kind, "is_dynamic") else value
    return subconto


def _sale_entries(doc, first_day, last_day, given) -> list[dict]:
    """(1) The overhead on 26 (of this and the earlier closings) of the products sold in the month goes to the cost of
    sales: Дт 90х (the subconto of the sale) Кт 26 (product), by the sold share of the product."""
    pool = _earlier_overhead(doc, last_day)
    for key, amount in given.items():
        pool[key] = pool.get(key, Decimal(0)) + amount
    shares: dict = {}
    entries = []
    for key, amount in sorted(pool.items(), key=lambda pair: tuple(str(v) for v in pair[0])):
        if not amount or not key[0]:
            continue
        if key[0] not in shares:
            shares[key[0]] = _sold_share(doc, key[0], first_day, last_day)
        share, sales = shares[key[0]]
        written = (amount * share).quantize(CENT, rounding=ROUND_HALF_UP)
        if not written or not sales:
            continue
        for (account, raw), part in _split(written, sales):
            if not part:
                continue
            entry = {
                "amount": abs(part),
                "content": "Загальновиробничі витрати у собівартості реалізації",
                "rule_code": RULE_CODE,
            }
            if part > 0:
                entry |= {"account_dr": account, "account_cr": FINISHED, "subconto_dr": _sales_subconto(raw), "subconto_cr": _product_subconto(key)}
            else:
                # the variance below zero: the part sold gives the cost of sales back
                entry |= {"account_dr": FINISHED, "account_cr": account, "subconto_dr": _product_subconto(key), "subconto_cr": _sales_subconto(raw)}
                entry["content"] = "Коригування собівартості реалізації до фактичних витрат"
            entries.append(entry)
    return entries


def _service_entries(doc, first_day, last_day, released) -> list[dict]:
    """(2) 23 of the service groups with the income 703 in the month -> 903."""
    income_slot = _slot(SERVICE_INCOME, GROUP)
    income_groups = {
        key[0]
        for key, amount in _grouped(
            SERVICE_INCOME, (GROUP,), (income_slot,), doc, last_day, "cr", first_day=first_day
        )
        if key[0] and amount > 0
    }
    balances = _balances(doc, PRODUCTION, (GROUP, ITEM, DEPARTMENT), last_day)
    entries = []
    for (group, item, department), balance in sorted(balances.items(), key=lambda pair: tuple(str(v) for v in pair[0])):
        if balance <= 0 or group not in income_groups or group in released:
            continue
        entries.append(
            {
                "account_dr": COST_OF_SERVICES,
                "account_cr": PRODUCTION,
                "amount": balance,
                "subconto_dr": {GROUP: group},
                "subconto_cr": {GROUP: group, ITEM: item, DEPARTMENT: department},
                "content": "Списання собівартості послуг і робіт",
                "rule_code": RULE_CODE,
            }
        )
    return entries


def build_entries(doc) -> tuple[list[dict], list]:
    """The entries of К3 for the closing document and the messages."""
    last_day = getdate(get_last_day(getdate(doc.period)))
    first_day = getdate(get_first_day(getdate(doc.period)))
    messages: list = []
    entries, released, unallocated = _allocation_entries(doc, first_day, last_day, messages)
    output, given = _output_entries(doc, first_day, last_day, entries)
    entries += output
    variance, lowered = _variance_entries(doc, first_day, last_day, entries)
    entries += variance
    for key, amount in lowered.items():
        given[key] = given.get(key, Decimal(0)) + amount
    entries += _sale_entries(doc, first_day, last_day, given)
    entries += _unallocated_entries(doc, first_day, last_day, unallocated)
    entries += _service_entries(doc, first_day, last_day, released)
    return entries, messages


def _kept_entries(doc) -> list[dict]:
    """The entries of the other steps of the document: write_entries replaces the whole set of the registrar."""
    fields = [
        "account_dr", "account_cr", "amount", "qty_dr", "qty_cr", "currency_dr", "currency_cr",
        "currency_amount_dr", "currency_amount_cr", "content", "rule_code", "is_manual",
    ]
    for side in ("dr", "cr"):
        for slot in SLOTS:
            fields += [f"subconto_{side}_{slot}", f"subconto_{side}_kind_{slot}", f"subconto_{side}_doctype_{slot}"]
    rows = frappe.get_all(
        LEDGER_ENTRY,
        filters={"registrar_type": doc.doctype, "registrar": doc.name, "rule_code": ["!=", RULE_CODE]},
        fields=fields,
        order_by="line_no",
    )
    kept = []
    for row in rows:
        entry = {key: row[key] for key in fields if not key.startswith("subconto_")}
        for side in ("dr", "cr"):
            subconto = {}
            for slot in SLOTS:
                kind, value = row[f"subconto_{side}_kind_{slot}"], row[f"subconto_{side}_{slot}"]
                if not kind or not value:
                    continue
                doctype = row[f"subconto_{side}_doctype_{slot}"]
                subconto[kind] = (doctype, value) if frappe.get_cached_value("Subconto Kind", kind, "is_dynamic") else value
            entry[f"subconto_{side}"] = subconto
        kept.append(entry)
    return kept


def run_k3(doc) -> StepResult:
    """Allocate 91 to 23 and close the services to 903; the entries of К3 are replaced, those of the other steps stay."""
    entries, messages = build_entries(doc)
    write_entries(doc, _kept_entries(doc) + entries)
    state = "warning" if messages else "done"
    return StepResult(state, messages, len(entries), sum((entry["amount"] for entry in entries), Decimal(0)))
