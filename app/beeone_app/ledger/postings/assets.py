# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting rules of the subsystem «майно»: ПОМ-1…ПОМ-3, СМ-1…СМ-3 (T-2267). НА-1 is registered by the Depreciation module.

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › майно»).
The account of an asset is given by its asset group (docs: 104 by default, 112 for МНМА, 127 for НМА), the account of the
wear by the same group.

- Asset Acquisition: ПОМ-1 from stock (Дт asset Кт stock, cost of the register «Запаси»), ПОМ-2 from capital investments
  (Кт 152 / 153 / 154), ПОМ-3 surplus (Кт 719, fair value), ПОМ-4 the wear of «100 % при введенні» at commissioning (T-2722).
- Asset Disposal: СМ-1 wear, СМ-2 the residual value written off (976), СМ-3 the residual value of a sold asset (972),
  СМ-4 the surplus of the revaluation of the asset moved to retained earnings (BUH-225).
"""

from decimal import Decimal

import frappe

from beeone_app.assets import revaluation
from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.opening_balances import ASSET_ACCOUNTS, DEFAULT_ASSET_GROUP
from beeone_app.ledger.postings.purchases import investment_account
from beeone_app.ledger.postings.subconto import build

ACQUISITION = "Asset Acquisition"
DISPOSAL = "Asset Disposal"


def asset_accounts(asset) -> tuple[str, str | None]:
    """(cost account, wear account) of the asset by its group."""
    group = frappe.db.get_value("Fixed Asset", asset, "asset_group") if asset else None
    return ASSET_ACCOUNTS.get(group or DEFAULT_ASSET_GROUP, ASSET_ACCOUNTS[DEFAULT_ASSET_GROUP])


def _asset_for_item(doc, item):
    for row in doc.get("assets") or []:
        if c.field(row, "item") == item:
            return c.field(row, "asset")
    rows = doc.get("assets") or []
    return c.field(rows[0], "asset") if rows else None


@rule("ПОМ-1", ACQUISITION, source="register:Stock", when=lambda ctx: c.kind(ctx.doc) == "from_inventory" and c.is_stock_expense(ctx.row))
def rule_pom_1(ctx: PostingContext) -> list[dict]:
    asset = _asset_for_item(ctx.doc, c.field(ctx.row, "item"))
    dr = asset_accounts(asset)[0]
    return c.stock_credit(ctx, dr, build(dr, fixed_asset=asset), "Введення в експлуатацію із запасів")


ONCE_100 = "once_100"
OFF_BALANCE_DEPRECIATION = "09"


def _once_100(ctx: PostingContext) -> bool:
    row = ctx.row
    if not row or not c.field(row, "asset"):
        return False
    method = c.field(row, "depreciation_method") or frappe.db.get_value("Fixed Asset", c.field(row, "asset"), "depreciation_method")
    return method == ONCE_100


@rule("ПОМ-4", ACQUISITION, source="table:assets", when=_once_100)
def rule_pom_4(ctx: PostingContext) -> list[dict]:
    """Як 1С (T-2722): «100 % при введенні» — знос нараховується документом введення: Дт витрат Кт зносу, позабалансовий
    Дт 09; документ «Нарахування амортизації» таких активів у бухобліку вже не проводить (НА-1)."""
    doc, row = ctx.doc, ctx.row
    asset = c.field(row, "asset")
    amount = c.d(c.field(row, "cost")) - c.d(c.field(row, "opening_depreciation"))
    wear = asset_accounts(asset)[1]
    if amount <= 0 or not wear:
        return []
    item = c.field(row, "income_expense_item")
    dr = c.field(row, "expense_account") or c.expense_account(doc, item)
    entries = [{
        "dr": dr, "dr_subconto": c.lenient(dr, income_expense_item=item, department=doc.get("department")),
        "cr": wear, "cr_subconto": build(wear, fixed_asset=asset),
        "amount": amount, "content": "Знос 100 % при введенні в експлуатацію",
    }]
    if frappe.db.exists("Ledger Account", OFF_BALANCE_DEPRECIATION):
        entries.append({"dr": OFF_BALANCE_DEPRECIATION, "dr_subconto": c.lenient(OFF_BALANCE_DEPRECIATION, fixed_asset=asset),
            "amount": amount, "content": "Амортизаційні відрахування"})
    return entries


@rule("ПОМ-2", ACQUISITION, source="table:assets", when=lambda ctx: c.kind(ctx.doc) == "from_investments" and bool(ctx.row))
def rule_pom_2(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    asset, cost = c.field(row, "asset"), c.d(c.field(row, "cost"))
    if not asset or cost <= 0:
        return []
    dr, cr = asset_accounts(asset)[0], investment_account(asset)
    return [
        {
            "dr": dr,
            "dr_subconto": build(dr, fixed_asset=asset),
            "cr": cr,
            "cr_subconto": build(cr, fixed_asset=asset),
            "amount": cost,
            "content": "Введення в експлуатацію",
        }
    ]


@rule("ПОМ-3", ACQUISITION, source="table:assets", when=lambda ctx: c.kind(ctx.doc) == "surplus" and bool(ctx.row))
def rule_pom_3(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    asset, cost = c.field(row, "asset"), c.d(c.field(row, "cost"))
    if not asset or cost <= 0:
        return []
    dr = asset_accounts(asset)[0]
    item = c.predefined_item("surplus_income")
    return [
        {
            "dr": dr,
            "dr_subconto": build(dr, fixed_asset=asset),
            "cr": "719",
            "cr_subconto": c.lenient("719", income_expense_item=item),
            "amount": cost,
            "content": "Лишок майна за інвентаризацією",
        }
    ]


# ---------------------------------------------------------------- Asset Disposal


def _wear(row):
    return c.d(c.field(row, "depreciation_before")) + c.d(c.field(row, "final_depreciation"))


def _residual(row):
    return c.d(c.field(row, "residual_value")) or max(c.d(c.field(row, "cost")) - _wear(row), c.d(0))


@rule("СМ-1", DISPOSAL, source="table:assets", when=lambda ctx: bool(ctx.row) and bool(c.field(ctx.row, "asset")))
def rule_sm_1(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    asset, wear = c.field(row, "asset"), _wear(row)
    cost_account, wear_account = asset_accounts(asset)
    if wear <= 0 or not wear_account:
        return []
    return [
        {
            "dr": wear_account,
            "dr_subconto": build(wear_account, fixed_asset=asset),
            "cr": cost_account,
            "cr_subconto": build(cost_account, fixed_asset=asset),
            "amount": wear,
            "content": "Списання зносу",
        }
    ]


def _residual_entry(ctx: PostingContext, dr: str, content: str) -> list[dict]:
    row = ctx.row
    asset, residual = c.field(row, "asset"), _residual(row)
    if residual <= 0:
        return []
    cost_account = asset_accounts(asset)[0]
    return [
        {
            "dr": dr,
            "dr_subconto": build(dr, fixed_asset=asset),
            "cr": cost_account,
            "cr_subconto": build(cost_account, fixed_asset=asset),
            "amount": residual,
            "content": content,
        }
    ]


@rule("СМ-2", DISPOSAL, source="table:assets", when=lambda ctx: c.kind(ctx.doc) != "sale" and bool(ctx.row) and bool(c.field(ctx.row, "asset")))
def rule_sm_2(ctx: PostingContext) -> list[dict]:
    return _residual_entry(ctx, "976", "Списання залишкової вартості")


@rule("СМ-3", DISPOSAL, source="table:assets", when=lambda ctx: c.kind(ctx.doc) == "sale" and bool(ctx.row) and bool(c.field(ctx.row, "asset")))
def rule_sm_3(ctx: PostingContext) -> list[dict]:
    return _residual_entry(ctx, "972", "Собівартість реалізованих необоротних активів")


def surplus_balance(doc, asset) -> Decimal:
    """Credit balance of 411 / 412 by the asset up to the end of the document day, without the entries of the document."""
    from frappe.utils import getdate

    group = frappe.db.get_value("Fixed Asset", asset, "asset_group")
    account = revaluation.surplus_account(group)
    total = Decimal(0)
    for side, sign in (("cr", 1), ("dr", -1)):
        value = frappe.db.sql(
            f"""select coalesce(sum(amount), 0) from "tabLedger Entry"
            where organization = %s and account_{side} = %s and subconto_{side}_1 = %s and posting_date <= %s
                and not (registrar_type = %s and registrar = %s)""",
            (doc.organization, account, asset, getdate(doc.posting_date), doc.doctype, doc.name or ""),
        )[0][0]
        total += sign * revaluation.money(value)
    return max(total, Decimal(0))


@rule("СМ-4", DISPOSAL, source="table:assets", when=lambda ctx: bool(ctx.row) and bool(c.field(ctx.row, "asset")))
def rule_sm_4(ctx: PostingContext) -> list[dict]:
    asset = c.field(ctx.row, "asset")
    balance = surplus_balance(ctx.doc, asset)
    if balance <= 0:
        return []
    account = revaluation.surplus_account(frappe.db.get_value("Fixed Asset", asset, "asset_group"))
    return [
        {
            "dr": account,
            "dr_subconto": c.lenient(account, fixed_asset=asset),
            "cr": "441",
            "cr_subconto": {},
            "amount": balance,
            "content": "Перенесення дооцінки вибулого активу в нерозподілений прибуток",
        }
    ]
