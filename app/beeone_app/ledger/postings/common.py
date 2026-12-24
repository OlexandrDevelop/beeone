# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Shared helpers of the posting rule modules (docs/бухоблік/проводки-документів.md).

Small and boring on purpose: a rule module states the table row (accounts, subconto, amount) and leaves the lookups here.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.beeone.registers.record_set import RecordSet

from beeone_app.company.settings import get_setting
from beeone_app.ledger.postings.amounts import fix_rounding, to_base
from beeone_app.ledger.postings.settlements import DEBT, entries_from_movements
from beeone_app.ledger.postings.subconto import _account, build
from beeone_app.ledger.postings.vat_flags import is_vat_payer
from beeone_app.ledger.resolver import account_for

VAT_LIABILITY = "643"
VAT_CREDIT = "644"
AUXILIARY = "000"
CENT = Decimal("0.01")
FOREIGN_PAIRS = {"301": "302", "311": "312", "333": "334"}


def d(value) -> Decimal:
    return Decimal(str(value or 0))


def field(obj, name):
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(name)
    if hasattr(obj, "get"):
        return obj.get(name)
    return getattr(obj, name, None)


def kind(doc) -> str | None:
    """The operation kind the rules decide by: the base kind of an extra kind of a money receipt (T-3092)."""
    from beeone_app.money.operation_kinds import base_kind

    return base_kind(doc.get("doctype"), doc.get("operation_kind"))


def accounting_currency() -> str:
    return get_setting("accounting_currency") or "UAH"


def is_foreign(currency) -> bool:
    return bool(currency and currency != accounting_currency())


def foreign_contract_currency(contract) -> str | None:
    """Settlement currency of the contract when it is not the accounting currency."""
    if not contract:
        return None
    currency = frappe.db.get_value("Counterparty Contract", contract, "settlement_currency")
    return currency if is_foreign(currency) else None


def currency_rate(doc) -> tuple:
    """Rate and multiplicity of the document currency: the document's own, else the rate on its date."""
    rate, multiplicity = doc.get("exchange_rate"), doc.get("exchange_multiplicity")
    if rate or not is_foreign(doc.get("currency")):
        return rate, multiplicity
    from beeone_app.sales.doctype.customer_order import pricing

    return pricing._currency_rate(doc.get("currency"), doc.get("posting_date"))


def base(doc, value) -> Decimal:
    """The amount in the accounting currency by the rate of the document (А3); documents without a currency are in UAH."""
    rate, multiplicity = currency_rate(doc)
    return to_base(value, doc.get("currency"), rate, multiplicity, accounting_currency())


def _settled_total(doc, register: str) -> Decimal | None:
    """Σ amounts in the accounting currency of the settlement movements of the document when it offsets an advance of a
    foreign-currency contract (the offset at the rate of the advance, the rest at the rate of the document), else None."""
    rows = register_rows(doc, register)
    offset = any(movement_type(row) == "advance" and row.get("direction") == "expense" for row in rows)
    if not offset or not any(foreign_contract_currency(row.get("contract")) for row in rows):
        return None
    return sum((row["amount"] for row in rows), Decimal(0))


def allocate(doc, key: str, parts: list[tuple], register: str | None = None) -> dict:
    """А3 (T-2823): {part: amount in the accounting currency} of the currency ``parts`` [(part, amount)] of the document.

    Every part goes by the rate of the document (half-up) and the rounding difference of the document goes to the largest
    part (``fix_rounding``): Σ = the document total in the accounting currency, as the settlement register keeps it. With
    ``register`` (a settlement register) and an advance of a foreign-currency contract offset by the document, the total is
    that of its settlement movements — the part offset against the advance at the rate of the advance, the rest at the
    rate of the document (НП(С)БО 21 п. 6, 8); the parts share it in proportion. Cached for one posting of the document.
    """
    flags = getattr(doc, "flags", None)
    if flags is None:
        flags = frappe._dict()
    cache = flags.get("ledger_allocations")
    if cache is None:
        cache = flags.ledger_allocations = {}
    if key in cache:
        return cache[key]
    parts = [(part, d(amount)) for part, amount in parts if d(amount)]
    whole = sum((amount for _part, amount in parts), Decimal(0))
    total = base(doc, whole)
    settled = _settled_total(doc, register) if register and parts else None
    document_amount = d(doc.get("document_amount"))
    if settled is not None and document_amount:
        total = (settled * whole / document_amount).quantize(CENT, rounding=ROUND_HALF_UP)
        entries = [{"part": part, "amount": (total * amount / whole).quantize(CENT, rounding=ROUND_HALF_UP)} for part, amount in parts]
    else:
        entries = [{"part": part, "amount": base(doc, amount)} for part, amount in parts]
    fix_rounding(entries, total)
    cache[key] = {entry["part"]: entry["amount"] for entry in entries}
    return cache[key]


