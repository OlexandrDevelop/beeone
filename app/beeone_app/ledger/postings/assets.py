# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of the subsystem «майно»: ПОМ-1…ПОМ-4, СМ-1…СМ-7 (T-2267, T-2816). НА-1 is registered by the Depreciation
module. This is the only place of these rules (T-2816 removed the second set of beeone_app/assets/asset_movements.py).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › майно»).
The account of an asset is given by its asset group (docs: 104 by default, 112 for МНМА, 127 for НМА), the account of the
wear by the same group.

- Asset Acquisition: ПОМ-1 from stock (Дт asset Кт stock, cost of the register «Запаси»), ПОМ-2 from capital investments
  (Кт 152 / 153 / 154), ПОМ-3 surplus (Кт 719, fair value), ПОМ-4 the wear of «100 % при введенні» at commissioning (T-2722).
- Asset Disposal (T-2816): СМ-6 «Дознос при вибутті» (the depreciation of the month of the disposal and the second half
  of «50 % + 50 %») to the expense account of the depreciation parameters, СМ-1 the whole wear (Дт 131 / 132 / 133 Кт the
  asset account), СМ-2 the residual value of a liquidation / free transfer (976) or of a shortage (947), СМ-3 a sale:
  the residual value to «утримувані для продажу» (286) and from it to the cost of the sale (943; the income 712 is ВН-7
  of the shipment), СМ-4 the surplus of the revaluation of the asset moved to retained earnings (BUH-225), СМ-7 the
  compensation of a shortage by the culprit (Дт 375 Кт 716, as СЗ-3 of the stock).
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


def _method_of_row(doc, row):
    """The method the acceptance writes into the depreciation parameters (write_params): the row, else the card — the same
    value НА-1 and СМ-6 read from the parameters (T-3022)."""
    return c.field(row, "depreciation_method") or frappe.db.get_value("Fixed Asset", c.field(row, "asset"), "depreciation_method")


def _once_100(ctx: PostingContext) -> bool:
    row = ctx.row
    if not row or not c.field(row, "asset"):
        return False
    return _method_of_row(ctx.doc, row) == ONCE_100


@rule("ПОМ-4", ACQUISITION, source="table:assets", when=_once_100)
def rule_pom_4(ctx: PostingContext) -> list[dict]:
    """Як 1С (T-2722): «100 % при введенні» — знос нараховується документом введення: Дт витрат Кт зносу, позабалансовий
    Дт 09; документ «Нарахування амортизації» таких активів у бухобліку вже не проводить (НА-1)."""
    doc, row = ctx.doc, ctx.row
    asset = c.field(row, "asset")
    # the register leaves the liquidation value out of the depreciation (calculate_amount: R − L; НП(С)БО 7 п. 19, 22)
    liquidation = c.d(c.field(row, "liquidation_value")) or c.d(frappe.db.get_value("Fixed Asset", asset, "liquidation_value"))
    amount = c.d(c.field(row, "cost")) - c.d(c.field(row, "opening_depreciation")) - liquidation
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


def _modernization_once_100(ctx: PostingContext) -> bool:
    from beeone_app.assets.doctype.depreciation.depreciation import is_once_100

    doc = ctx.doc
    return bool(doc.get("asset")) and c.base(doc, c.d(doc.get("amount"))) > 0 and is_once_100(doc.organization, doc.asset, doc.posting_date)


