# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Asset Revaluation calculation (MAI-057): A1 recalculation of the cost and the wear, A2 split of the result.

Source of truth: docs/майно/переоцінка-майна.md («Поведінка полів», «Алгоритми» А1, А2). The accounts of the revaluation
surplus are 411 (fixed assets, low-value) and 412 (intangible); the recovered loss goes to 746, the loss over the surplus
to 975 (НП(С)БО 7 п. 20–21).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import getdate

ZERO = Decimal("0")
CENT = Decimal("0.01")
INDEX_PLACES = Decimal("0.000001")

SURPLUS_ACCOUNT = "411"
SURPLUS_ACCOUNT_INTANGIBLE = "412"
INCOME_ACCOUNT = "746"
EXPENSE_ACCOUNT = "975"
INTANGIBLE_GROUP = "intangible"


def money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def surplus_account(asset_group) -> str:
    """411 for fixed assets and low-value assets, 412 for intangible assets."""
    return SURPLUS_ACCOUNT_INTANGIBLE if asset_group == INTANGIBLE_GROUP else SURPLUS_ACCOUNT


# ---------------------------------------------------------------- A1


def recalculate(old_cost, old_depreciation, fair_value) -> dict:
    """A1: the index, the revalued cost and wear and their differences (Decimal, cents).

    `index = fair_value / (old_cost − old_depreciation)`, `new_cost = round(old_cost × index, 2)`,
    `new_depreciation = new_cost − fair_value`. The residual of zero gives no index (the document is refused).
    """
    old_cost, old_depreciation, fair_value = money(old_cost), money(old_depreciation), money(fair_value)
    residual = old_cost - old_depreciation
    if residual == ZERO:
        return {"index": ZERO, "new_cost": old_cost, "new_depreciation": old_depreciation,
                "delta_cost": ZERO, "delta_depreciation": ZERO, "delta": ZERO}
    index = (fair_value / residual).quantize(INDEX_PLACES, rounding=ROUND_HALF_UP)
    # the cost uses the exact ratio, not the index rounded to 6 places
    new_cost = (old_cost * fair_value / residual).quantize(CENT, rounding=ROUND_HALF_UP)
    new_depreciation = new_cost - fair_value
    delta_cost = new_cost - old_cost
    delta_depreciation = new_depreciation - old_depreciation
    return {
        "index": index,
        "new_cost": new_cost,
        "new_depreciation": new_depreciation,
        "delta_cost": delta_cost,
        "delta_depreciation": delta_depreciation,
        "delta": delta_cost - delta_depreciation,
    }


# ---------------------------------------------------------------- A2


def split_result(delta, prior_loss, surplus_balance) -> dict:
    """A2: where the result of the revaluation goes.

    `delta > 0` (write-up): first the earlier write-down charged to expenses is restored into income 746 (at most
    `prior_loss` = Σ Дт 975 − Σ Кт 746 of such restorations), the rest into 411 / 412.
    `delta < 0` (write-down): first the credit balance of 411 / 412 of the asset (`surplus_balance`) is reduced, the rest
    goes to expenses 975. Returns the amounts as positive numbers: `capital`, `income` (746), `expense` (975).
    """
    delta, prior_loss, surplus_balance = money(delta), max(money(prior_loss), ZERO), max(money(surplus_balance), ZERO)
    if delta > ZERO:
        income = min(delta, prior_loss)
        return {"capital": delta - income, "income": income, "expense": ZERO}
    if delta < ZERO:
        loss = -delta
        capital = min(loss, surplus_balance)
        return {"capital": capital, "income": ZERO, "expense": loss - capital}
    return {"capital": ZERO, "income": ZERO, "expense": ZERO}


def _asset_entries(doc, account, side, other=None):
    """Σ amounts of the ledger entries of the account on the `side` ("dr" / "cr") with the asset as the first subconto,
    up to the end of the document day, without the entries of this document. `other` is the account of the opposite
    side."""
    opposite = "cr" if side == "dr" else "dr"
    sql = f"""select coalesce(sum(amount), 0) from "tabLedger Entry"
        where organization = %s and account_{side} = %s and subconto_{side}_1 = %s and posting_date <= %s
            and not (registrar_type = %s and registrar = %s)"""
    values = [doc.organization, account, doc.asset, getdate(doc.posting_date), doc.doctype, doc.name or ""]
    if other:
        sql += f" and account_{opposite} = %s"
        values.append(other)
    return money(frappe.db.sql(sql, values)[0][0])


def prior_loss(doc, asset_group) -> Decimal:
    """Σ Дт 975 за активом − Σ Кт 746 від відновлень (МП-4: Дт 411 / 412 Кт 746 with the asset in the debit subconto)."""
    written_down = _asset_entries(doc, EXPENSE_ACCOUNT, "dr")
    restored = _asset_entries(doc, surplus_account(asset_group), "dr", other=INCOME_ACCOUNT)
    return max(written_down - restored, ZERO)


def surplus_balance(doc, asset_group) -> Decimal:
    """The credit balance of 411 / 412 by the asset (zero when the balance is debit)."""
    account = surplus_account(asset_group)
    return max(_asset_entries(doc, account, "cr") - _asset_entries(doc, account, "dr"), ZERO)


def distribution(doc) -> dict:
    """A2 for the document: the split of its result by the ledger of the asset."""
    group = frappe.db.get_value("Fixed Asset", doc.asset, "asset_group")
    delta = money(doc.fair_value) - (money(doc.old_cost) - money(doc.old_depreciation))
    if delta > ZERO:
        return split_result(delta, prior_loss(doc, group), ZERO) | {"account": surplus_account(group)}
    return split_result(delta, ZERO, surplus_balance(doc, group)) | {"account": surplus_account(group)}