def lenient(account: str, **values) -> dict:
    """Subconto of the account for the kinds it defines: a kind the account has no slot for is dropped (docs name more kinds
    than the chart gives some accounts)."""
    defined = {row.subconto_kind for row in _account(account).get("subconto") or []}
    return build(account, **{key: value for key, value in values.items() if key in defined})


def payer(doc) -> bool:
    """Whether the organization of the document is a VAT payer on its date (А7)."""
    return is_vat_payer(doc.organization, doc.get("posting_date"))


def predefined_item(predefined_id: str) -> str:
    """Name of the predefined item of income and expenses (`predefined_id`), or the id itself when there is none."""
    name = frappe.db.get_value("Income Expense Item", {"predefined_id": predefined_id})
    if not name and frappe.db.exists("Income Expense Item", predefined_id):
        name = predefined_id
    return name or predefined_id


def item_values(item) -> dict:
    if not item:
        return {}
    return frappe.db.get_value("Item", item, ["item_type", "category"], as_dict=True) or {}


def is_stock_item(item) -> bool:
    return item_values(item).get("item_type") == "stock"


def category(item):
    return item_values(item).get("category")


def contract_values(contract) -> dict:
    if not contract:
        return {}
    return (
        frappe.db.get_value("Counterparty Contract", contract, ["counterparty", "contract_kind", "settlement_currency"], as_dict=True)
        or {}
    )


def settlements(doc, contract, counterparty, document=None, *, advance=False, sign=None) -> tuple[str, dict, str | None]:
    """РО(розрахунки / аванси, Д) with its subconto (К; Д; ДР) and the currency of the contract when it is a foreign one.

    ``document`` is the settlement document (DocType, name) or a document object; the document itself by default.
    ``sign`` («debit» / «credit») is the side of the balance the entry makes: a contract «Інше» has 377 for a debit
    balance and 685 for a credit one (docs/бухоблік/рахунки-обліку.md).
    """
    currency = foreign_contract_currency(contract)
    account = account_for(
        "advances" if advance else "settlements", doc.organization, contract=contract, currency=bool(currency), sign=sign
    ).account
    if document is None:
        document = (doc.doctype, doc.name)
    # 377 / 685 of a contract «Інше» may have no slot «Документи розрахунків» in the chart: it is dropped there
    make = lenient if sign else build
    return account, make(account, counterparty=counterparty, contract=contract, settlement_document=document), currency


def add_currency(entry: dict, side: str, currency, amount) -> dict:
    if currency:
        entry[f"currency_{side}"] = currency
        entry[f"currency_amount_{side}"] = amount
    return entry


def loan_account(contract, foreign: bool) -> str:
    """The account of a loan taken without the document field `loan` (НР-6, СР-7, T-2824): the account of the Loan of the
    contract (a short-term non-bank loan is on 685, a long-term one on 505 / 506 …), else a short-term bank credit 601 / 602."""
    found = frappe.db.get_value("Loan", {"contract": contract, "deletion_mark": 0}, "ledger_account") if contract else None
    return found or ("602" if foreign else "601")


def transit_account(currency) -> str:
    """333 for the accounting currency, 334 for a foreign one (the pairs of FOREIGN_PAIRS, T-2824)."""
    return FOREIGN_PAIRS["333"] if is_foreign(currency) else "333"


def cash_account(currency) -> str:
    return "302" if is_foreign(currency) else "301"


def bank_account_code(currency) -> str:
    return "312" if is_foreign(currency) else "311"


def plain(row) -> dict:
    """A movement of a register as a dict with absolute amounts (an expense is stored negative)."""
    data = dict(row) if hasattr(row, "keys") else {key: getattr(row, key, None) for key in row.__dict__}
    data["amount"] = abs(d(data.get("amount")))
    data["amount_currency"] = abs(d(data.get("amount_currency")))
    return data


def register_rows(doc, register: str) -> list:
    """The movements the document wrote into the register, as dicts with absolute amounts."""
    return [plain(row) for row in RecordSet(register, doc.doctype, doc.name).read()]


def settlement_entries(ctx, register: str, sides: dict, opposite, content: str) -> list[dict]:
    """A4: the entries of the movement ``ctx.row`` of a settlement register. ``sides`` gives the side of the settlements /
    advances account by the type of the movement. ``opposite`` is the other side of the entry: a dict, or a function of the
    amount in the accounting currency that returns it (account, subconto, optional currency and its amount)."""
    data = plain(ctx.row)
    if not data["amount"]:
        return []
    result = []
    for entry in entries_from_movements(ctx.doc, register, sides, movements=[data]):
        entry.update(opposite(entry["amount"]) if callable(opposite) else opposite)
        entry["content"] = content
        result.append(entry)
    return result


