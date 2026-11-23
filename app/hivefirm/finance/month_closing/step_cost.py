# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Month closing step «Собівартість» (А2 average by month, А3 FIFO).

The key of the calculation is (organization, item, variant, batch): the warehouse is not in it. The final cost of every
expense of the month replaces the estimate of the document: the difference goes to «Запаси» (expense, quantity 0,
registrar the closing). The cost of the expenses of the sale documents goes to «Доходи і витрати» (item «Собівартість
реалізації») and to «Продажі» (the resource `cost`); the difference of a write-off goes to «Доходи і витрати» by the item of
the document. Transfers and reservations are neutral. The entries УП-ЗМ-1 and УП-ЗМ-2 of «Управлінський» are written.
"""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import get_last_day

from hivefirm.finance.month_closing import (
    INCOME_EXPENSE, SALES, STOCK, STOCK_COST_LAYER, StepResult, d, entry, money, predefined_item, write_entries, write_rows,
)
from hivefirm.finance.month_closing.business_line import line_of

NEUTRAL = ("Stock Transfer", "Stock Reservation", "Month Closing")
SALE_REGISTRARS = ("Sales Shipment", "Commission Agent Report", "Retail Sales Report", "Service Act")
WRITE_OFF = "Stock Write Off"
DIMENSIONS = ("organization", "warehouse", "item", "item_variant", "batch", "customer_order", "production_order")
EPSILON = Decimal("0.000001")


def _key(row):
    return (row["organization"], row["item"], row.get("item_variant") or "", row.get("batch") or "")


def _month_rows(doc) -> list[dict]:
    return frappe.get_all(
        STOCK,
        filters={
            "organization": doc.organization,
            "posting_date": ["between", [doc.period_month, get_last_day(doc.period_month)]],
            "registrar_type": ["not in", list(NEUTRAL)],
        },
        fields=[*DIMENSIONS, "qty", "amount", "registrar_type", "registrar", "line_no", "posting_date", "posting_time"],
        order_by="posting_date asc, posting_time asc, creation asc, name asc",
        limit=0,
    )


def _opening(doc) -> dict:
    rows = frappe.db.sql(
        """select item, coalesce(item_variant, ''), coalesce(batch, ''), sum(qty), sum(amount) from `tabStock`
        where organization = %(organization)s and posting_date < %(start)s
        group by item, coalesce(item_variant, ''), coalesce(batch, '')""",
        {"organization": doc.organization, "start": doc.period_month},
    )
    return {(doc.organization, item, variant, batch): (d(qty), d(amount)) for item, variant, batch, qty, amount in rows}


def _last_price(doc, key) -> Decimal | None:
    """The last known unit cost of the key: the latest receipt up to the end of the month."""
    organization, item, variant, batch = key
    found = frappe.db.sql(
        """select amount / qty from `tabStock`
        where organization = %(organization)s and item = %(item)s and coalesce(item_variant, '') = %(variant)s
        and coalesce(batch, '') = %(batch)s and qty > 0 and amount > 0 and posting_date <= %(end)s
        order by posting_date desc, posting_time desc limit 1""",
        {
            "organization": organization, "item": item, "variant": variant, "batch": batch,
            "end": get_last_day(doc.period_month),
        },
    )
    return d(found[0][0]) if found else None


def _final_costs(doc, expense, total_q, total_a, key):
    """Final amounts of the expenses of one key by the average (А2): [(row, amount)]."""
    price = total_a / total_q if total_q > 0 else _last_price(doc, key)
    if price is None:
        return []
    out_q = sum(-d(row["qty"]) for row in expense)
    closes = total_q > 0 and abs(total_q - out_q) < EPSILON
    result, spent = [], Decimal(0)
    for index, row in enumerate(expense):
        qty = -d(row["qty"])
        amount = d(money(qty * price))
        if closes and index == len(expense) - 1:
            amount = total_a - spent
        spent += amount
        result.append((row, amount))
    return result


def average_costs(doc) -> tuple[list, list]:
    opening = _opening(doc)
    receipts, expenses = defaultdict(lambda: [Decimal(0), Decimal(0)]), defaultdict(list)
    for row in _month_rows(doc):
        if d(row["qty"]) > 0:
            receipts[_key(row)][0] += d(row["qty"])
            receipts[_key(row)][1] += d(row["amount"])
        elif d(row["qty"]) < 0:
            expenses[_key(row)].append(row)
    costs = []
    for key, rows in expenses.items():
        open_q, open_a = opening.get(key, (Decimal(0), Decimal(0)))
        total_q, total_a = open_q + receipts[key][0], open_a + receipts[key][1]
        costs += _final_costs(doc, rows, total_q, total_a, key)
    return costs, []


# ---------------------------------------------------------------- FIFO (А3)


def _layer_opening(doc) -> dict:
    """The layers of the end of the previous month: key -> [[receipt moment, document type, document, qty, amount]]."""
    layers = defaultdict(list)
    if not frappe.db.exists("Register", STOCK_COST_LAYER):
        return layers
    rows = frappe.db.sql(
        """select item, coalesce(item_variant, ''), coalesce(batch, ''), receipt_document_type, receipt_document,
        receipt_moment, sum(qty), sum(amount) from `tabStock Cost Layer`
        where organization = %(organization)s and posting_date < %(start)s
        group by item, coalesce(item_variant, ''), coalesce(batch, ''), receipt_document_type, receipt_document, receipt_moment
        having sum(qty) > 0""",
        {"organization": doc.organization, "start": doc.period_month},
    )
    for item, variant, batch, doc_type, document, moment, qty, amount in rows:
        layers[(doc.organization, item, variant, batch)].append([moment, doc_type, document, d(qty), d(amount)])
    for rows_ in layers.values():
        rows_.sort(key=lambda layer: (str(layer[0]), str(layer[2])))
    return layers


def fifo_costs(doc) -> tuple[list, list]:
    """Final amounts by the oldest layers first; returns (costs, layer rows of the month)."""
    layers = _layer_opening(doc)
    month_rows = _month_rows(doc)
    costs, layer_rows = [], []
    last_price = {}
    for row in month_rows:
        key, qty = _key(row), d(row["qty"])
        if qty > 0:
            moment = f"{row['posting_date']} {row['posting_time'] or '00:00:00'}"
            layers[key].append([moment, row["registrar_type"], row["registrar"], qty, d(row["amount"])])
            last_price[key] = d(row["amount"]) / qty
            layer_rows.append(_layer_row(row, "receipt", moment, qty, d(row["amount"])))
            continue
        if qty == 0:
            continue
        need, amount = -qty, Decimal(0)
        queue = layers[key]
        while need > 0 and queue:
            layer = queue[0]
            take = min(need, layer[3])
            part = layer[4] if take == layer[3] else d(money(take * layer[4] / layer[3]))
            amount += part
            layer_rows.append(_layer_row(row, "expense", layer[0], take, part, layer))
            last_price[key] = layer[4] / layer[3]
            layer[3] -= take
            layer[4] -= part
            need -= take
            if layer[3] <= 0:
                queue.pop(0)
        if need > 0:
            # no layer left: the last known price of the key
            price = last_price.get(key) or _last_price(doc, key)
            if price is None:
                continue
            amount += d(money(need * price))
        costs.append((row, amount))
    return costs, layer_rows


def _layer_row(row, direction, moment, qty, amount, layer=None):
    sign = 1 if direction == "receipt" else -1
    return {
        "organization": row["organization"],
        "item": row["item"],
        "item_variant": row.get("item_variant"),
        "batch": row.get("batch"),
        "receipt_document_type": layer[1] if layer else row["registrar_type"],
        "receipt_document": layer[2] if layer else row["registrar"],
        "receipt_moment": moment,
        "qty": sign * float(qty),
        "amount": sign * money(amount),
        "direction": direction,
    }


# ---------------------------------------------------------------- the recipients of the cost


def _document_values(registrar_type, registrar) -> dict:
    """The header values the recipients need; fields the document does not have are absent."""
    meta = frappe.get_meta(registrar_type)
    fields = [f for f in ("business_line", "department", "counterparty", "contract", "operation_kind", "income_expense_item") if meta.has_field(f)]
    return frappe.db.get_value(registrar_type, registrar, fields, as_dict=True) or {} if fields else {}


def adjusted_expenses(doc) -> list[dict]:
    """The expense movements corrected by the step «Собівартість» of the posted closing, in the order of its rows of «Запаси»
    (the n-th adjustment row corrects the n-th movement). The cost is counted again from the same movements of the month:
    the closing itself is not among them (NEUTRAL), so the result is the one the step wrote."""
    costs, _layer_rows = fifo_costs(doc) if doc.cost_method == "fifo" else average_costs(doc)
    return [row for row, amount in costs if -d(row["amount"]) - amount]


# the registrars whose posting already writes the cost of sales (the closing adds only the correction)
SHIPMENT_POSTED_COST = {"Sales Shipment": True}


def run_cost(doc) -> StepResult:
    costs, layer_rows = fifo_costs(doc) if doc.cost_method == "fifo" else average_costs(doc)
    cost_item, other_item = predefined_item("cost_of_goods"), predefined_item("other_expenses")
    stock, income, sales, entries = [], [], [], []
    documents = {}
    for row, amount in costs:
        old = -d(row["amount"])
        delta = old - amount
        if delta:
            # the adjustment is a movement of the closing at its own moment (the last day of the month 23:59:59): all the
            # movements of a document have its moment (docs/склад/регістр-запаси.md, docs/адміністрування/перевірка-регістрів.md,
            # check 4); the ledger closing (К1) finds the corrected expense by `adjusted_expenses`, not by the moment
            stock.append({**{field: row.get(field) for field in DIMENSIONS}, "qty": 0, "amount": money(delta), "direction": "expense"})
        values = documents.setdefault(
            (row["registrar_type"], row["registrar"]), _document_values(row["registrar_type"], row["registrar"])
        )
        line = line_of(values)
        base = {"organization": doc.organization, "department": values.get("department"), "business_line": line, "direction": "expense"}
        order = {"order_type": "Customer Order", "order": row.get("customer_order")} if row.get("customer_order") else {}
        subconto_stock = (row.get("warehouse"), row["item"], row.get("batch"))
        if row["registrar_type"] in SALE_REGISTRARS and values.get("operation_kind", "sale") == "sale":
            # the shipment writes its cost at posting (FIFO of the batches as in 1С, user 2026-11-23): the closing writes
            # only the correction `amount − posted` to «Доходи і витрати», «Продажі» and «Управлінський»
            if SHIPMENT_POSTED_COST.get(row["registrar_type"]):
                amount = amount - old
            if not amount:
                continue
            income.append({**base, **order, "income_expense_item": cost_item, "expense": money(amount)})
            sales.append(
                {
                    "organization": doc.organization, "sales_document_type": row["registrar_type"], "sales_document": row["registrar"],
                    "counterparty": values.get("counterparty"), "contract": values.get("contract"),
                    "customer_order": row.get("customer_order"), "item": row["item"], "item_variant": row.get("item_variant"),
                    "batch": row.get("batch"), "warehouse": row.get("warehouse"), "department": values.get("department"),
                    "business_line": line, "cost": money(amount), "direction": "receipt",
                }
            )
            entries.append(
                entry("УП-ЗМ-1", _("Собівартість реалізації"), doc.organization, "70", "20.1", amount,
                      (cost_item, line, values.get("department")), subconto_stock)
            )
        elif row["registrar_type"] == WRITE_OFF and delta:
            item = values.get("income_expense_item") or other_item
            income.append({**base, **order, "income_expense_item": item, "expense": money(-delta)})
            entries.append(
                entry("УП-ЗМ-2", _("Коригування вартості запасів"), doc.organization, "70", "20.1", -delta,
                      (item, line, values.get("department")), subconto_stock)
            )
    count = write_rows(doc, "cost", STOCK, stock)
    count += write_rows(doc, "cost", INCOME_EXPENSE, income)
    count += write_rows(doc, "cost", SALES, sales)
    if frappe.db.exists("Register", STOCK_COST_LAYER):
        count += write_rows(doc, "cost", STOCK_COST_LAYER, layer_rows)
    count += write_entries(doc, "cost", [row for row in entries if row])
    adjusted = sum(abs(row["amount"]) for row in stock)
    return StepResult(
        "done", [_("Перераховано {0} рядків, коригування {1}").format(len(costs), f"{adjusted:,.2f}")], count, money(adjusted)
    )