@rule("МД-2", "Asset Modernization", when=_modernization_once_100)
def rule_md_2(ctx: PostingContext) -> list[dict]:
    """T-3043: модернізація активу з методом «100 % при введенні» — додана вартість списується на витрати в місяці
    введення модернізації (Дт 23 / 91 / 92 / 93 Кт 132, позабалансовий Дт 09; НП(С)БО 7 п. 26-27, Інструкція №291), як ПОМ-4.
    НА-1 такий актив не проводить, тож без цього правила знос регістру (вартість − ліквідаційна) перевищив би кредит 132."""
    from beeone_app.assets.asset_movements import _depreciation_item

    doc, asset = ctx.doc, ctx.doc.asset
    amount = c.base(doc, c.d(doc.get("amount")))
    wear = asset_accounts(asset)[1]
    if not wear:
        return []
    item = _depreciation_item(doc, asset)
    dr = c.expense_account(doc, item)
    entries = [{
        "dr": dr, "dr_subconto": c.lenient(dr, income_expense_item=item),
        "cr": wear, "cr_subconto": build(wear, fixed_asset=asset),
        "amount": amount, "content": "Знос 100 % при введенні модернізації",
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


def _asset_of_row(ctx: PostingContext) -> bool:
    return bool(ctx.row) and bool(c.field(ctx.row, "asset"))


def _disposal_once_100(ctx: PostingContext) -> bool:
    from beeone_app.assets.doctype.depreciation.depreciation import is_once_100

    return is_once_100(ctx.doc.organization, c.field(ctx.row, "asset"), ctx.doc.posting_date)


def _when_sm_6(ctx: PostingContext) -> bool:
    # «100 % при введенні»: the wear is written by the acceptance (ПОМ-4), as НА-1 skips it
    return (_asset_of_row(ctx) and c.d(c.field(ctx.row, "final_depreciation")) > 0
        and not _disposal_once_100(ctx))


@rule("СМ-6", DISPOSAL, source="table:assets", when=_when_sm_6)
def rule_sm_6(ctx: PostingContext) -> list[dict]:
    """Дт рахунок витрат статті параметрів амортизації (СДВ, П) Кт 131 / 132 / 133 (НА): «Дознос при вибутті»."""
    from beeone_app.assets.asset_movements import _depreciation_item

    doc, row = ctx.doc, ctx.row
    asset, amount = c.field(row, "asset"), c.d(c.field(row, "final_depreciation"))
    wear = asset_accounts(asset)[1]
    if not wear:
        return []
    item = _depreciation_item(doc, asset)
    dr = c.expense_account(doc, item)
    entries = [{
        "dr": dr, "dr_subconto": c.lenient(dr, income_expense_item=item, department=c.field(row, "department")),
        "cr": wear, "cr_subconto": build(wear, fixed_asset=asset),
        "amount": amount, "content": "Дознос при вибутті",
    }]
    if frappe.db.exists("Ledger Account", OFF_BALANCE_DEPRECIATION):
        entries.append({"dr": OFF_BALANCE_DEPRECIATION, "dr_subconto": c.lenient(OFF_BALANCE_DEPRECIATION, fixed_asset=asset),
            "amount": amount, "content": "Амортизаційні відрахування"})
    return entries


@rule("СМ-1", DISPOSAL, source="table:assets", when=_asset_of_row)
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


WRITE_OFF_ACCOUNT = "976"
SHORTAGE_ACCOUNT = "947"
HELD_FOR_SALE_ACCOUNT = "286"
COST_OF_SALE_ACCOUNT = "943"


def _residual_entry(ctx: PostingContext, dr: str, dr_subconto: dict, content: str) -> list[dict]:
    row = ctx.row
    asset, residual = c.field(row, "asset"), _residual(row)
    if residual <= 0:
        return []
    cost_account = asset_accounts(asset)[0]
    return [
        {
            "dr": dr,
            "dr_subconto": dr_subconto,
            "cr": cost_account,
            "cr_subconto": build(cost_account, fixed_asset=asset),
            "amount": residual,
            "content": content,
        }
    ]


@rule("СМ-2", DISPOSAL, source="table:assets", when=lambda ctx: c.kind(ctx.doc) != "sale" and _asset_of_row(ctx))
def rule_sm_2(ctx: PostingContext) -> list[dict]:
    """Ліквідація, безоплатна передача — Дт 976 (НА); нестача — Дт 947 (СДВ = стаття документа), T-2816."""
    doc, asset = ctx.doc, c.field(ctx.row, "asset")
    if c.kind(doc) == "shortage":
        item = doc.get("income_expense_item") or c.predefined_item("shortage")
        return _residual_entry(ctx, SHORTAGE_ACCOUNT, c.lenient(SHORTAGE_ACCOUNT, income_expense_item=item), "Нестача необоротних активів")
    return _residual_entry(ctx, WRITE_OFF_ACCOUNT, c.lenient(WRITE_OFF_ACCOUNT, fixed_asset=asset), "Списання залишкової вартості")


@rule("СМ-3", DISPOSAL, source="table:assets", when=lambda ctx: c.kind(ctx.doc) == "sale" and _asset_of_row(ctx))
def rule_sm_3(ctx: PostingContext) -> list[dict]:
    """Продаж (П(С)БО 27, T-2816): Дт 286 Кт рахунок НА — залишкова вартість; Дт 943 Кт 286 — собівартість реалізації.
    Дохід Дт 36 Кт 712 і ПДВ пише видаткова накладна (ВН-7, ВН-8)."""
    doc, row = ctx.doc, ctx.row
    asset = c.field(row, "asset")
    transfer = _residual_entry(ctx, HELD_FOR_SALE_ACCOUNT, c.lenient(HELD_FOR_SALE_ACCOUNT, fixed_asset=asset),
        "Переведення до необоротних активів, утримуваних для продажу")
    if not transfer:
        return []
    item = doc.get("income_expense_item") or c.predefined_item("cost_of_assets_sold")
    return transfer + [{
        "dr": COST_OF_SALE_ACCOUNT,
        "dr_subconto": c.lenient(COST_OF_SALE_ACCOUNT, income_expense_item=item),
        "cr": HELD_FOR_SALE_ACCOUNT,
        "cr_subconto": c.lenient(HELD_FOR_SALE_ACCOUNT, fixed_asset=asset),
        "amount": transfer[0]["amount"],
        "content": "Собівартість реалізованих необоротних активів",
    }]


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


def _when_sm_7(ctx: PostingContext) -> bool:
    doc = ctx.doc
    return c.kind(doc) == "shortage" and bool(doc.get("culprit")) and c.d(doc.get("compensation_amount")) > 0


@rule("СМ-7", DISPOSAL, when=_when_sm_7)
def rule_sm_7(ctx: PostingContext) -> list[dict]:
    """Нестача з винною особою: Дт 375 Кт 716 (К = контрагент фізичної особи) на суму відшкодування (як СЗ-3)."""
    doc = ctx.doc
    counterparty = frappe.db.get_value("Individual", doc.culprit, "counterparty")
    return [
        {
            "dr": "375",
            "dr_subconto": build("375", counterparty=counterparty),
            "cr": "716",
            "cr_subconto": build("716", counterparty=counterparty),
            "amount": c.d(doc.compensation_amount),
            "content": "Відшкодування нестачі необоротних активів винною особою",
        }
    ]