def debt_type(row) -> bool:
    return str(field(row, "settlement_type") or "").strip().lower() in (DEBT, "борг", "")


# ---------------------------------------------------------------- the register «Запаси» (А6)


def is_stock_expense(row) -> bool:
    """An expense movement of a stock item (the register keeps an expense with a negative quantity)."""
    return bool(row) and bool(field(row, "item")) and d(field(row, "qty")) < 0 and is_stock_item(field(row, "item"))


def is_stock_receipt(row) -> bool:
    return bool(row) and bool(field(row, "item")) and d(field(row, "qty")) > 0 and is_stock_item(field(row, "item"))


def _row_key(row) -> tuple:
    return (field(row, "line_no"), field(row, "item"), str(field(row, "qty")), str(field(row, "amount")))


def ledger_batch_cost(ctx, account) -> Decimal:
    """Вартість видатку рядка регістра «Запаси» за партіями рахунку запасів бухобліку (як 1С, T-2719 / T-2723): видатки
    документа списуються по черзі; кеш на документ."""
    from beeone_app.ledger import stock_batches
    from beeone_app.ledger.postings.engine import _source_rows

    doc = ctx.doc
    flags = getattr(doc, "flags", None)
    if flags is None:
        flags = frappe._dict()
    cache = flags.get("ledger_batch_rows") or {}
    if account not in cache:
        rows = []
        for row in _source_rows(doc, ctx.source):
            item = field(row, "item")
            if d(field(row, "qty")) >= 0 or not item:
                continue
            warehouse = field(row, "warehouse") or doc.get("warehouse")
            if account_for("stock", doc.organization, obj=item, warehouse=warehouse).account == account:
                rows.append((_row_key(row), item, abs(d(field(row, "qty")))))
        cache[account] = stock_batches.costs(doc, account, rows)
        flags.ledger_batch_rows = cache
    return cache[account].get(_row_key(ctx.row), Decimal(0))


def stock_credit(ctx, dr: str, dr_subconto: dict, content: str, *, both_quantities: bool = False, batches: bool = False) -> list[dict]:
    """Дт ``dr`` Кт РО(запаси, Н, С) on the cost and quantity of the expense movement (А6). ``batches``: з політикою
    «Собівартість у бухобліку — партіями при проведенні» вартість — з партій рахунку запасів (як 1С). A zero cost gives the
    quantity alone."""
    doc, row = ctx.doc, ctx.row
    item, warehouse = field(row, "item"), field(row, "warehouse") or doc.get("warehouse")
    cost = abs(d(field(row, "amount"))).quantize(CENT, rounding=ROUND_HALF_UP)
    qty = float(abs(d(field(row, "qty"))))
    cr = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    if batches:
        from beeone_app.ledger.postings.sales_shipment_cost import ledger_cost_on_posting

        if ledger_cost_on_posting(doc):
            cost = ledger_batch_cost(ctx, cr)
    # нульова вартість: кількісний рядок без суми, щоб кількість рахунку запасів збігалася з регістром (T-2822)
    if cost == 0 and not qty:
        return []
    entry = {
        "dr": dr,
        "dr_subconto": dr_subconto,
        "cr": cr,
        "cr_subconto": build(cr, item=item, warehouse=warehouse),
        "amount": cost,
        "qty_cr": qty,
        "content": content,
    }
    if both_quantities:
        entry["qty_dr"] = qty
    return [entry]


def stock_debit(ctx, cr: str, cr_subconto: dict, content: str) -> list[dict]:
    """Дт РО(запаси, Н, С) Кт ``cr`` on the cost and quantity of the receipt movement (А6); a zero cost gives the quantity
    alone."""
    doc, row = ctx.doc, ctx.row
    item, warehouse = field(row, "item"), field(row, "warehouse") or doc.get("warehouse")
    cost = abs(d(field(row, "amount"))).quantize(CENT, rounding=ROUND_HALF_UP)
    qty = float(abs(d(field(row, "qty"))))
    # нульова вартість: кількісний рядок без суми (T-2822)
    if cost == 0 and not qty:
        return []
    dr = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    return [
        {
            "dr": dr,
            "dr_subconto": build(dr, item=item, warehouse=warehouse),
            "cr": cr,
            "cr_subconto": cr_subconto,
            "amount": cost,
            "qty_dr": qty,
            "content": content,
        }
    ]


def cash_flow(predefined_id: str) -> str | None:
    """Name of the predefined Cash Flow Item, or None when the site has no such item."""
    return frappe.db.get_value("Cash Flow Item", {"predefined_id": predefined_id}, "name")


