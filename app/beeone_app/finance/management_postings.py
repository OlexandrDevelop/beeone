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


def _match(code, debits, credits) -> list[tuple]:
    """Pairs of (debit leg, credit leg, amount, debit currency, credit currency): the legs of one group are matched
    in the order of the movements, a leg that is larger than its counterpart is split between several entries."""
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
    left = sum(item["rest"] for item in debits[i:]) + sum(item["rest"] for item in credits[j:])
    if left > TOLERANCE * (len(debits) + len(credits)):
        frappe.throw(f"Не вдалося сформувати управлінську проводку {code}: суми боргів сторін не збігаються на {left:.2f}")
    return pairs


def debt_offset_entries(doc, movements) -> list[dict]:
    kind = doc.get("operation_kind")
    groups: dict[tuple, dict] = {}
    for supplier, register in ((False, CUSTOMER), (True, SUPPLIER)):
        ledger = "supplier" if supplier else "customer"
        for item in _legs(movements, register, supplier):
            code, name = OFFSET_RULES.get((kind, ledger)) or OFFSET_RULES.get((kind, "any")) or (None, None)
            if code:
                groups.setdefault((code, name, item["organization"] or doc.get("organization")), {"debit": [], "credit": []})[
                    item["side"]
                ].append(item)
    chart, rows = _chart(), []
    for (code, name, organization), sides in groups.items():
        for debit, credit, amount, debit_currency, credit_currency in _match(code, sides["debit"], sides["credit"]):
            rows.append(_post(doc, chart, code, name, debit["account"], credit["account"], amount, debit["values"],
                credit["values"], debit_currency, credit_currency, prefer="debit", organization=organization))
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
