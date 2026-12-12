# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Management entries of the warehouse, trade and commission documents (T-2839).

Rules: УП-ВП (Customer Return), УП-ПП (Supplier Return), УП-СЗ (Stock Write-off), УП-ОЗ (Stock Surplus), УП-КВ (Stock Cost
Adjustment), УП-ДВТ (Landed Cost), УП-АВР (Service Act), УП-ЗКН (Commission Agent Report), УП-ЗКТ (Consignor Report) of
docs/фінанси/регістр-управлінський.md, section «Склад, торгівля, комісія (T-2839)». Inventory Writedown writes no
management entry (docs/склад/уцінка-запасів.md: the management cost is not reduced by a writedown).

Every builder takes the document and the movements of the document by the registers (`{register: [row, …]}`: the rows of
`make_movements` or the rows stored in the registers). The amount of an entry is read from those rows — «Запаси» (20.1),
«Доходи і витрати» (60, 70), «Продажі»/«Закупівлі» (VAT) and the settlements (the side 30.x / 31.x) — never calculated
again. A settlement leg is chosen by the movement as in `management_postings.leg`; an amount that is split between several
legs is split in proportion to the legs (the last one takes the rounding rest). A document without a settlement movement
(no contract) posts against 30.1 / 31.1 of the counterparty.
"""

import frappe

from beeone_app.finance.management_postings import (
    CUSTOMER,
    INCOME_EXPENSE,
    STOCK,
    SUPPLIER,
    _chart,
    _legs,
    _money,
    _post,
)
from beeone_app.money.cash_management import _shares

MANAGEMENT = "Management Entry"
SALES = "Sales Register"
PURCHASES = "Purchases Register"
CONSIGNMENT = "Consignment Stock"

# document -> (builder name, the registers the builder reads)
DOCUMENTS = {
    "Customer Return": ("customer_return_entries", (STOCK, SALES, CUSTOMER, INCOME_EXPENSE)),
    "Supplier Return": ("supplier_return_entries", (STOCK, PURCHASES, SUPPLIER)),
    "Stock Write-off": ("stock_write_off_entries", (STOCK, INCOME_EXPENSE)),
    "Stock Surplus": ("stock_surplus_entries", (STOCK, INCOME_EXPENSE)),
    "Stock Cost Adjustment": ("stock_cost_adjustment_entries", (STOCK, INCOME_EXPENSE)),
    "Landed Cost": ("landed_cost_entries", (STOCK, SUPPLIER)),
    "Service Act": ("service_act_entries", (SALES, CUSTOMER, INCOME_EXPENSE)),
    "Commission Agent Report": ("commission_agent_report_entries", (CONSIGNMENT, CUSTOMER, INCOME_EXPENSE)),
    "Consignor Report": ("consignor_report_entries", (INCOME_EXPENSE,)),
}


def ensure_movement_registers():
    """«Management Entry» among the registers of the documents (idempotent; only when the register exists)."""
    from beeone_app.purchases.purchase_documents_movements import _declare

    for doctype in DOCUMENTS:
        _declare(doctype, [MANAGEMENT])


def with_management(doc, result: dict) -> dict:
    """`result` (the movements of the document) with the management entries built from its rows."""
    builder = DOCUMENTS[doc.doctype][0]
    result[MANAGEMENT] = globals()[builder](doc, result)
    return result


# ---------------------------------------------------------------- helpers


def _rows(movements, register):
    return movements.get(register) or []


def _predefined(predefined_id):
    from beeone_app.finance.month_closing import predefined_item

    return predefined_item(predefined_id)


def _line(doc):
    from beeone_app.finance.month_closing.business_line import line_of

    return line_of({"business_line": doc.get("business_line")})


def _default_leg(doc, supplier=False) -> dict:
    """The settlement side of a document that has no settlement movement: the debt of the counterparty."""
    return {
        "account": "31.1" if supplier else "30.1",
        "side": "credit" if supplier else "debit",
        "organization": doc.get("organization"),
        "counterparty": doc.get("counterparty"),
        "values": (doc.get("counterparty"), doc.get("contract"), None),
        "amount": 1.0,
        "currency": None,
    }


def _side(movements, register, side, supplier=False, **conditions) -> list[dict]:
    """The legs of the register on the wanted side of the entry; `conditions` filter the movements by their fields."""
    rows = [
        row
        for row in _rows(movements, register)
        if all(row.get(key) == value for key, value in conditions.items())
    ]
    return [item for item in _legs({register: rows}, register, supplier) if item["side"] == side]


def _group(rows, field, key_fields) -> dict:
    """{key values: Σ |field|} of the rows with a non-zero `field`."""
    result: dict = {}
    for row in rows:
        amount = _money(row.get(field))
        if amount:
            key = tuple(row.get(name) for name in key_fields)
            result[key] = round(result.get(key, 0) + amount, 2)
    return result


def _total(rows, field) -> float:
    return round(sum(_money(row.get(field)) for row in rows), 2)


def _against(doc, chart, code, name, amount, account, values, legs, side, own_currency=None) -> list[dict]:
    """`amount` between the own account (`side` of the entry) and the settlement legs: split by the amounts of the legs;
    the currency amount of a leg follows its share."""
    if not amount:
        return []
    rows = []
    for item, share in zip(legs, _shares(amount, [item["amount"] for item in legs])):
        if not share:
            continue
        currency = None
        if item["currency"] and item["amount"]:
            currency = (item["currency"][0], round(item["currency"][1] * share / item["amount"], 2))
        own = None
        if own_currency and own_currency[1]:
            own = (own_currency[0], round(own_currency[1] * share / amount, 2))
        if side == "debit":
            rows.append(_post(doc, chart, code, name, account, item["account"], share, values, item["values"], own,
                currency, prefer="credit"))
        else:
            rows.append(_post(doc, chart, code, name, item["account"], account, share, item["values"], values, currency,
                own, prefer="debit"))
    return rows


def _stock_values(row):
    return (row.get("warehouse"), row.get("item"), row.get("batch"))


def _stock_entries(doc, chart, code, name, rows, account, values, side, qty_side) -> list[dict]:
    """One entry per row of «Запаси» between 20.1 and the account of the result: `side` is the side of 20.1."""
    entries = []
    for row in rows:
        amount, qty = _money(row.get("amount")), round(abs(float(row.get("qty") or 0)), 3)
        if not (amount or qty):
            continue
        resources = {qty_side: qty} if qty else {}
        if side == "debit":
            entries.append(_post(doc, chart, code, name, "20.1", account, amount, _stock_values(row), values, **resources))
        else:
            entries.append(_post(doc, chart, code, name, account, "20.1", amount, values, _stock_values(row), **resources))
    return entries


def _result_values(rows, field, fallback_item, doc):
    """(article, business line, department) of the first row of «Доходи і витрати» with `field`, else the defaults."""
    for row in rows:
        if row.get(field) and row.get("income_expense_item"):
            return (row.get("income_expense_item"), row.get("business_line") or _line(doc), row.get("department"))
    return (fallback_item, _line(doc), doc.get("department"))


# ---------------------------------------------------------------- УП-ВП: Customer Return


def customer_return_entries(doc, movements) -> list[dict]:
    """УП-ВП-1 Дт 60 Кт 30.x (storno of the revenue), УП-ВП-2 Дт 34 Кт 30.x (storno of the VAT), УП-ВП-3 Дт 20.1 Кт 70
    (the cost of the returned stock). A return from a commission agent moves the stock only (the cost leaves 20.1 at the
    report of the commission agent), it has no entry."""
    if doc.get("operation_kind") == "from_commission_agent":
        return []
    chart = _chart()
    legs = _side(movements, CUSTOMER, "credit") or [_default_leg(doc)]
    income_rows = _rows(movements, INCOME_EXPENSE)
    entries = []
    for (item, line, department), amount in _group(
        [r for r in income_rows if r.get("income")], "income", ("income_expense_item", "business_line", "department")
    ).items():
        entries += _against(doc, chart, "УП-ВП-1", "Сторно виручки", amount, "60", (item, line or _line(doc)), legs, "debit")
    vat = _total(_rows(movements, SALES), "vat_amount")
    entries += _against(doc, chart, "УП-ВП-2", "Сторно ПДВ", vat, "34", (), legs, "debit")
    cost_values = _result_values(income_rows, "expense", _predefined("cost_of_goods"), doc)
    entries += _stock_entries(doc, chart, "УП-ВП-3", "Повернення собівартості", _rows(movements, STOCK), "70", cost_values,
        "debit", "quantity_debit")
    return entries


# ---------------------------------------------------------------- УП-ПП: Supplier Return


def supplier_return_entries(doc, movements) -> list[dict]:
    """УП-ПП-1 Дт 31.x Кт 20.1 (the cost of the returned stock), УП-ПП-2 Дт 31.x Кт 34 (the VAT of the return). The
    difference between the amount of the return and the cost is not posted here (as in the ledger, ПвП-2)."""
    chart = _chart()
    legs = _side(movements, SUPPLIER, "debit", True) or [_default_leg(doc, True) | {"side": "debit"}]
    entries = []
    for row in _rows(movements, STOCK):
        amount, qty = _money(row.get("amount")), round(abs(float(row.get("qty") or 0)), 3)
        if not (amount or qty):
            continue
        rows = _against(doc, chart, "УП-ПП-1", "Повернення постачальнику", amount, "20.1", _stock_values(row), legs, "credit")
        if rows and qty:
            rows[0]["quantity_credit"] = qty
        elif qty:
            rows = [_post(doc, chart, "УП-ПП-1", "Повернення постачальнику", legs[0]["account"], "20.1", 0, legs[0]["values"],
                _stock_values(row), quantity_credit=qty)]
        entries += rows
    entries += _against(doc, chart, "УП-ПП-2", "ПДВ повернення", _total(_rows(movements, PURCHASES), "vat_amount"), "34", (),
        legs, "credit")
    return entries


# ---------------------------------------------------------------- УП-СЗ, УП-ОЗ, УП-КВ: stock documents


def stock_write_off_entries(doc, movements) -> list[dict]:
    """УП-СЗ-1 Дт 70 (the expense item of the document) Кт 20.1: the cost of the written-off stock."""
    values = _result_values(_rows(movements, INCOME_EXPENSE), "expense", doc.get("expense_item"), doc)
    return _stock_entries(doc, _chart(), "УП-СЗ-1", "Списання запасів", _rows(movements, STOCK), "70", values, "credit",
        "quantity_credit")


def stock_surplus_entries(doc, movements) -> list[dict]:
    """УП-ОЗ-1 Дт 20.1 Кт 60 (the income item of the document): the value of the received surplus."""
    values = _result_values(_rows(movements, INCOME_EXPENSE), "income", doc.get("income_item"), doc)
    return _stock_entries(doc, _chart(), "УП-ОЗ-1", "Оприбуткування запасів", _rows(movements, STOCK), "60", values[:2],
        "debit", "quantity_debit")


def stock_cost_adjustment_entries(doc, movements) -> list[dict]:
    """УП-КВ-1 Дт 20.1 Кт 70 (the cost of the batch grew; the cost of sales «cost_of_goods» falls), УП-КВ-2 Дт 70 Кт 20.1
    (the cost fell). The quantity does not change."""
    chart = _chart()
    values = (_predefined("cost_of_goods"), _line(doc), None)
    entries = []
    for row in _rows(movements, STOCK):
        amount = float(row.get("amount") or 0)
        if not _money(amount):
            continue
        if amount > 0:
            entries.append(_post(doc, chart, "УП-КВ-1", "Збільшення вартості партії", "20.1", "70", amount,
                _stock_values(row), values))
        else:
            entries.append(_post(doc, chart, "УП-КВ-2", "Зменшення вартості партії", "70", "20.1", amount, values,
                _stock_values(row)))
    return entries


# ---------------------------------------------------------------- УП-ДВТ: Landed Cost


def landed_cost_entries(doc, movements) -> list[dict]:
    """УП-ДВТ-1 Дт 20.1 Кт 31.1 (the costs allocated to the batch, quantity 0), УП-ДВТ-2 Дт 34 Кт 31.1 (the VAT of the costs)."""
    from beeone_app.purchases.purchase_documents_movements import _dec, _factor, _money as round_money

    chart = _chart()
    legs = _side(movements, SUPPLIER, "credit", True) or [_default_leg(doc, True)]
    entries = []
    for row in _rows(movements, STOCK):
        entries += _against(doc, chart, "УП-ДВТ-1", "Додаткові витрати", _money(row.get("amount")), "20.1",
            _stock_values(row), legs, "debit")
    vat = round_money(sum((_dec(r.get("vat_amount")) for r in doc.get("costs") or []), _dec(0)) * _factor(doc))
    entries += _against(doc, chart, "УП-ДВТ-2", "ПДВ додаткових витрат", vat, "34", (), legs, "debit")
    return entries


# ---------------------------------------------------------------- УП-АВР: Service Act


def service_act_entries(doc, movements) -> list[dict]:
    """УП-АВР-1 Дт 30.x Кт 60 (the revenue without VAT), УП-АВР-2 Дт 30.x Кт 34 (the VAT), УП-АВР-3 Дт 30.2 Кт 30.1 (the
    advance of the contract offset by the act: the pair of expenses of the settlements)."""
    chart = _chart()
    legs = _side(movements, CUSTOMER, "debit", direction="receipt", settlement_type="debt") or [_default_leg(doc)]
    entries = []
    for (item, line, department), amount in _group(
        _rows(movements, INCOME_EXPENSE), "income", ("income_expense_item", "business_line", "department")
    ).items():
        entries += _against(doc, chart, "УП-АВР-1", "Виручка від послуг", amount, "60", (item, line or _line(doc)), legs,
            "credit")
    entries += _against(doc, chart, "УП-АВР-2", "ПДВ від послуг", _total(_rows(movements, SALES), "vat_amount"), "34", (), legs,
        "credit")
    debts = _side(movements, CUSTOMER, "credit", direction="expense", settlement_type="debt")
    for advance in _side(movements, CUSTOMER, "debit", direction="expense", settlement_type="advance") if debts else []:
        entries += _against(doc, chart, "УП-АВР-3", "Зарахування авансу", advance["amount"], advance["account"],
            advance["values"], debts, "debit", advance["currency"])
    return entries


# ---------------------------------------------------------------- УП-ЗКН: Commission Agent Report


def _transfer_warehouse(doc, item):
    """The warehouse the stock was transferred to the commission agent from (the latest transfer of the item)."""
    found = frappe.db.sql(
        "select s.`warehouse` from `tabStock` s join `tabSales Shipment` h on h.`name` = s.`registrar` "
        "where s.`registrar_type` = 'Sales Shipment' and h.`operation_kind` = 'commission_transfer' and h.`docstatus` = 1 "
        "and h.`counterparty` = %s and h.`contract` = %s and s.`item` = %s and s.`qty` < 0 "
        "order by s.`posting_date` desc, s.`posting_time` desc limit 1",
        (doc.get("counterparty"), doc.get("contract"), item),
    )
    return found[0][0] if found else None


def commission_agent_report_entries(doc, movements) -> list[dict]:
    """УП-ЗКН-1 Дт 30.1 Кт 60 (the revenue of the sold rows), УП-ЗКН-2 Дт 30.1 Кт 34 (the VAT), УП-ЗКН-3 Дт 70 Кт 20.1 (the
    cost at which the stock was transferred), УП-ЗКН-4 Дт 70 Кт 30.1 (the commission of the agent), УП-ЗКН-5 Дт 30.2 Кт 30.1
    (the advance of the agent offset by the report). The agent is the counterparty of 30.x; the debt left is the receipt
    «Борг» of the settlements."""
    chart = _chart()
    income_rows = _rows(movements, INCOME_EXPENSE)
    debt = (_side(movements, CUSTOMER, "debit", direction="receipt", settlement_type="debt") or [_default_leg(doc)])[0]
    debt = debt | {"amount": 1.0, "currency": None}
    entries = []
    cost_item, commission_item = _predefined("cost_of_goods"), _predefined("commission_expense")
    revenue = [r for r in income_rows if r.get("income")]
    for (item, line, department), amount in _group(revenue, "income", ("income_expense_item", "business_line", "department")).items():
        entries += _against(doc, chart, "УП-ЗКН-1", "Виручка від продажу комісіонером", amount, "60",
            (item, line or _line(doc)), [debt], "credit")
    entries += _against(doc, chart, "УП-ЗКН-2", "ПДВ від продажу комісіонером", _total(_rows(movements, SALES), "vat_amount"),
        "34", (), [debt], "credit")
    cost = [r for r in income_rows if r.get("expense") and r.get("income_expense_item") == cost_item]
    cost_values = _result_values(cost, "expense", cost_item, doc)
    for row in _rows(movements, CONSIGNMENT):
        amount, qty = _money(row.get("amount")), round(abs(float(row.get("qty") or 0)), 3)
        if amount or qty:
            entries.append(_post(doc, chart, "УП-ЗКН-3", "Собівартість товарів, проданих комісіонером", "70", "20.1", amount,
                cost_values, (_transfer_warehouse(doc, row.get("item")), row.get("item"), row.get("batch")),
                **({"quantity_credit": qty} if qty else {})))
    for (item, line, department), amount in _group(
        [r for r in income_rows if r.get("expense") and r.get("income_expense_item") == commission_item], "expense",
        ("income_expense_item", "business_line", "department"),
    ).items():
        entries += _against(doc, chart, "УП-ЗКН-4", "Винагорода комісіонера", amount, "70", (item, line or _line(doc), department),
            [debt], "debit")
    for advance in _side(movements, CUSTOMER, "debit", direction="expense", settlement_type="advance"):
        entries += _against(doc, chart, "УП-ЗКН-5", "Зарахування авансу комісіонера", advance["amount"], advance["account"],
            advance["values"], [debt], "debit", advance["currency"])
    return entries


# ---------------------------------------------------------------- УП-ЗКТ: Consignor Report


def consignor_report_entries(doc, movements) -> list[dict]:
    """УП-ЗКТ-1 Дт 31.1 Кт 60 (the commission of the firm withheld from the debt to the consignor). The debt itself is the
    sale of the accepted stock, it is not a posting of this report."""
    chart = _chart()
    consignor = _default_leg(doc, True)
    entries = []
    for (item, line, department), amount in _group(
        _rows(movements, INCOME_EXPENSE), "income", ("income_expense_item", "business_line", "department")
    ).items():
        entries += _against(doc, chart, "УП-ЗКТ-1", "Комісійна винагорода", amount, "60", (item, line or _line(doc)), [consignor],
            "credit")
    return entries
