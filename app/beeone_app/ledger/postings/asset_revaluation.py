# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting rules of Asset Modernization and Asset Revaluation: МД-1, МП-1…МП-4 (BUH-225).

Source of truth: docs/бухоблік/проводки-документів.md («майно»), docs/майно/модернізація-майна.md,
docs/майно/переоцінка-майна.md (A1, A2).

- МД-1: Дт account of the asset group Кт 152 / 153 / 154 (by the group), `amount`.
- МП-1: Δcost > 0 → Дт account of the group Кт 411 / 412. МП-2: Δdep > 0 → Дт 411 / 412 Кт 131 / 132 / 133.
- МП-3: Δcost < 0 → Дт 411 / 412 Кт account of the group on |Δcost|, and Δdep < 0 → Дт 131 / 132 / 133 Кт 411 / 412 on |Δdep|.
- МП-4 (A2): a write-up that restores an earlier write-down → Дт 411 / 412 Кт 746 (item «Дооцінка необоротних активів»);
  a write-down over the surplus → Дт 975 Кт 411 / 412.
"""

from decimal import Decimal

import frappe

from beeone_app.assets import revaluation
from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.assets import asset_accounts
from beeone_app.ledger.postings.purchases import investment_account
from beeone_app.ledger.postings.subconto import build

MODERNIZATION = "Asset Modernization"
REVALUATION = "Asset Revaluation"
ZERO = Decimal(0)


def _entry(dr: str, cr: str, asset, amount, content: str, **extra) -> dict:
    entry = {
        "dr": dr,
        "dr_subconto": c.lenient(dr, fixed_asset=asset),
        "cr": cr,
        "cr_subconto": c.lenient(cr, fixed_asset=asset),
        "amount": amount,
        "content": content,
    }
    return entry | extra


def _group_accounts(asset) -> tuple[str, str | None, str]:
    """(cost account, wear account, surplus account 411 / 412) of the asset by its group."""
    cost, wear = asset_accounts(asset)
    group = frappe.db.get_value("Fixed Asset", asset, "asset_group") if asset else None
    return cost, wear, revaluation.surplus_account(group)


def _differences(doc) -> tuple[Decimal, Decimal]:
    cost = revaluation.money(doc.get("new_cost")) - revaluation.money(doc.get("old_cost"))
    wear = revaluation.money(doc.get("new_depreciation")) - revaluation.money(doc.get("old_depreciation"))
    return cost, wear


@rule("МД-1", MODERNIZATION)
def rule_md_1(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    amount = c.base(doc, c.d(doc.get("amount")))
    if not doc.get("asset") or amount <= 0:
        return []
    dr, cr = asset_accounts(doc.asset)[0], investment_account(doc.asset)
    return [_entry(dr, cr, doc.asset, amount, "Модернізація необоротного активу")]


@rule("МП-1", REVALUATION, when=lambda ctx: _differences(ctx.doc)[0] > 0)
def rule_mp_1(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    cost_account, _wear, surplus = _group_accounts(doc.asset)
    return [_entry(cost_account, surplus, doc.asset, c.base(doc, _differences(doc)[0]), "Дооцінка первісної вартості")]


@rule("МП-2", REVALUATION, when=lambda ctx: _differences(ctx.doc)[1] > 0)
def rule_mp_2(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    _cost, wear_account, surplus = _group_accounts(doc.asset)
    if not wear_account:
        return []
    return [_entry(surplus, wear_account, doc.asset, c.base(doc, _differences(doc)[1]), "Дооцінка зносу")]


@rule("МП-3", REVALUATION, when=lambda ctx: _differences(ctx.doc)[0] < 0 or _differences(ctx.doc)[1] < 0)
def rule_mp_3(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    cost_account, wear_account, surplus = _group_accounts(doc.asset)
    delta_cost, delta_wear = _differences(doc)
    content = "Уцінка вартості і зносу"
    entries = []
    if delta_cost < 0:
        entries.append(_entry(surplus, cost_account, doc.asset, c.base(doc, -delta_cost), content))
    if delta_wear < 0 and wear_account:
        entries.append(_entry(wear_account, surplus, doc.asset, c.base(doc, -delta_wear), content))
    return entries


def _when_mp_4(ctx: PostingContext) -> bool:
    doc = ctx.doc
    return bool(doc.get("asset")) and revaluation.money(doc.get("fair_value")) != (
        revaluation.money(doc.get("old_cost")) - revaluation.money(doc.get("old_depreciation"))
    )


@rule("МП-4", REVALUATION, when=_when_mp_4)
def rule_mp_4(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    split = revaluation.distribution(doc)
    surplus = split["account"]
    content = "Результат переоцінки в доходах / витратах (НП(С)БО 7 п. 20–21)"
    if split["income"] > 0:
        item = c.predefined_item("asset_revaluation_income")
        return [
            {
                "dr": surplus,
                "dr_subconto": c.lenient(surplus, fixed_asset=doc.asset),
                "cr": "746",
                "cr_subconto": c.lenient("746", income_expense_item=item),
                "amount": c.base(doc, split["income"]),
                "content": content,
            }
        ]
    if split["expense"] > 0:
        return [_entry("975", surplus, doc.asset, c.base(doc, split["expense"]), content)]
    return []
