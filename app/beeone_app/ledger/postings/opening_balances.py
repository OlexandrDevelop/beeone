# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules for Opening Balance Entry: ВЗ-1…ВЗ-13 (BUH-210).

Source of truth:
- docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › компанія», ВЗ-1…ВЗ-13)
- docs/компанія/введення-початкових-залишків.md
- tasks/бухоблік/BUH-210-opening-balances.md

The correspondence of every balance is the auxiliary account 000, so the balance of 000 after all the opening balances is
zero; the balances the document has no table for (capital, loans, taxes) are entered by a ledger operation against 000.
Rules (a row of the table, only for the matching ``operation_kind``):
- ВЗ-1: Дт РО(запаси, Н, С) (Н; С = business_unit) Кт 000, quantity on the debit side.
- ВЗ-2 / ВЗ-3: Дт 301 / 302 (cash box) or 311 / 312 (bank account) Кт 000; foreign — currency amount on the debit.
- ВЗ-4 / ВЗ-5: customers, debt Дт РО(розрахунки, Д) Кт 000; advance Дт 000 Кт РО(аванси, Д) (К; Д; ДР).
- ВЗ-6 / ВЗ-7: suppliers, debt Дт 000 Кт РО(розрахунки, Д); advance Дт РО(аванси, Д) Кт 000.
- ВЗ-8: Дт 372 (Пр) Кт 000.  ВЗ-9: Дт 000 Кт 661 (Пр); ``pay_period`` is not in the entry.
- ВЗ-10: Дт account of the asset group (НА) Кт 000, initial cost.  ВЗ-11: Дт 000 Кт 131 / 132 / 133 (НА), accumulated depreciation.
- ВЗ-12: Дт РО(запаси на комісії, Н) (Н; К = комісіонер) Кт 000, quantity on the debit side.
- ВЗ-13: Дт 024 (Н; К = комітент), one-sided off-balance entry, quantity on the debit side.
No entries when the organization keeps no ledger on the date (the engine checks it); the engine replaces the whole set on repost.
"""

from decimal import Decimal

import frappe

from beeone_app.company.settings import get_setting
from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.resolver import account_for

DOCTYPE = "Opening Balance Entry"
AUXILIARY = "000"
OFF_BALANCE_COMMISSION = "024"

# asset group -> (cost account, depreciation account) (docs/майно/перерахування.md)
ASSET_ACCOUNTS = {
    "land": ("101", None),
    "buildings": ("103", "131"),
    "machinery": ("104", "131"),
    "vehicles": ("105", "131"),
    "tools_furniture": ("106", "131"),
    "other_fixed": ("109", "131"),
    "low_value": ("112", "132"),
    "intangible": ("127", "133"),
    # T-2828: the other groups of the accounts 10, 11 (wear: 131 for the accounts 10, 132 for the accounts 11)
    "land_improvements": ("102", "131"),
    "animals": ("107", "131"),
    "perennials": ("108", "131"),
    "library": ("111", "132"),
    "temporary_structures": ("113", "132"),
    "natural_resources_tangible": ("114", "132"),
    "returnable_containers": ("115", "132"),
    "rental_items": ("116", "132"),
    "other_tangible": ("117", "132"),
}
DEFAULT_ASSET_GROUP = "machinery"


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _field(obj, name):
    if obj is None:
        return None
    if hasattr(obj, "get"):
        return obj.get(name)
    return getattr(obj, name, None)


def _accounting_currency() -> str:
    return get_setting("accounting_currency") or "UAH"


def _kind(kind):
    def when(ctx: PostingContext) -> bool:
        return ctx.doc.get("operation_kind") == kind

    return when


def _kind_and(kind, predicate):
    def when(ctx: PostingContext) -> bool:
        return ctx.doc.get("operation_kind") == kind and predicate(ctx.row)

    return when


def _is_advance(row) -> bool:
    return str(_field(row, "settlement_type") or "").strip().lower() in ("advance", "аванс")


def _is_debt(row) -> bool:
    return not _is_advance(row)


def _foreign(currency) -> bool:
    return bool(currency and currency != _accounting_currency())


# ---------------------------------------------------------------- ВЗ-1 Запаси


@rule("ВЗ-1", DOCTYPE, source="table:inventory", when=_kind("inventory"))
def rule_vz_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    amount = _d(_field(row, "amount"))
    item = _field(row, "item")
    if not item or not amount:
        return []
    warehouse = doc.get("business_unit")
    dr = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    return [
        {
            "dr": dr,
            "dr_subconto": build(dr, item=item, warehouse=warehouse),
            "cr": AUXILIARY,
            "amount": amount,
            "qty_dr": _d(_field(row, "qty")) * (_d(_field(row, "conversion_factor")) or Decimal(1)),
            "content": "Початковий залишок запасів",
        }
    ]


# ---------------------------------------------------------------- ВЗ-2, ВЗ-3 Гроші


def _cash_entry(ctx: PostingContext, bank: bool) -> list[dict]:
    row = ctx.row
    amount = _d(_field(row, "amount_accounting"))
    if not amount:
        return []
    currency = _field(row, "currency")
    foreign = _foreign(currency)
    if bank:
        dr = "312" if foreign else "311"
        subconto = build(dr, bank_account=_field(row, "bank_account"))
        content = "Початковий залишок на рахунку"
    else:
        dr = "302" if foreign else "301"
        subconto = build(dr, cash_box=("Cash Box", _field(row, "cash_box")) if _field(row, "cash_box") else None)
        content = "Початковий залишок готівки"
    entry = {"dr": dr, "dr_subconto": subconto, "cr": AUXILIARY, "amount": amount, "content": content}
    if foreign:
        entry["currency_dr"] = currency
        entry["currency_amount_dr"] = _d(_field(row, "amount"))
    return [entry]


@rule("ВЗ-2", DOCTYPE, source="table:cash", when=_kind_and("cash", lambda row: _field(row, "cash_type") != "bank"))
def rule_vz_2(ctx: PostingContext) -> list[dict]:
    return _cash_entry(ctx, bank=False)


@rule("ВЗ-3", DOCTYPE, source="table:cash", when=_kind_and("cash", lambda row: _field(row, "cash_type") == "bank"))
def rule_vz_3(ctx: PostingContext) -> list[dict]:
    return _cash_entry(ctx, bank=True)


# ---------------------------------------------------------------- ВЗ-4…ВЗ-7 Розрахунки


def _settlement_entry(ctx: PostingContext, customers: bool, content: str) -> list[dict]:
    """Entry of a settlement row: the settlements / advances account on one side, 000 on the other."""
    doc, row = ctx.doc, ctx.row
    amount = _d(_field(row, "amount"))
    if not amount:
        return []
    advance = _is_advance(row)
    contract = _field(row, "contract")
    currency = _field(row, "currency")
    foreign = _foreign(currency)

    kind = frappe.db.get_value("Counterparty Contract", contract, "contract_kind") if contract else None
    if kind == "other" and not advance:
        account = account_for("settlements", doc.organization, contract=contract, sign="debit" if customers else "credit").account
    else:
        purpose = "advances" if advance else "settlements"
        account = account_for(purpose, doc.organization, contract=contract, currency=foreign).account

    pair_type, pair_name = _field(row, "settlement_document_type"), _field(row, "settlement_document")
    own = advance or _field(row, "settlement_self") or not (pair_type and pair_name)
    document = (doc.doctype, doc.name) if own else (pair_type, pair_name)
    subconto = build(account, counterparty=_field(row, "counterparty"), contract=contract, settlement_document=document)

    # customers: debt Дт / advance Кт; suppliers: debt Кт / advance Дт
    on_debit = customers != advance
    side, other = ("dr", "cr") if on_debit else ("cr", "dr")
    entry = {side: account, f"{side}_subconto": subconto, other: AUXILIARY, "amount": amount, "content": content}
    if foreign:
        entry[f"currency_{side}"] = currency
        entry[f"currency_amount_{side}"] = _d(_field(row, "amount_currency"))
    return [entry]


@rule("ВЗ-4", DOCTYPE, source="table:customer_settlements", when=_kind_and("customer_settlements", _is_debt))
def rule_vz_4(ctx: PostingContext) -> list[dict]:
    return _settlement_entry(ctx, True, "Початковий борг покупця")


@rule("ВЗ-5", DOCTYPE, source="table:customer_settlements", when=_kind_and("customer_settlements", _is_advance))
def rule_vz_5(ctx: PostingContext) -> list[dict]:
    return _settlement_entry(ctx, True, "Початковий аванс покупця")


@rule("ВЗ-6", DOCTYPE, source="table:supplier_settlements", when=_kind_and("supplier_settlements", _is_debt))
def rule_vz_6(ctx: PostingContext) -> list[dict]:
    return _settlement_entry(ctx, False, "Початковий борг постачальнику")


@rule("ВЗ-7", DOCTYPE, source="table:supplier_settlements", when=_kind_and("supplier_settlements", _is_advance))
def rule_vz_7(ctx: PostingContext) -> list[dict]:
    return _settlement_entry(ctx, False, "Початковий аванс постачальнику")


# ---------------------------------------------------------------- ВЗ-8, ВЗ-9 Персонал


@rule("ВЗ-8", DOCTYPE, source="table:advance_holders", when=_kind("advance_holders"))
def rule_vz_8(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    amount = _d(_field(row, "amount"))
    if not amount:
        return []
    entry = {
        "dr": "372",
        "dr_subconto": build("372", employee=_field(row, "employee")),
        "cr": AUXILIARY,
        "amount": amount,
        "content": "Початковий залишок підзвітної особи",
    }
    currency = _field(row, "currency")
    if _foreign(currency):
        entry["currency_dr"] = currency
        entry["currency_amount_dr"] = _d(_field(row, "amount_currency"))
    return [entry]


@rule("ВЗ-9", DOCTYPE, source="table:payroll_settlements", when=_kind("payroll_settlements"))
def rule_vz_9(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    amount = _d(_field(row, "amount"))
    if not amount:
        return []
    return [
        {
            "dr": AUXILIARY,
            "cr": "661",
            "cr_subconto": build("661", employee=_field(row, "employee")),
            "amount": amount,
            "content": "Початкова заборгованість із зарплати",
        }
    ]


# ---------------------------------------------------------------- ВЗ-10, ВЗ-11 Майно


def _asset_accounts(asset) -> tuple[str, str | None]:
    group = frappe.db.get_value("Fixed Asset", asset, "asset_group") if asset else None
    return ASSET_ACCOUNTS.get(group or DEFAULT_ASSET_GROUP, ASSET_ACCOUNTS[DEFAULT_ASSET_GROUP])


@rule("ВЗ-10", DOCTYPE, source="table:fixed_assets", when=_kind("fixed_assets"))
def rule_vz_10(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    cost = _d(_field(row, "initial_cost"))
    asset = _field(row, "asset")
    if not asset or not cost:
        return []
    dr = _asset_accounts(asset)[0]
    return [
        {
            "dr": dr,
            "dr_subconto": build(dr, fixed_asset=asset),
            "cr": AUXILIARY,
            "amount": cost,
            "content": "Первісна вартість необоротного активу",
        }
    ]


@rule("ВЗ-11", DOCTYPE, source="table:fixed_assets", when=_kind("fixed_assets"))
def rule_vz_11(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    depreciation = _d(_field(row, "accumulated_depreciation"))
    asset = _field(row, "asset")
    if not asset or not depreciation:
        return []
    cr = _asset_accounts(asset)[1]
    if not cr:  # land is not depreciated
        return []
    return [
        {
            "dr": AUXILIARY,
            "cr": cr,
            "cr_subconto": build(cr, fixed_asset=asset),
            "amount": depreciation,
            "content": "Знос необоротного активу",
        }
    ]


# ---------------------------------------------------------------- ВЗ-12, ВЗ-13 Запаси на комісії


def _commission_qty(row) -> Decimal:
    return _d(_field(row, "qty")) * (_d(_field(row, "conversion_factor")) or Decimal(1))


@rule("ВЗ-12", DOCTYPE, source="table:commission_stock", when=_kind("commission_out"))
def rule_vz_12(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    amount, item = _d(_field(row, "amount")), _field(row, "item")
    if not item or not amount:
        return []
    dr = account_for("consigned_stock", doc.organization, obj=item).account
    return [
        {
            "dr": dr,
            "dr_subconto": build(dr, item=item, counterparty=_field(row, "counterparty")),
            "cr": AUXILIARY,
            "amount": amount,
            "qty_dr": _commission_qty(row),
            "content": "Початковий залишок товарів, переданих комісіонеру",
        }
    ]


@rule("ВЗ-13", DOCTYPE, source="table:commission_stock", when=_kind("commission_in"))
def rule_vz_13(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    amount, item = _d(_field(row, "amount")), _field(row, "item")
    if not item or not amount:
        return []
    return [
        {
            "dr": OFF_BALANCE_COMMISSION,
            "dr_subconto": build(OFF_BALANCE_COMMISSION, item=item, counterparty=_field(row, "counterparty")),
            "amount": amount,
            "qty_dr": _commission_qty(row),
            "content": "Початковий залишок товарів, прийнятих на комісію",
        }
    ]
