# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Management entries of the money and settlement documents (T-2838).

Rules: УП-АЗ-1…3 (Expense Report), УП-ПК-1/2 (Card Payment), УП-ПМК-1 (Cash Transfer), УП-ВЗЛ-1…6 (Debt Offset),
УП-КБ-1…4 (Debt Adjustment) of docs/фінанси/регістр-управлінський.md. Every builder takes the document and the movements of
the document by the registers (`{register: [row, …]}`, the rows of `make_movements` or the rows stored in the registers):
the amount of an entry is read from those rows (settlements, cash, stock, income and expense), never calculated again.
A normalization error cancels the posting («Не вдалося сформувати управлінську проводку {Дт} — {Кт}: {причина}»).

Settlement leg (the one rule behind УП-ПК, УП-АЗ-3, УП-ВЗЛ and УП-КБ): a movement of a settlement register is an
entry side of its account:

* customers: debt 30.1 (active) — an expense is Кт, a receipt is Дт; advance 30.2 (passive) — an expense is Дт, a receipt Кт;
* suppliers: debt 31.1 (passive) — an expense is Дт, a receipt is Кт; advance 31.2 (active) — an expense is Кт, a receipt Дт.

The entry has one `currency`: when the two sides are in different currencies the side in the accounting currency
gives way, and two foreign currencies keep the side of the settlements (otherwise no currency amount is written).
"""

import frappe

from beeone_app.money.cash_management import _shares

CUSTOMER = "Customer Settlements"
SUPPLIER = "Supplier Settlements"
ADVANCE_HOLDER = "Advance Holder Settlements"
CASH_BALANCE = "Cash Balance"
ACQUIRING = "Acquiring Settlements"
STOCK = "Stock"
INCOME_EXPENSE = "Income Expense"
TOLERANCE = 0.05

CASH_ACCOUNTS = {"cash": ("10.1", "Cash Box"), "bank": ("10.2", "Bank Account")}


def _money(value) -> float:
    return round(abs(float(value or 0)), 2)


def _chart():
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _chart as chart

    return chart()


def _pair(row):
    """The dynamic subconto «документ розрахунків» of a settlement row."""
    pair = (row.get("settlement_document_type"), row.get("settlement_document"))
    return pair if pair[1] else None


def _currency(currency, amount):
    return (currency, _money(amount)) if currency else None


def _contract_currency(contract):
    return frappe.db.get_value("Counterparty Contract", contract, "settlement_currency") if contract else None


def _agree(debit, credit, prefer):
    """One currency per entry: see the module docstring."""
    if not (debit and credit) or debit[0] == credit[0]:
        return debit, credit
    from beeone_app.company.settings import get_setting

    base = get_setting("accounting_currency")
    if debit[0] == base:
        return None, credit
    if credit[0] == base:
        return debit, None
    if prefer == "debit":
        return debit, None
    if prefer == "credit":
        return None, credit
    return None, None


def _post(doc, chart, code, name, debit, credit, amount, debit_values=(), credit_values=(), debit_currency=None,
        credit_currency=None, prefer=None, organization=None, **resources) -> dict:
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _entry

    debit_currency, credit_currency = _agree(debit_currency, credit_currency, prefer)
    if debit_currency:
        resources.update(currency_debit=debit_currency[0], currency_amount_debit=debit_currency[1])
    if credit_currency:
        resources.update(currency_credit=credit_currency[0], currency_amount_credit=credit_currency[1])
    row = _entry(doc, chart, debit, credit, _money(amount), f"{code} {name}", debit_values, credit_values, **resources)
    if organization:
        row["organization"] = organization
    return row


# ---------------------------------------------------------------- settlement legs


def leg(row, supplier=False) -> dict:
    """The entry side of a movement of «Розрахунки з покупцями» / «Розрахунки з постачальниками»."""
    advance = row.get("settlement_type") == "advance"
    expense = row.get("direction") == "expense" or (not row.get("direction") and float(row.get("amount") or 0) < 0)
    if supplier:
        account = "31.2" if advance else "31.1"
        debit = expense != advance
    else:
        account = "30.2" if advance else "30.1"
        debit = expense == advance
    return {
        "account": account,
        "side": "debit" if debit else "credit",
        "organization": row.get("organization"),
        "counterparty": row.get("counterparty"),
        "values": (row.get("counterparty"), row.get("contract"), _pair(row)),
        "amount": _money(row.get("amount")),
        "currency": _currency(_contract_currency(row.get("contract")), row.get("amount_currency")),
    }


def _legs(movements, register, supplier=False):
    return [leg(row, supplier) for row in movements.get(register) or [] if _money(row.get("amount")) or _money(row.get("amount_currency"))]


# ---------------------------------------------------------------- УП-ПК: Card Payment


def card_payment_entries(doc, movements) -> list[dict]:
    refund = doc.get("operation_kind") == "customer_refund"
    code, name = ("УП-ПК-2", "Повернення") if refund else ("УП-ПК-1", "Оплата")
    legs = _legs(movements, CUSTOMER)
    if not legs:
        return []
    total = round(sum(_money(r.get("amount_currency")) for r in movements.get(ACQUIRING) or []), 2)
    shares = _shares(total, [item["amount"] for item in legs])
    chart = _chart()
    terminal = (doc.get("acquiring_terminal"),)
    rows = []
    for item, share in zip(legs, shares):
        money = _currency(doc.get("currency"), share) if share else None
        if refund:
            rows.append(_post(doc, chart, code, name, item["account"], "10.3", item["amount"], item["values"], terminal,
                item["currency"], money, prefer="debit"))
        else:
            rows.append(_post(doc, chart, code, name, "10.3", item["account"], item["amount"], terminal, item["values"],
                money, item["currency"], prefer="credit"))
    return rows


# ---------------------------------------------------------------- УП-АЗ: Expense Report


def expense_report_entries(doc, movements) -> list[dict]:
    chart = _chart()
    holder = (doc.get("advance_holder"), (doc.doctype, doc.name))
    items = []  # (code, name, debit, credit, amount, debit values, debit currency, resources)
    for row in movements.get(STOCK) or []:
        amount, qty = _money(row.get("amount")), round(float(row.get("qty") or 0), 3)
        if amount or qty:
            items.append(("УП-АЗ-1", "Запаси", "20.1", amount, (row.get("warehouse"), row.get("item"), row.get("batch")),
                None, {"quantity_debit": qty}))
    for row in movements.get(INCOME_EXPENSE) or []:
        amount = _money(row.get("expense"))
        if amount:
            items.append(("УП-АЗ-2", "Витрати", "70", amount,
                (row.get("income_expense_item"), row.get("business_line"), row.get("department")), None, {}))
    for row in movements.get(SUPPLIER) or []:
        item = leg(row, supplier=True)
        if item["amount"] or item["currency"]:
            items.append(("УП-АЗ-3", "Оплати постачальникам", item["account"], item["amount"], item["values"],
                item["currency"], {}))
    total = round(sum(_money(r.get("amount_currency")) for r in movements.get(ADVANCE_HOLDER) or []), 2)
    shares = _shares(total, [item[3] for item in items]) if items else []
    rows = []
    for (code, name, debit, amount, values, currency, resources), share in zip(items, shares):
        money = _currency(doc.get("currency"), share) if share else None
        rows.append(_post(doc, chart, code, name, debit, "32", amount, values, holder, currency, money, prefer="debit",
            **resources))
    return rows


# ---------------------------------------------------------------- УП-ПМК: Cash Transfer


def cash_transfer_entries(doc, movements) -> list[dict]:
    """Дт — the target, Кт — the source. The amount is the one that leaves the source (the carrying value moves with
    the money; the difference of the evaluation of the target is the exchange difference of the month closing)."""
    rows = movements.get(CASH_BALANCE) or []
    source = next((r for r in rows if r.get("direction") == "expense"), None)
    target = next((r for r in rows if r.get("direction") == "receipt"), None)
    if not source or not target:
        return []
    (debit, debit_type), (credit, credit_type) = (CASH_ACCOUNTS[r.get("cash_kind")] for r in (target, source))
    return [
        _post(doc, _chart(), "УП-ПМК-1", "Переміщення коштів", debit, credit, _money(source.get("amount")),
            ((target.get("cash_account")),), ((source.get("cash_account")),),
            _currency(target.get("currency"), target.get("amount_currency")),
            _currency(source.get("currency"), source.get("amount_currency")))
    ]


# ---------------------------------------------------------------- УП-ВЗЛ: Debt Offset

OFFSET_RULES = {
    # (operation kind, ledger) -> (code, name)
    ("counter_claims", "any"): ("УП-ВЗЛ-1", "Залік зустрічних вимог"),
    ("inter_organization", "any"): ("УП-ВЗЛ-6", "Між організаціями"),
    ("debt_transfer", "customer"): ("УП-ВЗЛ-2", "Перенесення боргу (покупці)"),
    ("debt_transfer", "supplier"): ("УП-ВЗЛ-3", "Перенесення боргу (постачальники)"),
    ("advance_offset", "customer"): ("УП-ВЗЛ-4", "Зарахування авансу (покупці)"),
    ("advance_offset", "supplier"): ("УП-ВЗЛ-5", "Зарахування авансу (постачальники)"),
}


EXCHANGE_CODES = ("УП-ВЗЛ-1", "УП-ВЗЛ-6")


def _match(code, debits, credits, exchange=False):
    """Pairs of (debit leg, credit leg, amount, debit currency, credit currency): the legs of one group are matched
    in the order of the movements, a leg that is larger than its counterpart is split between several entries.
    Returns (pairs, rest): `rest` is [(leg, amount, currency)] of what is left unmatched. With `exchange` (УП-ВЗЛ-1, УП-ВЗЛ-6)
    the rest is the exchange difference between the sides (А1 of the document); otherwise it is an error."""
    debits = [dict(item, rest=item["amount"], rest_currency=(item["currency"] or (None, 0))[1]) for item in debits]
    credits = [dict(item, rest=item["amount"], rest_currency=(item["currency"] or (None, 0))[1]) for item in credits]

    def take(item, amount):
        full = amount >= item["rest"] - 0.005
        part = item["rest_currency"] if full else round(item["rest_currency"] * amount / item["rest"], 2)
        item["rest"] = round(item["rest"] - amount, 2)
        item["rest_currency"] = round(item["rest_currency"] - part, 2)
        return (item["currency"][0], part) if item["currency"] else None

    pairs, i, j = [], 0, 0
    while i < len(debits) and j < len(credits):
        amount = min(debits[i]["rest"], credits[j]["rest"])
        if amount > 0:
            pairs.append((debits[i], credits[j], amount, take(debits[i], amount), take(credits[j], amount)))
        if debits[i]["rest"] <= 0.005:
            i += 1
        if credits[j]["rest"] <= 0.005:
            j += 1
    rest = [
        (item, item["rest"], (item["currency"][0], item["rest_currency"]) if item["currency"] else None)
        for item in debits[i:] + credits[j:]
        if item["rest"] > 0.005
    ]
    left = sum(amount for _item, amount, _currency in rest)
    if left > TOLERANCE * (len(debits) + len(credits)) and not exchange:
        frappe.throw(f"Не вдалося сформувати управлінську проводку {code}: суми боргів сторін не збігаються на {left:.2f}")
    return pairs, rest


def _foreign_legs(legs) -> bool:
    """Whether a leg is in a foreign currency (the contract currency differs from the accounting currency)."""
    from beeone_app.company.settings import get_setting

    base = get_setting("accounting_currency")
    return any(item["currency"] and item["currency"][0] != base for item in legs)


def debt_offset_entries(doc, movements) -> list[dict]:
    """УП-ВЗЛ-1…6. A one-sided document (only one table of debts is filled: a half of the document of 1С that the loader
    split in two) posts its side against the auxiliary account 00 (Дт 31.1 Кт 00 / Дт 00 Кт 30.1), the pair of halves
    closes 00 to zero and writes nothing to «Доходи і витрати». Two sides of different amounts are the exchange difference
    only when a leg is in a foreign currency (А1); in the accounting currency the difference is an error (T-2864)."""
    kind = doc.get("operation_kind")
    groups: dict[tuple, dict] = {}
    for supplier, register in ((False, CUSTOMER), (True, SUPPLIER)):
        ledger = "supplier" if supplier else "customer"
        for item in _legs(movements, register, supplier):
            item["register"] = register
            code, name = OFFSET_RULES.get((kind, ledger)) or OFFSET_RULES.get((kind, "any")) or (None, None)
            if code:
                groups.setdefault((code, name, item["organization"] or doc.get("organization")), {"debit": [], "credit": []})[
                    item["side"]
                ].append(item)
    chart, rows = _chart(), []
    legs = [item for sides in groups.values() for side in sides.values() for item in side]
    one_sided = len({item["register"] for item in legs}) == 1
    exchange = _foreign_legs(legs)
    for (code, name, organization), sides in groups.items():
        if one_sided and code in EXCHANGE_CODES:
            for item in sides["debit"] + sides["credit"]:
                debit = item["side"] == "debit"
                rows.append(_post(doc, chart, code, f"{name} (допоміжний рахунок)", item["account"] if debit else "00",
                    "00" if debit else item["account"], item["amount"], item["values"] if debit else (),
                    () if debit else item["values"], item["currency"] if debit else None,
                    None if debit else item["currency"], organization=organization))
            continue
        pairs, rest = _match(code, sides["debit"], sides["credit"], exchange=exchange and code in EXCHANGE_CODES)
        for debit, credit, amount, debit_currency, credit_currency in pairs:
            rows.append(_post(doc, chart, code, name, debit["account"], credit["account"], amount, debit["values"],
                credit["values"], debit_currency, credit_currency, prefer="debit", organization=organization))
        # the sides of a foreign-currency document differ (А1): the difference is the exchange difference, as in the closing
        # of the month (УП-ЗМ-3/4); `_match` raises on a difference of the accounting currency
        result_values = (_predefined_item("exchange_loss"), doc.get("business_line"), None)
        gain_values = (_predefined_item("exchange_gain"), doc.get("business_line"))
        for leg_, amount, currency in rest:
            text = f"{name} (курсова різниця)"
            if leg_["side"] == "debit":
                rows.append(_post(doc, chart, code, text, leg_["account"], "60", amount, leg_["values"], gain_values,
                    currency, None, organization=organization))
            else:
                rows.append(_post(doc, chart, code, text, "70", leg_["account"], amount, result_values, leg_["values"],
                    None, currency, organization=organization))
    return rows


def debt_offset_income_expense(doc, entries) -> list[dict]:
    """«Доходи і витрати» of the exchange difference of a Debt Offset: income `exchange_gain` (Кт 60) and expense
    `exchange_loss` (Дт 70) are the turnover of those entries, so that 60/70 and the register agree."""
    gain = round(sum(float(row.get("amount") or 0) for row in entries if row.get("credit_account") == "60"), 2)
    loss = round(sum(float(row.get("amount") or 0) for row in entries if row.get("debit_account") == "70"), 2)
    base = {"organization": doc.get("organization"), "department": None, "business_line": doc.get("business_line")}
    rows = []
    if gain:
        rows.append({**base, "income_expense_item": _predefined_item("exchange_gain"), "income": gain, "expense": 0,
            "direction": "receipt"})
    if loss:
        rows.append({**base, "income_expense_item": _predefined_item("exchange_loss"), "income": 0, "expense": loss,
            "direction": "expense"})
    return rows


# ---------------------------------------------------------------- УП-КБ: Debt Adjustment

ADJUSTMENT_RULES = {
    "write_off_receivable": ("УП-КБ-1", "Списання дебіторської", "bad_debt"),
    "write_off_payable": ("УП-КБ-3", "Списання кредиторської", "payable_write_off_income"),
    "manual": ("УП-КБ-4", "Ручне коригування", None),
}


def _predefined_item(predefined_id):
    return frappe.db.get_value("Income Expense Item", {"predefined_id": predefined_id}, "name") if predefined_id else None


def debt_adjustment_entries(doc, movements) -> list[dict]:
    """The settlement side against 70 (a credit side: the loss, an increase of a payable) or 60 (a debit side: the gain);
    the management chart has no reserve, so `reserve_created` does not change the entry (the loss is recognized in 70)."""
    kind = doc.get("operation_kind")
    code, name, predefined = ADJUSTMENT_RULES.get(kind) or (None, None, None)
    if not code:
        return []
    chart = _chart()
    item = doc.get("income_expense_item") or _predefined_item(predefined)
    result_values = (item, doc.get("business_line"))
    rows, written_off = [], {}
    for supplier, register in ((False, CUSTOMER), (True, SUPPLIER)):
        for each in _legs(movements, register, supplier):
            if each["side"] == "credit":
                rows.append(_post(doc, chart, code, name, "70", each["account"], each["amount"], result_values + (None,),
                    each["values"], None, each["currency"]))
            else:
                rows.append(_post(doc, chart, code, name, each["account"], "60", each["amount"], each["values"],
                    result_values, each["currency"], None))
            if kind == "write_off_receivable" and not supplier:
                written_off[each["counterparty"]] = round(written_off.get(each["counterparty"], 0) + each["amount"], 2)
    for counterparty, amount in written_off.items():
        rows.append(_post(doc, chart, "УП-КБ-2", "Списання дебіторської (позабалансово)", "90.2", None, amount,
            (counterparty,)))
    return rows


# ---------------------------------------------------------------- T-2840: payroll, retail, production

MANAGEMENT = "Management Entry"
PAYROLL_REGISTER = "Payroll Register"
SALES = "Sales Register"
POS_CASH = "POS Cash Register"
WIP = "Work In Progress"
MATERIAL_ELEMENT = "materials"
OTHER_ELEMENT = "other"
LABOUR_ELEMENT = "labour"


def _norm_labour(doc) -> bool:
    """The labour of the document is the norm of «Операції» (a disassembly always; an assembly unless it takes the work in progress):
    nobody debited 20.2 with it, so Production takes it from 70 (T-2843)."""
    return (doc.get("operation_kind") or "assembly") != "assembly" or doc.get("labour_source") != "wip"


def _signed(value) -> float:
    """The amount of a storno entry keeps its sign (a negative amount is the same correspondence in reverse)."""
    return round(float(value or 0), 2)


def _sum(rows, field="amount") -> float:
    return round(sum(float(row.get(field) or 0) for row in rows or []), 2)


def _line(doc):
    from beeone_app.finance.month_closing.business_line import line_of

    return line_of({"business_line": doc.get("business_line")})


def _tax_kind(code):
    return frappe.db.get_value("Tax Kind", {"code": code}) if code else None


def _entry_of(doc, chart, code, name, debit, credit, amount, debit_values=(), credit_values=(), **resources):
    """One entry of a rule; a zero amount without a quantity gives none."""
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _entry

    amount = _signed(amount)
    if not amount and not any(resources.values()):
        return None
    return _entry(doc, chart, debit, credit, amount, f"{code} {name}", debit_values, credit_values, **resources)


# ---------------------------------------------------------------- УП-НЗ: Payroll Accrual


def _queues(rows):
    """{(employee, earning kind, department, business line, production order): [income and expense item, …]} of a table."""
    result = {}
    for row in rows or []:
        key = (row.get("employee"), row.get("earning_kind"), row.get("department"), row.get("business_line"),
            row.get("production_order") or None)
        result.setdefault(key, []).append(row.get("income_expense_item"))
    return result


def _take(queues, key):
    items = queues.get(key) or [None]
    return items.pop(0) if len(items) > 1 else items[0]


def payroll_accrual_entries(doc, movements) -> list[dict]:
    """УП-НЗ-1 Дт 70 Кт 33 (accrual), УП-НЗ-2 Дт 33 Кт 34 (PIT, military levy and other deductions), УП-НЗ-3 Дт 70 Кт 34
    (employer SSC); rows with a production order are debited to 20.2 «Незавершене виробництво» instead of 70 (T-2842): the amount of an entry is the amount of the row of «Нарахування і утримання»; the expense item is the
    one of the row of the document (the register does not keep it)."""
    chart = _chart()
    queues = {"accrued": _queues(doc.get("accruals")), "employer_contribution": _queues(doc.get("contributions"))}
    rows = []
    for row in movements.get(PAYROLL_REGISTER) or []:
        kind, employee = row.get("record_kind"), (row.get("employee"),)
        tax = frappe.db.get_value("Earning Deduction Kind", row.get("earning_kind"), "tax")
        if kind == "withheld":
            entry = _entry_of(doc, chart, "УП-НЗ-2", "Утримання із зарплати", "33", "34", row.get("amount"), employee, (tax,))
        elif kind in queues:
            key = (row.get("employee"), row.get("earning_kind"), row.get("department"), row.get("business_line"),
                row.get("production_order") or None)
            expense = (_take(queues[kind], key), row.get("business_line"), row.get("department"))
            # a row with a production order is work in progress (20.2), not an expense: Production returns it to the products
            account, values = ("20.2", ()) if key[4] else ("70", expense)
            if kind == "accrued":
                entry = _entry_of(doc, chart, "УП-НЗ-1", "Нарахування зарплати", account, "33", row.get("amount"), values, employee)
            else:
                entry = _entry_of(doc, chart, "УП-НЗ-3", "ЄСВ роботодавця", account, "34", row.get("amount"), values,
                    (tax or _tax_kind("ssc"),))
        else:
            continue
        if entry:
            rows.append(entry)
    return rows


# ---------------------------------------------------------------- УП-РЧ, УП-РП, УП-РЗ: retail documents

RETAIL_CODES = {
    "POS Receipt": ("УП-РЧ", "Чек РМК"),
    "POS Return": ("УП-РП", "Повернення по чеку РМК"),
    "Retail Sales Report Doc": ("УП-РЗ", "Звіт про роздрібні продажі"),
}


def _retail_money(doc, movements) -> list[tuple]:
    """[(account, subconto values, weight)] of the money of the document: the cash box (10.1) and every acquiring
    agreement (10.3); a bonus payment moves no money, its weight is None."""
    parts = []
    cash = abs(_sum(movements.get(POS_CASH))) + abs(_sum(movements.get("Cash Balance")))
    if cash:
        box = doc.get("cash_box") or next((r.get("cash_account") for r in movements.get("Cash Balance") or []), None)
        if not box and doc.get("pos_register"):
            box = frappe.db.get_value("POS Register", doc.get("pos_register"), "cash_box")
        parts.append(("10.1", (box,), cash))
    for row in movements.get("Acquiring Settlements") or []:
        if _money(row.get("amount")):
            parts.append(("10.3", (row.get("acquiring_terminal"),), _money(row.get("amount"))))
    bonus = round(
        sum(float(r.get("amount") or 0) for r in doc.get("payments") or [] if r.get("payment_kind") == "bonus"), 2
    )
    if bonus and parts:
        parts.append((None, (), bonus))
    return parts


def _retail_unit(doc):
    unit = doc.get("department") or doc.get("store")
    if not unit and doc.get("pos_register"):
        unit = frappe.db.get_value("POS Register", doc.get("pos_register"), "store")
    return unit


def retail_income_expense(doc, entries) -> list[dict]:
    """«Доходи і витрати» of a receipt, a return and a non-automated report (T-2842): the revenue (income, item `sales_revenue`)
    and the cost of sales (expense, item `cost_of_goods`) are the turnover of the entries УП-РЧ/РП/РЗ-1 and -3 of the same
    document (a return keeps the opposite sign), so 60/70 and the register always agree. The closing of the month adds
    only the correction of the cost (`step_cost.SHIPMENT_POSTED_COST`)."""
    code = RETAIL_CODES[doc.doctype][0]
    income = round(sum(float(row.get("amount") or 0) for row in entries if str(row.get("content") or "").startswith(f"{code}-1")), 2)
    expense = round(sum(float(row.get("amount") or 0) for row in entries if str(row.get("content") or "").startswith(f"{code}-3")), 2)
    base = {"organization": doc.get("organization"), "business_line": _line(doc)}
    rows = []
    if income:
        rows.append({**base, "department": None, "income_expense_item": _predefined_item("sales_revenue"), "income": income,
            "expense": 0, "direction": "receipt"})
    if expense:
        rows.append({**base, "department": _retail_unit(doc), "income_expense_item": _predefined_item("cost_of_goods"),
            "income": 0, "expense": expense, "direction": "expense"})
    return rows


def retail_entries(doc, movements) -> list[dict]:
    """The revenue (Дт 10.1 / 10.3 Кт 60), the VAT (Дт 10.1 / 10.3 Кт 34) and the cost of sales (Дт 70 Кт 20.1) of a receipt,
    a return (the same entries with the opposite sign: the sales and the stock rows of a return are negative / a receipt)
    and a non-automated retail sales report. The amounts are those of «Продажі», «Запаси» and the money registers; the
    revenue and the VAT are divided between the cash box and the acquirers in proportion to the money received."""
    code, name = RETAIL_CODES[doc.doctype]
    chart = _chart()
    rows = []
    sales = movements.get(SALES) or []
    net, vat = _sum(sales), _sum(sales, "vat_amount")
    parts = _retail_money(doc, movements)
    revenue = (_predefined_item("sales_revenue"), doc.get("business_line"))
    weights = [weight for _account, _values, weight in parts]
    for total, credit, credit_values, rule, rule_name in (
        (net, "60", revenue, f"{code}-1", "Виручка"),
        (vat, "34", (_tax_kind("vat"),), f"{code}-2", "ПДВ"),
    ):
        if not total or not parts:
            continue
        for (account, values, _weight), share in zip(parts, _shares(total, weights)):
            if account and share:
                rows.append(_entry_of(doc, chart, rule, rule_name, account, credit, share, values, credit_values))
    unit = _retail_unit(doc)
    cost = (_predefined_item("cost_of_goods"), _line(doc), unit)
    for row in movements.get("Stock") or []:
        entry = _entry_of(doc, chart, f"{code}-3", "Собівартість", "70", "20.1", -_signed(row.get("amount")), cost,
            (row.get("warehouse"), row.get("item"), row.get("batch")))
        if entry:
            rows.append(entry)
    return [row for row in rows if row]


# ---------------------------------------------------------------- УП-ВИ: Production


def production_entries(doc, movements) -> list[dict]:
    """УП-ВИ-1 Дт 20.1 (products) Кт 20.1 (materials), УП-ВИ-2 Дт 20.1 (products) Кт 20.2 (labour and SSC taken from work in progress; the «other»
    costs of «Інші витрати» and the norm of the operations («Оплата праці») are returned from 70). An assembly: the materials expensed and the labour go to the products; a disassembly: the disassembled item
    and the labour go to the components. The cost of a source is divided between the receivers in proportion to their
    cost in «Запаси» (the whole production cost); the quantities are written once per row."""
    chart = _chart()
    sources, receivers = [], []  # (credit account, credit values, amount, quantity, code, name) / (values, amount, quantity)
    for row in movements.get("Stock") or []:
        values = (row.get("warehouse"), row.get("item"), row.get("batch"))
        amount, qty = _signed(row.get("amount")), round(float(row.get("qty") or 0), 3)
        if row.get("direction") == "expense":
            sources.append(("20.1", values, -amount, -qty, "УП-ВИ-1", "Матеріали у собівартість продукції"))
        else:
            receivers.append((values, amount, qty))
    distributed = {}
    for row in movements.get(WIP) or []:
        element = row.get("cost_element")
        if row.get("direction") == "receipt" and element and element != MATERIAL_ELEMENT:
            distributed[element] = round(distributed.get(element, 0) + float(row.get("amount") or 0), 2)
    for element, amount in distributed.items():
        if element == OTHER_ELEMENT:
            # the other costs were expensed by «Інші витрати» (70 and «Доходи і витрати»): Production returns them
            # with the same turnover (`production_income_expense`)
            sources.append(("70", (_predefined_item("other_expenses"), _line(doc), doc.get("department")), amount, 0,
                "УП-ВИ-2", "Розподілені витрати"))
        elif element == LABOUR_ELEMENT and _norm_labour(doc):
            # the norm of the operations is expensed as the payroll without an order (70): Production moves it to the cost
            sources.append(("70", (_predefined_item("payroll"), _line(doc), doc.get("department")), amount, 0,
                "УП-ВИ-2", "Розподілені витрати"))
        else:
            sources.append(("20.2", (), amount, 0, "УП-ВИ-2", "Розподілені витрати"))
    if not receivers:
        return []
    weights = [abs(amount) for _values, amount, _qty in receivers]
    pending = {index: qty for index, (_values, _amount, qty) in enumerate(receivers) if qty}
    rows = []
    for account, values, amount, qty, code, name in sources:
        for index, ((receiver, _cost, _qty), part) in enumerate(zip(receivers, _shares(amount, weights))):
            resources = {}
            if qty and index == 0:
                resources["quantity_credit"] = qty
            if index in pending:
                resources["quantity_debit"] = pending.pop(index)
            entry = _entry_of(doc, chart, code, name, "20.1", account, part, receiver, values, **resources)
            if entry:
                rows.append(entry)
    return rows


def production_income_expense(doc, movements) -> list[dict]:
    """The costs that were expensed (70) and Production takes to the products (УП-ВИ-2 Кт 70): the «other» costs that «Інші витрати»
    expensed (T-2842) and the norm of the operations (item «Оплата праці», T-2843). Each is a negative expense of «Доходи і витрати»
    with the amount of the entry, so that 70 and the register agree in every month."""
    totals = {}
    for row in movements.get(WIP) or []:
        element = row.get("cost_element")
        if row.get("direction") != "receipt":
            continue
        if element == OTHER_ELEMENT:
            item = "other_expenses"
        elif element == LABOUR_ELEMENT and _norm_labour(doc):
            item = "payroll"
        else:
            continue
        totals[item] = round(totals.get(item, 0) + float(row.get("amount") or 0), 2)
    return [
        {
            "organization": doc.get("organization"), "department": doc.get("department"), "business_line": _line(doc),
            "income_expense_item": _predefined_item(item), "income": 0, "expense": -amount, "direction": "expense",
        }
        for item, amount in totals.items()
        if amount
    ]


# ---------------------------------------------------------------- УП-ПН-3, УП-ВН-3: returnable packaging


def packaging_entries(doc, stock_rows, supplier) -> list[dict]:
    """The deposit of the returnable packaging of a Purchase Receipt (УП-ПН-3 Дт 20.1 Кт 31.1) or a Sales Shipment (УП-ВН-3
    Дт 30.1 Кт 20.1) at the cost of the rows of «Запаси» the table «Тара» wrote (T-2842): 20.1 equals «Запаси»."""
    chart = _chart()
    contract = doc.get("contract")
    by_documents = bool(contract) and frappe.db.get_value("Counterparty Contract", contract, "settlement_mode") == "by_documents"
    pair = (doc.doctype, doc.name) if by_documents else None
    partner = (doc.get("counterparty"), contract, pair)
    rows = []
    for row in stock_rows:
        amount, qty = _signed(row.get("amount")), round(abs(float(row.get("qty") or 0)), 3)
        if not (amount or qty):
            continue
        stock = (row.get("warehouse"), row.get("item"), row.get("batch"))
        if supplier:
            entry = _entry_of(doc, chart, "УП-ПН-3", "Застава за тару", "20.1", "31.1", amount, stock, partner, quantity_debit=qty)
        else:
            entry = _entry_of(doc, chart, "УП-ВН-3", "Застава за тару", "30.1", "20.1", -amount, partner, stock, quantity_credit=qty)
        if entry:
            rows.append(entry)
    return rows
