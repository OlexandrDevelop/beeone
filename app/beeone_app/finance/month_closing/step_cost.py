# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Month closing step «Собівартість» (А2 average by month, А3 FIFO).

The key of the calculation is (organization, item, variant, batch): the warehouse is not in it, except FIFO with the
policy flag «Собівартість (партії) по складах» — then the warehouse is in the key and a transfer moves the layers of the
sending warehouse to the receiving one (as «Партии товаров на складах» of 1С); the flag «Зупиняти при нестачі партій» stops
the step when an expense finds no layer. The final cost of every
expense of the month replaces the estimate of the document: the difference goes to «Запаси» (expense, quantity 0,
registrar the closing; for the receipt side of a transfer the difference is a receipt). The cost of the expenses of the sale documents goes to «Доходи і витрати» (item «Собівартість
реалізації») and to «Продажі» (the resource `cost`); the difference of a write-off goes to «Доходи і витрати» by the item of
the document. Transfers and reservations are neutral. The entries УП-ЗМ-1 and УП-ЗМ-2 of «Управлінський» are written.
"""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import get_last_day

from beeone_app.finance.month_closing import (
    INCOME_EXPENSE, SALES, STOCK, STOCK_COST_LAYER, StepResult, d, entry, money, predefined_item, write_entries, write_rows,
)
from beeone_app.finance.month_closing.business_line import line_of

NEUTRAL = ("Stock Transfer", "Stock Reservation", "Month Closing")
SALE_REGISTRARS = (
    "Sales Shipment", "Commission Agent Report", "Retail Sales Report", "Retail Sales Report Doc", "POS Receipt", "POS Return",
    "Service Act",
)
# `operation_kind` of the sale documents: a sale; a non-automated retail report (an automated one writes no stock rows)
SALE_KINDS = ("sale", "non_automated")
COMMISSION_TRANSFER = "commission_transfer"
DIMENSIONS = ("organization", "warehouse", "item", "item_variant", "batch", "customer_order", "production_order")
EPSILON = Decimal("0.000001")


def _key(row):
    return (row["organization"], row["item"], row.get("item_variant") or "", row.get("batch") or "")


def _month_rows(doc, transfers=False, before=False) -> list[dict]:
    """The movements of the month (`before`: all the movements before it); the transfers only when the cost is counted by
    warehouse (FIFO by warehouse)."""
    neutral = [name for name in NEUTRAL if not (transfers and name == "Stock Transfer")]
    period = ["<", doc.period_month] if before else ["between", [doc.period_month, get_last_day(doc.period_month)]]
    return frappe.get_all(
        STOCK,
        filters={
            "organization": doc.organization,
            "posting_date": period,
            "registrar_type": ["not in", neutral],
        },
        fields=[*DIMENSIONS, "qty", "amount", "registrar_type", "registrar", "line_no", "posting_date", "posting_time", "name"],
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

TRANSFER = "Stock Transfer"
RECEIPT = "Purchase Receipt"


def fifo_options(doc) -> dict:
    """The FIFO flags of the accounting policy on the month: batches by warehouse, stop on a shortage of batches."""
    from beeone_app.company.policy import last_values

    values = last_values(doc.organization, get_last_day(doc.period_month)) or {}
    return {
        "by_warehouse": bool(values.get("cost_by_warehouse")),
        "stop_on_shortage": bool(values.get("stop_on_batch_shortage")),
    }


def _fifo_key(row, by_warehouse):
    warehouse = (row.get("warehouse") or "") if by_warehouse else ""
    return (row["organization"], warehouse, row["item"], row.get("item_variant") or "", row.get("batch") or "")


def _moment(posting_date, posting_time) -> str:
    """`YYYY-MM-DD HH:MM:SS`: the layers are ordered by this string (a time of 9:00 sorts before 10:00)."""
    text = str(posting_time or "00:00:00").split(".")[0]
    parts = (text.split(":") + ["0", "0"])[:3]
    return f"{posting_date} {int(parts[0]):02d}:{int(parts[1]):02d}:{int(float(parts[2])):02d}"


def _layer_opening(doc, by_warehouse=False) -> dict:
    """The layers of the end of the previous month: key -> [[receipt moment, document type, document, qty, amount]]."""
    layers = defaultdict(list)
    if not frappe.db.exists("Register", STOCK_COST_LAYER):
        return layers
    warehouse = "coalesce(warehouse, '')" if by_warehouse else "''"
    # a constant is not a grouping column (PostgreSQL: «non-integer constant in GROUP BY»)
    grouped = f"{warehouse}, " if by_warehouse else ""
    rows = frappe.db.sql(
        f"""select {warehouse}, item, coalesce(item_variant, ''), coalesce(batch, ''), receipt_document_type,
        receipt_document, receipt_moment, sum(qty), sum(amount) from `tabStock Cost Layer`
        where organization = %(organization)s and posting_date < %(start)s
        group by {grouped}item, coalesce(item_variant, ''), coalesce(batch, ''), receipt_document_type,
        receipt_document, receipt_moment
        having sum(qty) > 0""",
        {"organization": doc.organization, "start": doc.period_month},
    )
    for store, item, variant, batch, doc_type, document, moment, qty, amount in rows:
        moment = str(moment).split(".")[0]
        layers[(doc.organization, store, item, variant, batch)].append([moment, doc_type, document, d(qty), d(amount)])
    for rows_ in layers.values():
        rows_.sort(key=lambda layer: (str(layer[0]), str(layer[2])))
    return layers


def _push(queue, layer):
    """Put a layer into the queue by its receipt moment (a transfer brings old layers into a warehouse)."""
    order = (str(layer[0]), str(layer[2]))
    index = len(queue)
    while index > 0 and (str(queue[index - 1][0]), str(queue[index - 1][2])) > order:
        index -= 1
    queue.insert(index, layer)


def _consume(queue, need):
    """Take `need` from the oldest layers: [(layer, qty, amount)] and the quantity left uncovered."""
    parts = []
    while need > 0 and queue:
        layer = queue[0]
        take = min(need, layer[3])
        part = layer[4] if take == layer[3] else d(money(take * layer[4] / layer[3]))
        parts.append((layer, take, part))
        layer[3] -= take
        layer[4] -= part
        need -= take
        if layer[3] <= 0:
            queue.pop(0)
    return parts, need


def fifo_costs(doc, options=None) -> tuple[list, list]:
    """Final amounts by the oldest layers first; returns (costs, layer rows of the month).

    `costs` is [(row, final amount)]: the expenses of the month and, with the batches by warehouse, also the receipt side of
    the transfers (its final amount is the cost of the layers taken from the sending warehouse). Without the batches by
    warehouse the transfers are neutral (the key has no warehouse). With `stop_on_shortage` an expense that finds no
    layer stops the step with the list (as the ТТВ change of «Проведение по партиям» in 1С); otherwise the shortage is
    valued at the last known price of the key.
    """
    options = options or fifo_options(doc)
    by_warehouse = options.get("by_warehouse")
    landed = _landed_per_unit(doc)
    layers, opening_rows = _layer_opening(doc, by_warehouse), []
    if not _has_layers_before(doc):
        # the first FIFO closing (the history came from 1С or was posted under the average): the layers of the start of the
        # month are counted again from all the movements before it and written as receipts of the closing
        history = _month_rows(doc, transfers=by_warehouse, before=True)
        if history:
            layers = defaultdict(list)
            _replay(doc, layers, history, by_warehouse, {}, landed)
            opening_rows = [_opening_layer_row(doc, key, layer) for key, queue in layers.items() for layer in queue if layer[3] > 0]
    else:
        # «Додаткові витрати» of the month for the receipts of the earlier months go to what is left of their layers
        opening_rows = _add_late_landed(doc, layers, _landed_per_unit(doc, since=doc.period_month))
    costs, layer_rows, shortages = _replay(doc, layers, _month_rows(doc, transfers=by_warehouse), by_warehouse, options, landed)
    if shortages and options.get("stop_on_shortage"):
        frappe.throw(_shortage_message(shortages), title=_("Нестача партій"))
    return costs, opening_rows + layer_rows


def _has_layers_before(doc) -> bool:
    if not frappe.db.exists("Register", STOCK_COST_LAYER):
        return True
    return bool(frappe.db.sql(
        "select 1 from `tabStock Cost Layer` where organization = %(organization)s and posting_date < %(start)s limit 1",
        {"organization": doc.organization, "start": doc.period_month},
    ))


def _opening_layer_row(doc, key, layer):
    organization, warehouse, item, variant, batch = key
    return {
        "organization": organization, "warehouse": warehouse or None, "item": item, "item_variant": variant or None,
        "batch": batch or None, "receipt_document_type": layer[1], "receipt_document": layer[2], "receipt_moment": layer[0],
        "qty": float(layer[3]), "amount": money(layer[4]), "direction": "receipt",
    }


def _landed_per_unit(doc, since=None) -> dict:
    """{(purchase receipt, item, variant, batch): additional cost per base unit}: the posted «Додаткові витрати» and
    «Коригування вартості партій» up to the end of the month (`since`: only those dated from it) spread over the received
    quantity, as the shipment does at posting (the batch cost of 1С includes the delivery and the corrections of the cost).
    Their own rows of «Запаси» have no quantity: FIFO would lose them."""
    from beeone_app.inventory.doctype.stock_cost_adjustment.stock_cost_adjustment import adjustments

    end = get_last_day(doc.period_month)
    allocated = defaultdict(Decimal)
    if frappe.db.exists("DocType", "Landed Cost"):
        for receipt, item, variant, batch, amount in frappe.db.sql(
            f"""select lcr.receipt, lcr.item, coalesce(lcr.item_variant, ''), coalesce(lcr.batch, ''), sum(lcr.allocated_amount)
            from `tabLanded Cost Receipt` lcr join `tabLanded Cost` lc on lc.name = lcr.parent
            where lc.docstatus = 1 and lc.organization = %(organization)s and lc.posting_date <= %(end)s
            {"and lc.posting_date >= %(since)s" if since else ""}
            group by lcr.receipt, lcr.item, coalesce(lcr.item_variant, ''), coalesce(lcr.batch, '')""",
            {"organization": doc.organization, "end": end, "since": since},
        ):
            allocated[(receipt, item, variant, batch)] += d(amount)
    for key, delta in adjustments(doc.organization, end=end, since=since).items():
        allocated[key] += delta
    if not allocated:
        return {}
    received = {
        (registrar, item, variant, batch): d(qty)
        for registrar, item, variant, batch, qty in frappe.db.sql(
            """select registrar, item, coalesce(item_variant, ''), coalesce(batch, ''), sum(qty) from `tabStock`
            where organization = %(organization)s and registrar_type = %(receipt)s and qty > 0 and registrar in %(receipts)s
            group by registrar, item, coalesce(item_variant, ''), coalesce(batch, '')""",
            {"organization": doc.organization, "receipt": RECEIPT, "receipts": tuple({key[0] for key in allocated})},
        )
    }
    return {key: amount / received[key] for key, amount in allocated.items() if amount and received.get(key)}


def _add_late_landed(doc, layers, landed) -> list:
    """Add the additional costs of the month to the open layers of earlier receipts; the layer rows (quantity 0)."""
    rows = []
    for key, queue in layers.items():
        for layer in queue:
            extra = landed.get((layer[2], key[2], key[3], key[4])) if layer[1] == RECEIPT else None
            if extra and layer[3] > 0:
                amount = d(money(extra * layer[3]))
                layer[4] += amount
                rows.append({**_opening_layer_row(doc, key, layer), "qty": 0, "amount": money(amount)})
    return rows


def _replay(doc, layers, rows, by_warehouse, options, landed=None) -> tuple[list, list, list]:
    """FIFO over the movements in their order: (costs, layer rows, shortages); `layers` is changed in place."""
    landed = landed or {}
    # the receipt side of a transfer follows its expense side (the same line of the document)
    transfer_receipts = {}
    if by_warehouse:
        for row in rows:
            if row["registrar_type"] == TRANSFER and d(row["qty"]) > 0:
                transfer_receipts[(row["registrar"], row["line_no"])] = row
    paired = set(transfer_receipts)
    costs, layer_rows, shortages = [], [], []
    last_price, known = {}, {}
    for row in rows:
        key, qty = _fifo_key(row, by_warehouse), d(row["qty"])
        is_transfer = row["registrar_type"] == TRANSFER
        if qty > 0:
            if is_transfer and (row["registrar"], row["line_no"]) in paired:
                continue
            moment, amount = _moment(row["posting_date"], row["posting_time"]), d(row["amount"])
            if row["registrar_type"] == RECEIPT:
                extra = landed.get((row["registrar"], row["item"], row.get("item_variant") or "", row.get("batch") or ""))
                if extra:
                    amount += d(money(extra * qty))
            layers[key].append([moment, row["registrar_type"], row["registrar"], qty, amount])
            last_price[key] = amount / qty
            layer_rows.append(_layer_row(row, "receipt", moment, qty, amount))
            continue
        if qty == 0:
            continue
        parts, need = _consume(layers[key], -qty)
        amount = Decimal(0)
        for layer, take, part in parts:
            amount += part
            layer_rows.append(_layer_row(row, "expense", layer[0], take, part, layer))
            last_price[key] = part / take
        if need > 0:
            # no layer left: the last known price of the key (a transfer without any price moves the quantity at zero)
            price = last_price.get(key)
            if price is None:
                if key not in known:
                    known[key] = _last_price(doc, key[:1] + key[2:])
                price = known[key]
            if options.get("stop_on_shortage") or price is None:
                shortages.append((row, need))
            if price is None and not is_transfer:
                continue
            part = d(money(need * price)) if price is not None else Decimal(0)
            amount += part
            parts.append(([_moment(row["posting_date"], row["posting_time"]), row["registrar_type"], row["registrar"]], need, part))
        costs.append((row, amount))
        receipt = transfer_receipts.pop((row["registrar"], row["line_no"]), None) if is_transfer else None
        if receipt is not None:
            # the layers move to the receiving warehouse with their receipt document, moment and cost
            target = layers[_fifo_key(receipt, by_warehouse)]
            for layer, take, part in parts:
                _push(target, [layer[0], layer[1], layer[2], take, part])
                layer_rows.append(_layer_row(receipt, "receipt", layer[0], take, part, layer))
            costs.append((receipt, amount))
    return costs, layer_rows, shortages


def _shortage_message(shortages) -> str:
    lines = []
    for row, need in shortages[:50]:
        item = frappe.db.get_value("Item", row["item"], "item_name") or row["item"]
        warehouse = frappe.db.get_value("Business Unit", row.get("warehouse"), "title") if row.get("warehouse") else ""
        lines.append(
            _("{0} {1} від {2}: „{3}“{4} — бракує {5}").format(
                _(row["registrar_type"]), row["registrar"], frappe.utils.formatdate(row["posting_date"]), item,
                f", {warehouse}" if warehouse else "", f"{float(need):g}",
            )
        )
    more = len(shortages) - len(lines)
    if more > 0:
        lines.append(_("… ще {0}").format(more))
    return _("Не вистачає партій для списання (облікова політика: «Зупиняти при нестачі партій»):") + "<br>" + "<br>".join(lines)


def _layer_row(row, direction, moment, qty, amount, layer=None):
    sign = 1 if direction == "receipt" else -1
    return {
        "organization": row["organization"],
        "warehouse": row.get("warehouse"),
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
    return [row for row, amount in costs if _delta(row, amount)]


def _delta(row, amount) -> Decimal:
    """The adjustment of the stock value of a movement: the estimate minus the final cost of an expense (written as a
    negative expense), the final cost minus the estimate of the receipt side of a transfer."""
    if d(row["qty"]) > 0:
        return amount - d(row["amount"])
    return -d(row["amount"]) - amount


# the registrars whose posting already writes the cost of sales (the closing adds only the correction)
SHIPMENT_POSTED_COST = {"Sales Shipment": True, "POS Receipt": True, "POS Return": True, "Retail Sales Report Doc": True}


def run_cost(doc) -> StepResult:
    costs, layer_rows = fifo_costs(doc) if doc.cost_method == "fifo" else average_costs(doc)
    cost_item, other_item = predefined_item("cost_of_goods"), predefined_item("other_expenses")
    stock, income, sales, entries = [], [], [], []
    documents = {}
    for row, amount in costs:
        if d(row["qty"]) > 0:
            # the receipt side of a transfer: the layers brought from the sending warehouse
            delta = _delta(row, amount)
            if delta:
                stock.append({**{field: row.get(field) for field in DIMENSIONS}, "qty": 0, "amount": money(delta), "direction": "receipt"})
            continue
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
        if row["registrar_type"] in SALE_REGISTRARS and values.get("operation_kind", "sale") in SALE_KINDS:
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
        elif delta and values.get("operation_kind") != COMMISSION_TRANSFER:
            # a write-off and every other expense of stock (production, special wear, …): the correction is an expense of the
            # period by the item of the document (T-2842: 20.1 stays equal to «Запаси»); goods passed to a commission agent
            # stay in the stock, only the estimate changes (docs/фінанси/закриття-місяця.md, «Приймач вартості»)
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
