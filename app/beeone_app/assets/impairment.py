# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Asset Impairment calculation (T-2869): the carrying amount, the loss or the reversal and the split of it.

Source of truth: docs/майно/зменшення-корисності.md (алгоритми А1, А2), П(С)БО 28 п. 4, 15, 18. The loss goes to 972
(other expenses, п. 15); for a revalued asset it first reduces the surplus 411 / 412 of the asset. The reversal is
limited by the loss recognised earlier (п. 18): first the part charged to expenses goes to 742, the rest restores the surplus.
"""

from decimal import Decimal

import frappe
from frappe.utils import getdate

from beeone_app.assets import revaluation

DOCTYPE = "Asset Impairment"
ZERO = Decimal("0")
EXPENSE_ACCOUNT = "972"
INCOME_ACCOUNT = "742"
WEAR_PREFIX = "13"
money = revaluation.money


def _sum(doc, asset, side, account, other_like) -> Decimal:
    """Σ amounts of the entries of THIS kind of document (Asset Impairment) on the `side` of the account with the asset in the
    first subconto of that side, up to the end of the document day, without the entries of this document.
    `other_like` is the prefix of the account of the opposite side."""
    opposite = "cr" if side == "dr" else "dr"
    row = frappe.db.sql(
        f"""select coalesce(sum(amount), 0) from "tabLedger Entry"
        where organization = %s and registrar_type = %s and not (registrar = %s) and account_{side} = %s
            and subconto_{side}_1 = %s and account_{opposite} like %s and posting_date <= %s""",
        (doc.organization, DOCTYPE, doc.name or "", account, asset, f"{other_like}%", getdate(doc.posting_date)),
    )
    return money(row[0][0])


def unrecovered(doc, asset, group) -> tuple[Decimal, Decimal]:
    """(loss charged to expenses 972 not yet reversed, loss charged to the surplus 411 / 412 not yet reversed)."""
    surplus = revaluation.surplus_account(group)
    expense = _sum(doc, asset, "dr", EXPENSE_ACCOUNT, WEAR_PREFIX) - _sum(doc, asset, "cr", INCOME_ACCOUNT, WEAR_PREFIX)
    capital = _sum(doc, asset, "dr", surplus, WEAR_PREFIX) - _sum(doc, asset, "cr", surplus, WEAR_PREFIX)
    return max(expense, ZERO), max(capital, ZERO)


def balances(doc, asset) -> tuple[Decimal, Decimal]:
    """(cost, accumulated depreciation) of the register «Майно» at the end of the document day, without this document."""
    row = frappe.db.sql(
        """select coalesce(sum(cost), 0), coalesce(sum(depreciation), 0) from "tabAsset Balance"
        where organization = %s and asset = %s and posting_date <= %s
            and not (registrar_type = %s and registrar = %s)""",
        (doc.organization, asset, getdate(doc.posting_date), DOCTYPE, doc.name or ""),
    )[0]
    return money(row[0]), money(row[1])


def split(doc, asset, carrying, recoverable) -> dict:
    """A1 + A2 for one asset: the loss (carrying > recoverable) with its split into the surplus and expenses 972, or the
    reversal (carrying < recoverable, at most the unreversed loss) with its split into 742 and the surplus."""
    group = frappe.db.get_value("Fixed Asset", asset, "asset_group")
    carrying, recoverable = money(carrying), max(money(recoverable), ZERO)
    result = {"loss": ZERO, "loss_surplus": ZERO, "loss_expense": ZERO,
              "recovery": ZERO, "recovery_income": ZERO, "recovery_surplus": ZERO,
              "account": revaluation.surplus_account(group)}
    if recoverable < carrying:
        loss = carrying - recoverable
        surplus_balance = revaluation.surplus_balance(frappe._dict(
            organization=doc.organization, asset=asset, posting_date=doc.posting_date, doctype=doc.doctype, name=doc.name), group)
        capital = min(loss, surplus_balance)
        result.update(loss=loss, loss_surplus=capital, loss_expense=loss - capital)
    elif recoverable > carrying:
        expense, capital = unrecovered(doc, asset, group)
        amount = min(recoverable - carrying, expense + capital)
        income = min(amount, expense)
        result.update(recovery=amount, recovery_income=income, recovery_surplus=amount - income)
    return result