def cash_box_pair(cash_box) -> tuple[str, str] | None:
    """The dynamic subconto value of a cash box: (DocType, name)."""
    return ("Cash Box", cash_box) if cash_box else None


def split(total: Decimal, parts: list[Decimal]) -> list[Decimal]:
    """Split ``total`` in proportion to ``parts`` in cents; the rounding remainder goes to the last non-zero part."""
    whole = sum(parts, Decimal(0))
    if not whole or not total:
        return [Decimal(0) for _ in parts]
    result = [(total * part / whole).quantize(CENT, rounding=ROUND_HALF_UP) for part in parts]
    last = max((i for i, part in enumerate(parts) if part), default=len(parts) - 1)
    result[last] += total - sum(result, Decimal(0))
    return result


# ---------------------------------------------------------------- payment documents (А4)


def movement_type(row) -> str:
    value = str(field(row, "settlement_type") or "").strip().lower()
    return "advance" if value in ("advance", "аванс") else "debt"


def share(doc, base_amount: Decimal, registers: tuple, row=None) -> Decimal:
    """The part of the document amount (in the document currency) that belongs to a movement of ``base_amount``.

    The document amount is spread over all movements in proportion to their base amounts in cents and the rounding rest goes
    to the last non-zero movement (as Bank Payment does, T-3026), so the currency amounts of the entries add up to the
    document amount: 100.00 USD over 3 equal rows is 33.33 + 33.33 + 33.34, not 99.99."""
    rows = [row_ for register in registers for row_ in register_rows(doc, register)]
    whole = d(doc.get("document_amount"))
    if not sum((r["amount"] for r in rows), Decimal(0)):
        return whole
    parts = split(whole, [r["amount"] for r in rows])
    wanted = d(base_amount)
    candidates = [i for i, r in enumerate(rows) if r["amount"] == wanted]
    if not candidates:
        # the amount is not a movement of the document: plain proportion
        return (whole * wanted / sum((r["amount"] for r in rows), Decimal(0))).quantize(CENT, rounding=ROUND_HALF_UP)
    index = candidates[0]
    if len(candidates) > 1 and row is not None:
        # equal rows: each call of a rule takes the next one, so the last of them gets the rest
        flags = getattr(doc, "flags", None)
        if flags is not None:
            claims = flags.get("money_share_claims") or {}
            if id(row) not in claims:
                free = [i for i in candidates if i not in {v[0] for v in claims.values()}]
                claims[id(row)] = (free[0] if free else candidates[-1], row)
            index = claims[id(row)][0]
            flags["money_share_claims"] = claims
    return parts[index]


def settlement_rule(code, doctype, kinds, registers, types, opposite, cash_is, content, register=None):
    """Register the rule of a payment document: a movement of the settlement register -> an entry on the settlements /
    advances account (А4) against the money account of the document.

    ``kinds`` — operation kinds of the document, ``types`` — "debt" / "advance" movements the rule takes,
    ``opposite(doc, side, base_amount, currency_amount)`` — the money side of the entry, ``cash_is`` — "dr" when the money
    account is debited (a receipt of money), "cr" for a payment.
    """
    from beeone_app.ledger.postings import rule as register_rule

    register = register or registers[0]
    settlement_side = "cr" if cash_is == "dr" else "dr"

    def when(ctx):
        return kind(ctx.doc) in kinds and bool(ctx.row) and movement_type(ctx.row) in types

    def func(ctx):
        doc = ctx.doc
        entries = settlement_entries(
            ctx,
            register,
            {"debt": settlement_side, "advance": settlement_side},
            lambda amount: opposite(doc, cash_is, amount, share(doc, amount, registers, ctx.row)),
            content,
        )
        if movement_type(ctx.row) == "debt":
            # А5 (T-2823): the currency debt is closed at its book value, the difference on the date of the payment
            from beeone_app.ledger.postings.fx import settlement_differences

            entries += settlement_differences(doc, entries, settlement_side)
        return entries

    register_rule(code, doctype, source=f"register:{register}", when=when)(func)
    return func


def money_side(side: str, account: str, subconto: dict, base_amount, currency=None, currency_amount=None) -> dict:
    out = {side: account, f"{side}_subconto": subconto, "amount": base_amount}
    if currency and is_foreign(currency):
        out[f"currency_{side}"] = currency
        out[f"currency_amount_{side}"] = currency_amount
    return out


def expense_account(doc, item, row=None) -> str:
    """Рахунок витрат: «Рахунок витрат» рядка або документа (як «Счет затрат» 1С, T-2720), інакше «Рахунки обліку» статті."""
    from beeone_app.ledger.resolver import account_for

    explicit = (field(row, "expense_account") if row is not None else None) or doc.get("expense_account")
    return explicit or account_for("income_expense", doc.organization, obj=item).account
