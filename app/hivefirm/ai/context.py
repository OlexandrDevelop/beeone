# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""What the AI assistant should know about the user's situation and HiveFirm data map (hook beeone_ai_context)."""

import frappe

DATA_MAP = (
	"HiveFirm analytics map for query_data (PostgreSQL):\n"
	"- Views (ready): v_hf_stock_age (slow-moving stock, unit_cost, sale_price, days_since_sale), "
	"v_hf_debt_aging (customer/supplier net_debt, aging_days), v_hf_payment_plan (Payment Calendar & Payment Request), "
	"v_hf_unlinked_payments (posted Bank/Cash payments without document links), "
	"v_hf_production_variance (actual vs planned production cost), v_hf_payroll_summary (monthly payroll by employee/department).\n"
	"- Core tables: tabStock, \"tabSales Register\", \"tabCustomer Settlements\", \"tabSupplier Settlements\", "
	"\"tabCash Balance\", \"tabPayment Calendar\", \"tabPayment Request\", \"tabBank Payment\", \"tabBank Receipt\", "
	"\"tabProduction Order\", tabProduction, \"tabBill of Materials\", \"tabPayroll Accrual\", \"tabPayroll Register\", "
	"tabTimesheet, \"tabLedger Entry\", tabItem, tabCounterparty, tabEmployee (use docstatus=1 on documents).\n"
	"- Key reports for run_report: \"Gross Profit Report\", \"Sales Report\", \"Purchases Report\", "
	"\"Stock Balance Report\", \"Cash Flow Report\", \"Cash Balance Report\", \"Payment Calendar Report\", "
	"\"Production Cost Report\", \"Payroll Summary\"."
)


def context(_context):
    from hivefirm.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance import _main_organization

    lines = []
    organization = _main_organization()
    if organization:
        title = frappe.db.get_value("Organization", organization, "title") or organization
        lines.append(f"The user's main organization: «{title}» (Organization {organization}); use it when the question names none.")
    lines.append(DATA_MAP)
    return "\n".join(lines)
