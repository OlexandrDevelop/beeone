# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Opening Balance Entry: movements of the kind «Майно» (KOM-212).

Source of truth: docs/компанія/введення-початкових-залишків.md (Рухи по регістрах › Майно, Параметри амортизації).
Rows of the table «Майно» are written to the accumulation register «Asset Balance» (receipt) and, as depreciation
parameters, to the periodic information register «Asset Depreciation Params». The second register has no recorder,
so it is written and removed by the movement extender `extend_movements` (MOVEMENT_EXTENDERS of company/platform.py).
Other kinds do not write these registers.
"""

import frappe
from frappe.utils import getdate

DOCTYPE = "Opening Balance Entry"
KIND = "fixed_assets"
TABLE = "fixed_assets"
ASSET_BALANCE = "Asset Balance"
DEPRECIATION_PARAMS = "Asset Depreciation Params"
PARAMS_COMMENT = "Введення початкових залишків"

ASSET_MOVEMENT_REGISTERS = [ASSET_BALANCE]

CASH_KIND = "cash"
ADVANCE_KIND = "advance_holders"
PAYROLL_KIND = "payroll_settlements"
CASH_BALANCE = "Cash Balance"
ADVANCE_SETTLEMENTS = "Advance Holder Settlements"
PAYROLL_SETTLEMENTS = "Payroll Settlements"
CASH_MOVEMENT_REGISTERS = [CASH_BALANCE, ADVANCE_SETTLEMENTS, PAYROLL_SETTLEMENTS]


def _is_assets(doc) -> bool:
    return doc.get("operation_kind") == KIND


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; keeps registers declared by other parts)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = list(current)
    # each group is declared only when all its registers exist (the subsystem may be absent)
    for group in (ASSET_MOVEMENT_REGISTERS, CASH_MOVEMENT_REGISTERS):
        if all(frappe.db.exists("Register", name) for name in group):
            wanted += [name for name in group if name not in wanted]
    if current == wanted:
        return
    from hivefirm.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def asset_balance_rows(doc) -> list[dict]:
    """Receipt to «Asset Balance» per row: cost and depreciation, qty 1, the accountable person is empty."""
    return [
        {
            "organization": doc.organization,
            "asset": row.asset,
            "department": row.get("department"),
            "responsible": None,
            "cost": round(float(row.get("initial_cost") or 0), 2),
            "depreciation": round(float(row.get("accumulated_depreciation") or 0), 2),
            "qty": 1,
            "direction": "receipt",
        }
        for row in doc.get(TABLE) or []
    ]


def valid_from(doc):
    """The register keeps parameters from the first day of the month of the document date."""
    return getdate(doc.posting_date).replace(day=1)


def depreciation_params_rows(doc) -> list[dict]:
    """One record per row: method, the remaining life (not the full one), department; other resources stay empty."""
    start = valid_from(doc)
    return [
        {
            "valid_from": start,
            "organization": doc.organization,
            "asset": row.asset,
            "depreciation_method": row.get("depreciation_method"),
            "useful_life_months": int(row.get("remaining_life_months") or 0),
            "department": row.get("department"),
            "comment": PARAMS_COMMENT,
        }
        for row in doc.get(TABLE) or []
    ]


def _money(value) -> float:
    return round(float(value or 0), 2)


def opening_cash_flow_item() -> str:
    """The predefined item «Початковий залишок»; the posting stops when it is missing."""
    from hivefirm.money.data.cash_flow_items import get_predefined

    try:
        return get_predefined("opening_balance")
    except KeyError:
        frappe.throw("Не знайдено статтю руху грошових коштів «Початковий залишок»")


def cash_balance_rows(doc) -> list[dict]:
    """Receipt to «Cash Balance» per row of «Гроші»: the cash box or the bank account by the type, no counterparty."""
    item = opening_cash_flow_item() if doc.get("cash") else None
    rows = []
    for row in doc.get("cash") or []:
        amount_currency, amount = _money(row.get("amount")), _money(row.get("amount_accounting"))
        if not amount_currency and not amount:
            continue
        bank = row.get("cash_type") == "bank"
        rows.append(
            {
                "organization": doc.organization,
                "cash_kind": "bank" if bank else "cash",
                "cash_account_type": "Bank Account" if bank else "Cash Box",
                "cash_account": row.get("bank_account") if bank else row.get("cash_box"),
                "currency": row.get("currency"),
                "amount_currency": amount_currency,
                "amount": amount,
                "cash_flow_item": item,
                "counterparty": None,
                "direction": "receipt",
            }
        )
    return rows


def advance_holder_rows(doc) -> list[dict]:
    """Receipt to «Advance Holder Settlements» per row; the sign is kept, the settlement document is the entry itself."""
    rows = []
    for row in doc.get("advance_holders") or []:
        amount_currency, amount = _money(row.get("amount_currency")), _money(row.get("amount"))
        if not amount_currency and not amount:
            continue
        rows.append(
            {
                "organization": doc.organization,
                "employee": row.get("employee"),
                "currency": row.get("currency"),
                "settlement_document_type": DOCTYPE,
                "settlement_document": doc.name,
                "amount_currency": amount_currency,
                "amount": amount,
                "direction": "receipt",
            }
        )
    return rows


def payroll_rows(doc) -> list[dict]:
    """Receipt to «Payroll Settlements» per row; the sign is kept, the pay period is the column of the row."""
    return [
        {
            "organization": doc.organization,
            "employee": row.get("employee"),
            "pay_period": row.get("pay_period"),
            "amount": _money(row.get("amount")),
            "direction": "receipt",
        }
        for row in doc.get("payroll_settlements") or []
        if _money(row.get("amount"))
    ]


def make_movements(doc) -> dict[str, list[dict]]:
    """Rows of the registers with a recorder, by register name."""
    movements = {}
    kind = doc.get("operation_kind")
    if kind == CASH_KIND:
        movements[CASH_BALANCE] = cash_balance_rows(doc)
    elif kind == ADVANCE_KIND:
        movements[ADVANCE_SETTLEMENTS] = advance_holder_rows(doc)
    elif kind == PAYROLL_KIND:
        movements[PAYROLL_SETTLEMENTS] = payroll_rows(doc)
    if _is_assets(doc):
        movements[ASSET_BALANCE] = asset_balance_rows(doc)
    return movements


def _params_filters(doc, assets) -> dict:
    return {
        "organization": doc.organization,
        "asset": ["in", list(assets)],
        "valid_from": valid_from(doc),
        "comment": PARAMS_COMMENT,
    }


def delete_depreciation_params(doc) -> None:
    """Remove the parameter records written by the document (unposting)."""
    assets = [row.asset for row in doc.get(TABLE) or [] if row.get("asset")]
    if not assets:
        return
    from frappe.beeone.registers.record_set import register_write

    with register_write():
        frappe.db.delete(DEPRECIATION_PARAMS, _params_filters(doc, assets))


def write_depreciation_params(doc) -> None:
    """Write the parameter records; a record of the same month made by other means is not overwritten."""
    rows = depreciation_params_rows(doc)
    if not rows:
        return
    delete_depreciation_params(doc)
    from frappe.beeone.registers.record_set import register_write

    for row in rows:
        if frappe.db.exists(
            DEPRECIATION_PARAMS,
            {"organization": row["organization"], "asset": row["asset"], "valid_from": row["valid_from"]},
        ):
            frappe.throw(f"Для майна «{row['asset']}» параметри амортизації на цей місяць вже задано")
    with register_write():
        for row in rows:
            record = frappe.get_doc({"doctype": DEPRECIATION_PARAMS, **row})
            record.set_new_name()
            record.set_user_and_timestamp()
            record.db_insert()  # the register is not validated: the expense item and the business line are not set


def extend_movements(doc, unpost=False) -> None:
    """Movement extender: the depreciation parameters follow posting and unposting of the document."""
    if doc.doctype != DOCTYPE or not _is_assets(doc):
        return
    if unpost:
        delete_depreciation_params(doc)
    else:
        write_depreciation_params(doc)
