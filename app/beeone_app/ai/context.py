# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""What the AI assistant should know about the user's situation and HiveFirm data map (hook beeone_ai_context)."""

import frappe

DATA_MAP = (
	"HiveFirm analytics map for query_data (PostgreSQL). Prefer a ready tool (counterparty_balances, stock_balance, stock_movements, "
	"slow_moving_stock, check_*) when it answers the question; else query a view; tables are the last resort.\n"
	"- Views and their columns:\n"
	"  v_hf_debt_aging(kind 'customer'|'supplier', organization, counterparty, counterparty_name, debt, advance, net_debt, "
	"oldest_debt_date, last_movement_date, aging_days) — who owes whom, overdue days;\n"
	"  v_hf_stock_age(organization, warehouse, warehouse_name, item, item_name, qty, amount, unit_cost, last_sale_date, "
	"days_since_sale, days_since_receipt, sale_price, max_break_even_discount_pct);\n"
	"  v_hf_payment_plan(source, organization, payment_date, direction, counterparty, counterparty_name, "
	"cash_flow_item, document_type, document, amount, approval_state);\n"
	"  v_hf_unlinked_payments(doctype, name, posting_date, organization, operation_kind, counterparty, counterparty_name, "
	"document_amount, purpose);\n"
	"  v_hf_production_variance(production, posting_date, organization, department, production_order, item, item_name, "
	"produced_qty, materials_cost, labour_cost, total_cost, planned_cost, variance_cost);\n"
	"  v_hf_payroll_summary(organization, pay_period, department, employee, employee_name, record_kind, amount).\n"
	"- Tables are named \"tab<DocType>\" in double quotes: \"tabStock\", \"tabSales Register\", \"tabCustomer Settlements\", "
	"\"tabSupplier Settlements\", \"tabCash Balance\", \"tabPayment Calendar\", \"tabBank Payment\", \"tabBank Receipt\", "
	"\"tabProduction\", \"tabPayroll Register\", \"tabLedger Entry\", \"tabItem\", \"tabCounterparty\", \"tabEmployee\"; "
	"check the columns with describe_doctype before using a table (documents: docstatus = 1).\n"
	"- Items: \"tabItem\".name is an internal id; the code the user sees is item_code, nine digits with leading zeros "
	"(«1165» means item_code '000001165'), the article is sku. Pass the user's words to stock_balance(item=...): it "
	"finds the item by code, article, barcode or name.\n"
	"- \"tabStock\" (stock with cost, a register: no docstatus): organization, warehouse, item (= \"tabItem\".name), "
	"item_variant, batch, customer_order, qty, amount, registrar_type, registrar (the document), posting_date, "
	"posting_time, direction ('receipt'|'expense', the expense rows have negative qty and amount). "
	"\"tabStock In Warehouses\" (quantities by warehouse and bin): organization, warehouse, bin, item, qty, registrar_type, "
	"registrar, posting_date. «Why is the balance negative»: call stock_movements(item=...), it gives the first document "
	"after which the balance became negative.\n"
	"- Key reports for run_report: \"Gross Profit Report\", \"Sales Report\", \"Purchases Report\", "
	"\"Stock Balance Report\", \"Cash Flow Report\", \"Cash Balance Report\", \"Payment Calendar Report\", "
	"\"Production Cost Report\", \"Payroll Summary\"."
)


def context(_context):
    from beeone_app.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance import _main_organization

    lines = []
    organization = _main_organization()
    if organization:
        title = frappe.db.get_value("Organization", organization, "title") or organization
        lines.append(f"The user's main organization: «{title}» (Organization {organization}); use it when the question names none.")
    lines.append(DATA_MAP)
    return "\n".join(lines)
