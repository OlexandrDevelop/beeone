# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Predefined Cash Flow Items and the cash_flow_item_* constants."""

import frappe

# (predefined_id, title, direction, cash_flow_activity)
PREDEFINED = [
    ("customer_receipts", "Оплата від покупців", "receipt", "operating"),
    ("supplier_payments", "Оплата постачальникам", "payment", "operating"),
    ("payroll", "Зарплата", "payment", "operating"),
    ("taxes", "Податки", "payment", "operating"),
    ("advance_holder_issue", "Видача під звіт", "payment", "operating"),
    ("advance_holder_return", "Повернення від підзвітних осіб", "receipt", "operating"),
    ("transfer", "Переміщення між касами", "", "operating"),
    ("other_receipts", "Інше надходження", "receipt", "operating"),
    ("other_payments", "Інша витрата", "payment", "operating"),
    ("opening_balance", "Початковий залишок", "", "operating"),
    ("deposit_return", "Повернення депозиту", "receipt", "investing"),
    ("acquiring", "Надходження від еквайрінгу", "receipt", "operating"),
    ("loans", "Кредити та позики", "", "financing"),
    ("currency_exchange", "Купівля/продаж валюти", "", "operating"),
    # financing items substituted by `ledger_account` of the "Інші розрахунки з контрагентами" kind (T-2284)
    ("owner_contributions", "Внески власників", "receipt", "financing"),
    ("dividends_paid", "Виплата дивідендів", "payment", "financing"),
    ("loan_flows", "Отримання / повернення позик", "", "financing"),
    ("lease_payments", "Лізингові платежі", "payment", "financing"),
    ("interest_paid", "Сплата відсотків", "payment", "financing"),
    # refunds to customers: «Оплата від покупців» is for receipts only, a Cash / Bank Payment does not accept it (T-2752)
    ("customer_refunds", "Повернення коштів покупцям", "payment", "operating"),
]

# the items added by T-2284 (GRO-358); the patch adopts user-made items with the same title
PREDEFINED_T2284 = ["owner_contributions", "dividends_paid", "loan_flows", "lease_payments", "interest_paid"]

# the item added by T-2752; the patch adopts a user-made payment item with the same title
PREDEFINED_T2752 = ["customer_refunds"]

# predefined_id -> (Form 3 line of a receipt, Form 3 line of a payment); an item absent here is classified by the account
# (T-3037; НП(С)БО 1 п. 12–13, Форма 3). The items of both directions carry both lines.
FORM3_LINES = {
    "customer_refunds": ("", "3140"),
    "owner_contributions": ("3300", ""),
    "dividends_paid": ("", "3350"),
    "lease_payments": ("", "3360"),
    "interest_paid": ("", "3355"),
    "loans": ("3305", "3345"),
    "loan_flows": ("3305", "3345"),
}

# BeeOne Settings field -> predefined_id
CONSTANTS = {
    "cash_flow_item_customer_receipts": "customer_receipts",
    "cash_flow_item_supplier_payments": "supplier_payments",
}


def get_predefined(predefined_id):
    """Return the name of the Cash Flow Item with the given predefined_id; KeyError if unknown."""
    if predefined_id not in {row[0] for row in PREDEFINED}:
        raise KeyError(predefined_id)
    name = frappe.db.get_value("Cash Flow Item", {"predefined_id": predefined_id}, "name")
    if not name:
        raise KeyError(predefined_id)
    return name
