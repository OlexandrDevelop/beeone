# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

POSTED_EDITABLE: list[str] = ["Month Closing", "Other Expenses"]
DESK = {
    "finance": [
        "Business Line",
        "Income Expense Item",
        "Management Account",
        {"doctype": "Income Expense", "subsection": "Доходи і витрати"},
        {"doctype": "Income Expense Cash Basis", "subsection": "Доходи і витрати"},
        {"doctype": "Other Expenses", "subsection": "Доходи і витрати"},
        {"doctype": "Month Closing", "subsection": "Закриття місяця"},
        {"doctype": "Financial Result", "subsection": "Закриття місяця"},
        {"doctype": "Period Lock", "subsection": "Закриття місяця"},
        {"doctype": "Management Entry", "subsection": "Фінансові звіти", "column": "reps"},
        {"doctype": "Management Totals", "subsection": "Фінансові звіти", "column": "reps"},
        {"doctype": "Management Balance Sheet", "subsection": "Фінансові звіти", "column": "reps"},
    ],
}
ACCOUNTING_TOTALS: dict[str, str] = {"Management Entry": "hivefirm.finance.management_ledger.accounting_totals_mapping"}
