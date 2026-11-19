# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Платформні змінні підсистеми «бухоблік» (ledger)."""

POSTED_EDITABLE = ["Ledger Operation"]

DESK = {
    "ledger": [
        "Subconto Kind",
        "Tax Kind",
        "Ledger Policy",
        "Ledger Account Mapping",
        {"doctype": "Ledger Account", "subsection": "План рахунків"},
        {"doctype": "Ledger Operation", "subsection": "Операції"},
        {"doctype": "Ledger Entry", "subsection": "Операції", "column": "reps"},
        {"doctype": "Ledger Period Closing", "subsection": "Закриття періоду"},
        {"doctype": "Ledger Totals", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Trial Balance", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Account Trial Balance", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Account Card", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Journal", "subsection": "Операції", "column": "reps"},
        {"doctype": "Balance Sheet F1", "subsection": "Фінансова звітність", "column": "reps"},
        {"doctype": "Income Statement F2", "subsection": "Фінансова звітність", "column": "reps"},
    ],
}

ACCOUNTING_TOTALS: dict[str, str] = {"Ledger Entry": "hivefirm.ledger.totals.accounting_totals_mapping"}

MOVEMENT_EXTENDERS = ["hivefirm.ledger.postings.engine.extend_movements"]

import hivefirm.ledger.postings.commission_agent_report  # noqa: F401
import hivefirm.ledger.postings.sales_shipment_revenue  # noqa: F401
import hivefirm.ledger.postings.sales_shipment_cost  # noqa: F401

# BUH-106: Ledger Operation has no create-on-the-basis entries (docs: «Введення на підставі» — none).
BASIS: list = []

import hivefirm.ledger.postings.service_act_return  # noqa: F401
import hivefirm.ledger.postings.opening_balances  # noqa: F401
