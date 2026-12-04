# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Opening Balance Entry: movements of the kinds «Запаси» (KOM-208), «Майно» (KOM-212), «Гроші» etc. (KOM-210),
settlements with customers and suppliers (KOM-211: debt plus, advance minus, one record per row).

Kind «Запаси»: receipt to «Stock» (rows collapsed by the dimensions), «Stock In Warehouses» (by the bin) and, under the
FIFO policy of the organization, the initial layers of «Stock Cost Layer» (one per row). The quantity is in base units
(`qty × conversion_factor`); rows with zero resources are not written; there is no balance control.
Source of truth: docs/компанія/введення-початкових-залишків.md (Рухи по регістрах › Запаси; Запаси на складах;
Шари собівартості FIFO).

Kind «Майно» (KOM-212).

Source of truth: docs/компанія/введення-початкових-залишків.md (Рухи по регістрах › Майно, Параметри амортизації).
Rows of the table «Майно» are written to the accumulation register «Asset Balance» (receipt) and, as depreciation
parameters, to the periodic information register «Asset Depreciation Params». The second register has no recorder,
so it is written and removed by the movement extender `extend_movements` (MOVEMENT_EXTENDERS of company/platform.py).
Other kinds do not write these registers.
"""

import frappe
from frappe.utils import get_datetime, getdate

DOCTYPE = "Opening Balance Entry"
KIND = "fixed_assets"
TABLE = "fixed_assets"
ASSET_BALANCE = "Asset Balance"
DEPRECIATION_PARAMS = "Asset Depreciation Params"
PARAMS_COMMENT = "Введення початкових залишків"

ASSET_MOVEMENT_REGISTERS = [ASSET_BALANCE]

INVENTORY_KIND = "inventory"
INVENTORY_TABLE = "inventory"
STOCK = "Stock"
STOCK_IN_WAREHOUSES = "Stock In Warehouses"
STOCK_COST_LAYER = "Stock Cost Layer"
INVENTORY_MOVEMENT_REGISTERS = [STOCK, STOCK_IN_WAREHOUSES, STOCK_COST_LAYER]
FIFO = "fifo"

SERIAL_STOCK = "Serial Numbers Stock"
SERIAL_TABLE = "inventory_serials"
SERIAL_STATE_IN_STOCK = "in_stock"
CONSIGNMENT_STOCK = "Consignment Stock"
COMMISSION_TABLE = "commission_stock"
COMMISSION_KINDS = {"commission_out": "transferred", "commission_in": "accepted"}
CONSIGNMENT_STATE_ON_HAND = "on_hand"
SERIAL_MOVEMENT_REGISTERS = [SERIAL_STOCK]
COMMISSION_MOVEMENT_REGISTERS = [CONSIGNMENT_STOCK]

CASH_KIND = "cash"
ADVANCE_KIND = "advance_holders"
PAYROLL_KIND = "payroll_settlements"
CASH_BALANCE = "Cash Balance"
ADVANCE_SETTLEMENTS = "Advance Holder Settlements"
PAYROLL_SETTLEMENTS = "Payroll Settlements"
CASH_MOVEMENT_REGISTERS = [CASH_BALANCE, ADVANCE_SETTLEMENTS, PAYROLL_SETTLEMENTS]

CUSTOMER_KIND = "customer_settlements"
SUPPLIER_KIND = "supplier_settlements"
CUSTOMER_SETTLEMENTS = "Customer Settlements"
SUPPLIER_SETTLEMENTS = "Supplier Settlements"
SETTLEMENT_MOVEMENT_REGISTERS = [CUSTOMER_SETTLEMENTS, SUPPLIER_SETTLEMENTS]
# kind -> (register, order dimension of the register)
SETTLEMENT_KINDS = {
    CUSTOMER_KIND: (CUSTOMER_SETTLEMENTS, "customer_order"),
    SUPPLIER_KIND: (SUPPLIER_SETTLEMENTS, "supplier_order"),
}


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
    for group in (
        INVENTORY_MOVEMENT_REGISTERS,
        SERIAL_MOVEMENT_REGISTERS,
        COMMISSION_MOVEMENT_REGISTERS,
        ASSET_MOVEMENT_REGISTERS,
        CASH_MOVEMENT_REGISTERS,
        SETTLEMENT_MOVEMENT_REGISTERS,
    ):
        if all(frappe.db.exists("Register", name) for name in group):
            wanted += [name for name in group if name not in wanted]
    if current == wanted:
        return
    from beeone_app.hooks import ensure_document_movements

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
    from beeone_app.money.data.cash_flow_items import get_predefined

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


def settlement_rows(doc) -> list[dict]:
    """Receipt to the settlements register of the kind, one record per row (no collapse).

    A debt is written with a plus, an advance with a minus (both resources). The settlement document is the one of
    the row; when the row is marked «self», has no document or is an advance, it is this entry. The payment due date
    and the overdue flag stay in the row of the posted document, not in the register.
    """
    table = doc.get("operation_kind")
    order_field = SETTLEMENT_KINDS[table][1]
    rows = []
    for row in doc.get(table) or []:
        amount_currency, amount = _money(row.get("amount_currency")), _money(row.get("amount"))
        if not amount_currency and not amount:
            continue
        advance = row.get("settlement_type") == "advance"
        has_document = row.get("settlement_document_type") and row.get("settlement_document")
        own = advance or row.get("settlement_self") or not has_document
        sign = -1 if advance else 1
        rows.append(
            {
                "organization": doc.organization,
                "counterparty": row.get("counterparty"),
                "contract": row.get("contract") or None,
                "settlement_document_type": DOCTYPE if own else row.settlement_document_type,
                "settlement_document": doc.name if own else row.settlement_document,
                order_field: row.get("order") or None,
                "settlement_type": row.get("settlement_type") or "debt",
                "amount_currency": sign * amount_currency or 0,
                "amount": sign * amount or 0,
                "direction": "receipt",
            }
        )
    return rows


def _base_qty(row) -> float:
    return float(row.get("qty") or 0) * float(row.get("conversion_factor") or 1)


def _inventory_rows(doc) -> list:
    """Rows of «Запаси» with a non-zero quantity or amount (a zero-price row with a quantity is written)."""
    return [
        row
        for row in doc.get(INVENTORY_TABLE) or []
        if row.get("item") and (_base_qty(row) or _money(row.get("amount")))
    ]


def _inventory_dimensions(doc, row) -> dict:
    return {
        "organization": doc.organization,
        "warehouse": doc.get("business_unit"),
        "item": row.item,
        "item_variant": row.get("item_variant") or None,
        "batch": row.get("batch") or None,
    }


def _collapse(rows: list[dict], resources: tuple) -> list[dict]:
    """Rows with the same dimensions are summed (order of the first occurrence is kept)."""
    collapsed = {}
    for row in rows:
        key = tuple(value for name, value in row.items() if name not in resources)
        if key in collapsed:
            for name in resources:
                collapsed[key][name] += row[name]
        else:
            collapsed[key] = dict(row)
    result = list(collapsed.values())
    for row in result:
        for name in resources:
            row[name] = round(row[name], 3 if name == "qty" else 2)
    return result


def stock_rows(doc) -> list[dict]:
    """Receipt to «Stock»: free balance (no customer or production order), collapsed by the dimensions."""
    rows = [
        {
            **_inventory_dimensions(doc, row),
            "customer_order": None,
            "production_order": None,
            "qty": _base_qty(row),
            "amount": _money(row.get("amount")),
            "direction": "receipt",
        }
        for row in _inventory_rows(doc)
    ]
    return _collapse(rows, ("qty", "amount"))


def stock_in_warehouses_rows(doc) -> list[dict]:
    """Receipt to «Stock In Warehouses» by the bin (empty for a warehouse without addressed storage)."""
    rows = [
        {
            **_inventory_dimensions(doc, row),
            "bin": row.get("bin") or None,
            "qty": _base_qty(row),
            "direction": "receipt",
        }
        for row in _inventory_rows(doc)
    ]
    return _collapse(rows, ("qty",))


def serial_rows(doc) -> list[dict]:
    """Receipt to «Serial Numbers Stock» per row of «Серійні номери запасів»: the number is in stock, qty 1.

    The warehouse is the one of the header; the register has no item (it follows from the serial number).
    """
    return [
        {
            "organization": doc.organization,
            "serial_number": row.serial_number,
            "warehouse": doc.get("business_unit"),
            "bin": row.get("bin") or None,
            "state": SERIAL_STATE_IN_STOCK,
            "qty": 1,
            "direction": "receipt",
        }
        for row in doc.get(SERIAL_TABLE) or []
        if row.get("serial_number")
    ]


def consignment_rows(doc) -> list[dict]:
    """Receipt to «Consignment Stock»: the kind by the operation kind, state «on hand», rows collapsed.

    The register has no warehouse: the warehouse of the header stays only in the document.
    """
    kind = COMMISSION_KINDS[doc.get("operation_kind")]
    rows = [
        {
            "organization": doc.organization,
            "kind": kind,
            "state": CONSIGNMENT_STATE_ON_HAND,
            "counterparty": row.get("counterparty"),
            "contract": row.get("contract") or None,
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None,
            "qty": _base_qty(row),
            "amount": _money(row.get("amount")),
            "direction": "receipt",
        }
        for row in doc.get(COMMISSION_TABLE) or []
        if row.get("item") and (_base_qty(row) or _money(row.get("amount")))
    ]
    return _collapse(rows, ("qty", "amount"))


def cost_method(doc) -> str | None:
    """Cost method of the accounting policy of the organization on the document date.

    A document dated before the first policy record (the opening precedes the accounting start) takes the first record.
    """
    from beeone_app.company.policy import last_values

    values = last_values(doc.organization, doc.posting_date)
    if values is None:
        first = frappe.get_all(
            "Accounting Policy",
            filters={"organization": doc.organization},
            fields=["cost_method"],
            order_by="valid_from asc",
            limit=1,
        )
        values = first[0] if first else None
    return values.get("cost_method") if values else None


def cost_layer_rows(doc) -> list[dict]:
    """Initial FIFO layer per row (only under the policy `fifo`); the receipt document is the entry itself."""
    if cost_method(doc) != FIFO:
        return []
    moment = get_datetime(f"{getdate(doc.posting_date)} {doc.get('posting_time') or '00:00:00'}")
    return [
        {
            "organization": doc.organization,
            "warehouse": doc.get("business_unit"),
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None,
            "receipt_document_type": DOCTYPE,
            "receipt_document": doc.name,
            "receipt_moment": moment,
            "qty": _base_qty(row),
            "amount": _money(row.get("amount")),
            "direction": "receipt",
            "line_no": row.idx,
        }
        for row in _inventory_rows(doc)
    ]


def make_movements(doc) -> dict[str, list[dict]]:
    """Rows of the registers with a recorder, by register name."""
    movements = {}
    kind = doc.get("operation_kind")
    if kind == INVENTORY_KIND:
        movements[STOCK] = stock_rows(doc)
        movements[STOCK_IN_WAREHOUSES] = stock_in_warehouses_rows(doc)
        movements[STOCK_COST_LAYER] = cost_layer_rows(doc)
        movements[SERIAL_STOCK] = serial_rows(doc)
    elif kind in COMMISSION_KINDS:
        movements[CONSIGNMENT_STOCK] = consignment_rows(doc)
    elif kind == CASH_KIND:
        movements[CASH_BALANCE] = cash_balance_rows(doc)
    elif kind == ADVANCE_KIND:
        movements[ADVANCE_SETTLEMENTS] = advance_holder_rows(doc)
    elif kind == PAYROLL_KIND:
        movements[PAYROLL_SETTLEMENTS] = payroll_rows(doc)
    elif kind in SETTLEMENT_KINDS:
        movements[SETTLEMENT_KINDS[kind][0]] = settlement_rows(doc)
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
    from beeone_app.core.document import reflects_in_management

    if unpost:
        delete_depreciation_params(doc)
    elif reflects_in_management(doc):
        write_depreciation_params(doc)


# ---------------------------------------------------------------- unposting and reposting: later balances (KOM-214)

# register -> (resource, label of the key); inventory and cash are controlled, other kinds are not
FUTURE_CONTROL = {
    STOCK: ("qty", "item"),
    STOCK_IN_WAREHOUSES: ("qty", "item"),
    CASH_BALANCE: ("amount_currency", "cash"),
}


def _item_label(key: dict) -> str:
    item = key.get("item")
    return frappe.db.get_value("Item", item, "item_name") or item


def _cash_label(key: dict) -> str:
    account = key.get("cash_account")
    if key.get("cash_account_type") == "Bank Account":
        return frappe.db.get_value("Bank Account", account, "code") or account
    return frappe.db.get_value("Cash Box", account, "title") or account


LABELS = {"item": _item_label, "cash": _cash_label}


def _moment_of(row, reg) -> tuple:
    time = row.get(reg.time_field) if reg.time_field else None
    return (getdate(row.get(reg.date_field)), time or 0)


def capture_future_keys(doc) -> list[tuple]:
    """Before the movements are removed: (register, [(key, first moment)], resource, label) of the controlled registers.

    The key is the dimensions of a record the document wrote; the moment is the earliest one of its records.
    """
    from frappe.beeone.registers import meta, totals
    from frappe.beeone.registers.record_set import RecordSet

    captured = []
    registered = meta.movement_registers(DOCTYPE)
    for register, (resource, label) in FUTURE_CONTROL.items():
        if register not in registered:
            continue
        reg = meta.get_register(register)
        dimensions = totals.dimensions(reg)
        keys = {}
        for row in RecordSet(register, DOCTYPE, doc.name).read():
            key = tuple((name, row.get(name) or None) for name in dimensions)
            moment = _moment_of(row, reg)
            if key not in keys or moment < keys[key]:
                keys[key] = moment
        if keys:
            captured.append((register, [(dict(key), moment) for key, moment in keys.items()], resource, label))
    return captured


def check_future_negative(register, keys, resource, label) -> None:
    """After the movements are removed (same transaction): no balance of a changed key goes below 0 later.

    `keys` are (dimensions, first moment) of the records the document had; `label` names the key in the message
    (a name of LABELS or a function of the key). The sequence of balances is taken by the moments of the register from
    the moment of the document; the first negative moment is reported and the caller's transaction is rolled back.
    """
    from frappe.beeone.registers import meta

    reg = meta.get_register(register)
    name_of = LABELS[label] if isinstance(label, str) else label
    date_field = f"`{reg.date_field}`"
    # a time column is a TIME type: the empty moment is a midnight (PostgreSQL does not match TIME with a number)
    moment_field = f"coalesce(`{reg.time_field}`, '00:00:00')" if reg.time_field else "0"
    for key, start in keys:
        conditions, values = ["1 = 1"], {}
        for index, (field, value) in enumerate(key.items()):
            if value in (None, ""):
                conditions.append(f"(`{field}` IS NULL OR `{field}` = '')")
            else:
                conditions.append(f"`{field}` = %(v{index})s")
                values[f"v{index}"] = value
        rows = frappe.db.sql(
            f"select {date_field}, {moment_field}, sum(`{resource}`) from `tab{register}` "
            f"where {' and '.join(conditions)} group by {date_field}, {moment_field} "
            f"order by {date_field}, {moment_field}",
            values,
        )
        balance = 0.0
        for date, time, change in rows:
            balance += float(change or 0)
            if (getdate(date), _seconds(time)) >= (start[0], _seconds(start[1])) and round(balance, 6) < 0:
                frappe.throw(
                    f"Скасування проведення неможливе: залишок «{name_of(key)}» стане від'ємним "
                    f"{getdate(date).strftime('%d.%m.%Y')}"
                )


def _seconds(value) -> float:
    if hasattr(value, "total_seconds"):
        return value.total_seconds()
    if hasattr(value, "hour"):
        return value.hour * 3600 + value.minute * 60 + value.second
    return float(value or 0)


def check_captured(captured) -> None:
    for register, keys, resource, label in captured:
        check_future_negative(register, keys, resource, label)
