# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: balance checks on posting — stock, bins, consignment, order, serial numbers, credit limit (PRD-066).

Source of truth: docs/продажі/видаткова-накладна.md (sections «Перевірки при записі і проведенні»,
«Поведінка полів › Кількість, Приналежність, Комірка, Серійний номер», «Рухи по регістрах › Контроль залишків»).

The movements of the document are written by PRD-067…070, so the demand is computed from the rows of the document
and compared with the balance of every register without the rows that the document itself wrote earlier
(`registrar` = the document). That is the balance «before the document» both at posting and at editing in place
of a posted document. The errors are collected and thrown as one list; the warnings go to `msgprint`.
"""

from decimal import Decimal

import frappe
from frappe.utils import flt

from beeone_app.inventory.balances import _allow_negative, _number
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_shipment import sales_shipment_bundles as bundles
from beeone_app.sales.doctype.sales_shipment.sales_shipment_items_form import CONSIGNED, SALE, TABLE
from beeone_app.sales.doctype.sales_shipment.sales_shipment_serials_form import SERIALS
from beeone_app.sales.platform import CREDIT_LIMIT_OVERRIDE_ROLE

BLOCK_MODE = "Заборона"
ORDER_WAREHOUSE_MESSAGE = "Склад ордерний: накладна оформляє відвантаження, списання зробить видатковий ордер"



def _balance(doc, register, filters):
    """Sum of `qty` of the register by the dimensions, without the rows of this document, with the row lock.

    As 1C: the rows of the current balance of the key are locked (SELECT … FOR UPDATE on the totals of the register,
    in key order) and the balance is read from them, not from all the movements of the key since the start of the
    books. A second posting of the same key waits for the first and then reads what it wrote (READ COMMITTED); the
    callers go through their keys in sorted order, so two documents never lock each other's keys crosswise.
    """
    from frappe.beeone.registers import totals
    from frappe.beeone.registers.meta import get_register

    from beeone_app.core.balances import current_balance

    reg = get_register(register)
    if not (totals.has_current(reg) and set(filters) <= set(totals.dimensions(reg))):
        return _balance_of_movements(doc, register, filters)
    key = {k: ("" if v in (None, "") else v) for k, v in filters.items()}
    total = sum(flt(r.get("qty")) for r in current_balance(register, filters=key, lock=True, resources=["qty"]))
    if doc.get("name"):
        # a posted document edited in place: the balance «before the document» is without its own rows
        conditions, values = _conditions(filters)
        values.update(own=doc.name, own_type=doc.doctype)
        own = frappe.db.sql(
            f"select coalesce(sum(`qty`), 0) from `tab{register}` where {' and '.join(conditions)} "
            "and `registrar` = %(own)s and `registrar_type` = %(own_type)s",
            values,
        )
        total -= flt(own[0][0]) if own else 0.0
    return total


def _conditions(filters):
    conditions, values = ["1 = 1"], {}
    for key, value in filters.items():
        if value in (None, ""):
            conditions.append(f"(`{key}` IS NULL OR `{key}` = '')")
        else:
            conditions.append(f"`{key}` = %({key})s")
            values[key] = value
    return conditions, values


def _balance_of_movements(doc, register, filters):
    """The sum of the movements under a row lock: a register without current totals or a filter beyond its dimensions."""
    conditions, values = _conditions(filters)
    if doc.get("name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=doc.name, own_type=doc.doctype)
    rows = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0) from (select `qty` from `tab{register}` "
        f"where {' and '.join(conditions)} for update) as locked",
        values,
    )
    return flt(rows[0][0]) if rows else 0.0


def _key_order(entry):
    """Sort key of a (key, value) pair of the needs: the keys are locked in this order by every document."""
    return tuple("" if part is None else str(part) for part in entry[0])


def _title(doctype, name, field="title"):
    return (frappe.db.get_value(doctype, name, field) if name else None) or name or ""


def _base_qty(row):
    return flt(row.get("qty")) * (flt(row.get("conversion_factor")) or 1.0)


def _stock_rows(doc):
    """(row number, row, item) of the rows with a stock item."""
    result = []
    for no, row in enumerate(doc.get(TABLE) or [], start=1):
        if not row.get("item"):
            continue
        for part in bundles.components(row):  # a set is checked by its components (NOM-06)
            item = frappe.db.get_value(
                "Item", part.item, ["item_name", "item_type", "use_serial_numbers"], as_dict=True
            )
            if item and item.item_type == "stock":
                result.append((no, part, item))
    return result


def _is_own(row):
    return row.get("stock_owner") != CONSIGNED


def _check_stock(doc, rows, errors):
    """Register «Запаси» (А7): a row takes the reserve under its `row_order` first, the rest — the free balance."""
    if _allow_negative():
        return
    needs = {}
    for _no, row, item in rows:
        if not _is_own(row):
            continue
        # an empty batch is picked by layers at posting (PRD-067): all batches of the item are counted
        key = (row.item, row.get("item_variant") or None, row.get("batch") or None)
        parts = needs.setdefault(key, {"name": item.item_name, "orders": {}})["orders"]
        order = row.get("row_order") or None
        parts[order] = parts.get(order, 0.0) + _base_qty(row)
    for (item, variant, batch), found in sorted(needs.items(), key=_key_order):
        base = {
            "organization": doc.get("organization"),
            "warehouse": doc.get("warehouse"),
            "item": item,
            "item_variant": variant,
        }
        if batch:
            base["batch"] = batch
        need = sum(found["orders"].values())
        from_reserve = 0.0
        for order, qty in sorted(found["orders"].items(), key=lambda e: str(e[0] or "")):
            if order:
                reserve = max(_balance(doc, "Stock", {**base, "customer_order": order}), 0.0)
                from_reserve += min(qty, reserve)
        free = _balance(doc, "Stock", {**base, "customer_order": None})
        if free - (need - from_reserve) < 0:
            errors.append(
                f"Недостатньо залишку „{found['name']}“ на складі „{_title('Business Unit', doc.get('warehouse'))}“: "
                f"потрібно {_number(need)}, є {_number(free + from_reserve)}"
            )


def _check_bins(doc, rows, errors):
    """Register «Запаси на складах», not for an order warehouse: the balance of a bin is not below 0."""
    if _allow_negative():
        return
    needs = {}
    for _no, row, item in rows:
        if not _is_own(row):
            continue
        key = (row.item, row.get("item_variant") or None, row.get("batch") or None, row.get("bin") or None)
        need, _name = needs.get(key, (0.0, item.item_name))
        needs[key] = (need + _base_qty(row), item.item_name)
    for (item, variant, batch, bin_), (need, name) in sorted(needs.items(), key=_key_order):
        filters = {"warehouse": doc.get("warehouse"), "bin": bin_, "item": item, "item_variant": variant}
        if batch:
            filters["batch"] = batch
        have = _balance(doc, "Stock In Warehouses", filters)
        if have - need < 0:
            errors.append(
                f"Недостатньо залишку „{name}“ у комірці „{_title('Storage Bin', bin_, 'title') if bin_ else 'без комірки'}“ "
                f"складу „{_title('Business Unit', doc.get('warehouse'))}“: потрібно {_number(need)}, є {_number(have)}"
            )


def _check_consigned(doc, rows, errors):
    """Rows «Прийняті на комісію»: the balance «accepted, on hand» of the register of consigned stock."""
    needs = {}
    for _no, row, item in rows:
        if _is_own(row):
            continue
        key = (row.item, row.get("item_variant") or None, row.get("batch") or None, row.get("consignor_contract") or None)
        need, _name = needs.get(key, (0.0, item.item_name))
        needs[key] = (need + _base_qty(row), item.item_name)
    for (item, variant, batch, contract), (need, name) in sorted(needs.items(), key=_key_order):
        filters = {
            "organization": doc.get("organization"),
            "kind": "accepted",
            "state": "on_hand",
            "item": item,
            "item_variant": variant,
        }
        if batch:
            filters["batch"] = batch
        if contract:
            filters["contract"] = contract
        if _balance(doc, "Consignment Stock", filters) < need:
            errors.append(f"Недостатньо запасів, прийнятих на комісію, „{name}“")


def _check_order_remainder(doc):
    """The balance of the order is a warning: the document may ship more than the order says."""
    demand = {}
    for no, row in enumerate(doc.get(TABLE) or [], start=1):
        order = row.get("row_order") or doc.get("customer_order")
        if not order or not row.get("item"):
            continue
        key = (order, row.item, row.get("item_variant") or None)
        demand.setdefault(key, []).append((no, _base_qty(row)))
    for (order, item, variant), parts in demand.items():
        remainder = _balance(
            doc,
            "Customer Orders Register",
            {"organization": doc.get("organization"), "customer_order": order, "item": item, "item_variant": variant},
        )
        used = 0.0
        for no, qty in parts:
            used += qty
            if used > remainder:
                frappe.msgprint(
                    f"Кількість у рядку {no} перевищує залишок за замовленням ({_number(remainder)})",
                    indicator="orange",
                )


def _check_serials(doc, rows, errors):
    """Serial numbers: the count equals the quantity in base units; the balance of a number is 1; unique."""
    numbers = {}
    for serial in doc.get(SERIALS) or []:
        if serial.get("serial_number"):
            numbers.setdefault(serial.get("inventory_row"), []).append(serial.serial_number)
    for no, row, item in _stock_rows_all(doc):
        if not item.use_serial_numbers:
            continue
        need = _base_qty(row)
        chosen = len(numbers.get(no, []))
        if abs(chosen - need) > 1e-9:
            errors.append(
                f"Для „{item.item_name}“ (рядок {no}) вибрано {chosen} серійних номерів із {_number(need)}"
            )
    seen = set()
    for serial in doc.get(SERIALS) or []:
        number = serial.get("serial_number")
        if not number:
            continue
        code = frappe.db.get_value("Serial Number", number, "serial_number") or number
        if number in seen:
            errors.append(f"Серійний номер „{code}“ повторюється в документі")
            continue
        seen.add(number)
        balance = _balance(
            doc,
            "Serial Numbers Stock",
            {"organization": doc.get("organization"), "serial_number": number, "state": "in_stock"},
        )
        if balance != 1:
            errors.append(
                f"Серійний номер „{code}“ відсутній на складі „{_title('Business Unit', doc.get('warehouse'))}“"
            )


def _stock_rows_all(doc):
    """(row number, row, item) of every row with an item: the serial numbers are counted per row of «Запаси»."""
    result = []
    for no, row in enumerate(doc.get(TABLE) or [], start=1):
        if row.get("item"):
            item = frappe.db.get_value("Item", row.item, ["item_name", "use_serial_numbers"], as_dict=True)
            if item:
                result.append((no, row, item))
    return result


def _fmt(value) -> str:
    number = Decimal(str(value or 0)).normalize()
    return format(number.quantize(Decimal(1)) if number == number.to_integral_value() else number, "f")


def _may_override() -> bool:
    """The right «Відвантаження понад ліміт» must be granted to the user: Administrator does not get it implicitly."""
    return bool(
        frappe.db.exists(
            "Has Role", {"parent": frappe.session.user, "parenttype": "User", "role": CREDIT_LIMIT_OVERRIDE_ROLE}
        )
    )


def _check_credit_limit(doc, errors):
    if (doc.get("operation_kind") or SALE) != SALE or not doc.get("contract"):
        return
    contract = frappe.db.get_value(
        "Counterparty Contract", doc.contract, ["contract_name", "credit_limit", "settlement_currency"], as_dict=True
    )
    limit = Decimal(str(contract.credit_limit or 0)) if contract else Decimal(0)
    if limit <= 0:
        return
    from beeone_app.company.settings import get_setting

    mode = get_setting("credit_limit_control")
    if not mode:
        return
    debt = Decimal(
        str(
            _balance_amount(
                doc, {"contract": doc.contract, "settlement_type": "debt", "organization": doc.get("organization")}
            )
        )
    )
    amount = pricing._dec(doc.get("document_amount"))
    if contract.settlement_currency and contract.settlement_currency != doc.get("currency"):
        # the amount of the document goes to the currency of the settlements by the rate of the document (А8)
        amount = amount * pricing._dec(doc.get("exchange_rate") or 1) / pricing._dec(doc.get("exchange_multiplicity") or 1)
    if debt + amount <= limit:
        return
    currency = contract.settlement_currency or doc.get("currency")
    message = (
        f"Перевищено ліміт заборгованості за договором „{contract.contract_name or doc.contract}“: "
        f"борг {debt:.2f} {currency}, ліміт {limit:.2f} {currency}"
    )
    if mode == BLOCK_MODE and not _may_override():
        errors.append(message)
    else:
        frappe.msgprint(message, indicator="orange")


def _balance_amount(doc, filters):
    """Debt of the contract in the currency of the settlements, without the rows of this document."""
    conditions, values = ["1 = 1"], {}
    for key, value in filters.items():
        conditions.append(f"`{key}` = %({key})s")
        values[key] = value
    if doc.get("name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=doc.name, own_type=doc.doctype)
    rows = frappe.db.sql(
        f"select coalesce(sum(`amount_currency`), 0) from `tabCustomer Settlements` where {' and '.join(conditions)}",
        values,
    )
    return rows[0][0] if rows else 0


def collect_balance_errors(doc) -> list[str]:
    errors: list[str] = []
    rows = _stock_rows(doc)
    warehouse = doc.get("warehouse")
    order_warehouse = bool(warehouse) and bool(frappe.db.get_value("Business Unit", warehouse, "use_order_scheme"))
    if order_warehouse:
        frappe.msgprint(ORDER_WAREHOUSE_MESSAGE, indicator="blue")
    _check_stock(doc, rows, errors)
    if not order_warehouse:
        _check_bins(doc, rows, errors)
    _check_consigned(doc, rows, errors)
    _check_order_remainder(doc)
    _check_serials(doc, rows, errors)
    _check_credit_limit(doc, errors)
    return errors


def _run(doc):
    errors = collect_balance_errors(doc)
    if errors:
        frappe.throw(errors, as_list=True)


def check_balances_after_movements(doc):
    """The balance checks of a posting (and of a posted document edited in place), run after the movements are written
    (SalesShipment.check_balances), as 1C controls the balances: the keys are locked by the write of the movements
    (in key order) and only until the commit, not from the start of the posting. Every check reads the balance
    «before the document» (without its own rows), so the texts and the numbers are the ones of a check before writing."""
    _run(doc)
