# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Service Act: movements of the register «Доходи і витрати» (PRD-095).

Source of truth: docs/продажі/акт-виконаних-робіт.md («Рухи по регістрах › Доходи і витрати») and
docs/фінанси/регістр-доходи-і-витрати.md. The turnover «Доходи» = the amount without VAT (Σ `total − vat_amount`)
of the rows of «Послуги» in the accounting currency, grouped by `row_order`; article «Виручка від реалізації».
The act writes no expense.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.service_act.service_act_registry import movements
from beeone_app.sales.doctype.service_act.service_act_sales_movements import accounting_factor, service_rows

INCOME = "Income Expense"
REVENUE_ITEM = "sales_revenue"
MONEY = Decimal("0.01")


@movements(INCOME)
def income_movements(doc):
    item = frappe.db.get_value("Income Expense Item", {"predefined_id": REVENUE_ITEM})
    factor = accounting_factor(doc)
    by_order: dict = {}
    for row in service_rows(doc):
        order = row.get("row_order") or None
        amount = pricing._dec(row.get("total")) - pricing._dec(row.get("vat_amount"))
        by_order[order] = by_order.get(order, Decimal(0)) + amount
    return [
        {
            "organization": doc.get("organization"),
            "department": doc.get("department"),
            "business_line": doc.get("business_line"),
            "income_expense_item": item,
            "order_type": "Customer Order" if order else None,
            "order": order,
            "income": float((amount * factor).quantize(MONEY, rounding=ROUND_HALF_UP)),
            "direction": "receipt",
        }
        for order, amount in by_order.items()
    ]
