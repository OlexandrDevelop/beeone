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
        {"doctype": "Ledger Account Analysis", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Account Turnover", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Subconto Trial Balance", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
        {"doctype": "Ledger Journal", "subsection": "Операції", "column": "reps"},
        {"doctype": "Journal Order", "subsection": "Оборотно-сальдова відомість", "column": "reps"},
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

# T-2267: the rules of the other documents of docs/бухоблік/проводки-документів.md
import hivefirm.ledger.postings.purchases  # noqa: F401
import hivefirm.ledger.postings.inventory  # noqa: F401
import hivefirm.ledger.postings.manufacturing  # noqa: F401
import hivefirm.ledger.postings.retail  # noqa: F401
import hivefirm.ledger.postings.money_cash  # noqa: F401
import hivefirm.ledger.postings.money_bank  # noqa: F401
import hivefirm.ledger.postings.finance  # noqa: F401
import hivefirm.ledger.postings.debts  # noqa: F401
import hivefirm.ledger.postings.payroll  # noqa: F401
import hivefirm.ledger.postings.assets  # noqa: F401
import hivefirm.ledger.postings.vat  # noqa: F401

# BUH-215: Налаштування резервів і забезпечень (docs/бухоблік/налаштування-резервів.md)
DESK["ledger"].append("Provision Settings")
# BUH-231: Dividend Accrual
POSTED_EDITABLE.append("Dividend Accrual")
DESK["ledger"].append({"doctype": "Dividend Accrual", "subsection": "Операції"})
# BUH-218: Provision Accrual
POSTED_EDITABLE.append("Provision Accrual")
DESK["ledger"].append({"doctype": "Provision Accrual", "subsection": "Операції"})
# BUH-241: General Ledger (Головна книга)
DESK["ledger"].append({"doctype": "General Ledger", "subsection": "Оборотно-сальдова відомість", "column": "reps"})
# BUH-252: Tax Differences Report
DESK["ledger"].append({"doctype": "Tax Differences Report", "subsection": "Оборотно-сальдова відомість", "column": "reps"})
import hivefirm.ledger.postings.dividends  # noqa: F401  # BUH-234
import hivefirm.ledger.postings.other_settlements  # noqa: F401  # BUH-221
import hivefirm.ledger.postings.provisions  # noqa: F401  # BUH-228
import hivefirm.ledger.postings.vacation_reserve  # noqa: F401  # BUH-264
