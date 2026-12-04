# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

POSTED_EDITABLE: list[str] = ["Month Closing", "Other Expenses", "Manual Operation"]
DESK = {
    "finance": [
        "Business Line",
        "Income Expense Item",
        "Management Account",
        {"doctype": "Income Expense", "subsection": "Доходи і витрати"},
        {"doctype": "Income Expense Cash Basis", "subsection": "Доходи і витрати"},
        {"doctype": "Other Expenses", "subsection": "Доходи і витрати"},
        {"doctype": "Manual Operation", "subsection": "Доходи і витрати"},
        {"doctype": "Month Closing", "subsection": "Закриття місяця"},
        {"doctype": "Financial Result", "subsection": "Закриття місяця"},
        {"doctype": "Period Lock", "subsection": "Закриття місяця"},
        {"doctype": "Management Entry", "subsection": "Фінансові звіти", "column": "reps"},
        {"doctype": "Management Totals", "subsection": "Фінансові звіти", "column": "reps"},
        {"doctype": "Management Balance Sheet", "subsection": "Фінансові звіти", "column": "reps"},
        {"doctype": "Income Expense Cash Report", "subsection": "Фінансові звіти", "column": "reps", "functional_option": "use_cash_basis_reporting"},
        {"doctype": "Profit And Loss", "subsection": "Фінансові звіти", "column": "reps"},
    ],
}
ACCOUNTING_TOTALS: dict[str, str] = {"Management Entry": "beeone_app.finance.management_ledger.accounting_totals_mapping"}

# Create a payment on the basis of a posted Other Expenses (FIN-413).
BASIS = [
    {
        "source": "Other Expenses",
        "target": target,
        "label": label,
        "method": "beeone_app.finance.basis.make_payment_from_other_expenses",
        "args": {"source_name": "{name}", "target_doctype": target},
        "submitted": 1,
    }
    for target, label in (
        ("Cash Payment", "Видаток з каси"),
        ("Bank Payment", "Списання з рахунку"),
        ("Payment Order", "Платіжне доручення"),
    )
]

# T-2548: the management trial balance had no menu command
DESK["finance"].append({"doctype": "Trial Balance", "subsection": "Фінансові звіти", "column": "reps"})
