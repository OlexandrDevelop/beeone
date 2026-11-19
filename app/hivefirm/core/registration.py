# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Registration of all registers and of the registers every document writes (Document Movements), on migrate.

Each subsystem declares its registers in an idempotent `ensure_*` function next to the register or the document;
before this module only some documents called theirs (e.g. the money documents from their controller), so on a
fresh site a Sales Shipment was posted with no stock, sales or settlement movements. Order: the registers first,
then the documents (a document declaration needs its registers to exist).
"""

import frappe

REGISTERS = [
    "hivefirm.sales.doctype.customer_orders_register.customer_orders_register.ensure_register",
    "hivefirm.sales.doctype.invoices_for_payment_register.invoices_for_payment_register.ensure_register",
    "hivefirm.sales.doctype.sales_register.sales_register.ensure_register",
    "hivefirm.company.platform.ensure_currency_rate_register",
    "hivefirm.company.doctype.opening_balance_entry.opening_balance_ledger.ensure_management_register",
    "hivefirm.company.doctype.currency_rate.currency_rate.ensure_register",
    "hivefirm.payroll.doctype.payroll_settlements.payroll_settlements.ensure_register",
    "hivefirm.payroll.doctype.planned_earnings.planned_earnings.ensure_register",
    "hivefirm.payroll.doctype.payroll_register.payroll_register.ensure_register",
    "hivefirm.payroll.doctype.employee_history.employee_history.ensure_register",
    "hivefirm.manufacturing.doctype.production_orders_register.production_orders_register.ensure_register",
    "hivefirm.manufacturing.doctype.work_in_progress.work_in_progress.ensure_register",
    "hivefirm.money.doctype.acquiring_settlements.acquiring_settlements.ensure_register",
    "hivefirm.money.doctype.cash_balance.cash_balance.ensure_register",
    "hivefirm.money.doctype.advance_holder_settlements.advance_holder_settlements.ensure_register",
    "hivefirm.money.doctype.payment_calendar.payment_calendar.ensure_register",
    "hivefirm.tax_reporting.doctype.budget_settlement.budget_settlement.ensure_register",
    "hivefirm.tax_reporting.doctype.tax_parameter.tax_parameter.ensure_register",
    "hivefirm.tax_reporting.doctype.tax_book_entry.tax_book_entry.ensure_register",
    "hivefirm.services.doctype.resource_load_register.resource_load_register.ensure_register",
    "hivefirm.services.doctype.worked_time_register.worked_time_register.ensure_register",
    "hivefirm.retail.doctype.pos_cash_register.pos_cash_register.ensure_register",
    "hivefirm.vat.doctype.vat_credit.vat_credit.ensure_register",
    "hivefirm.vat.doctype.vat_first_event.vat_first_event.ensure_register",
    "hivefirm.vat.doctype.vat_liabilities.vat_liabilities.ensure_register",
    "hivefirm.finance.doctype.stock_cost_layer.stock_cost_layer.ensure_register",
    "hivefirm.finance.doctype.income_expense_cash_basis.income_expense_cash_basis.ensure_register",
    "hivefirm.finance.doctype.financial_result.financial_result.ensure_register",
    "hivefirm.finance.management_ledger.ensure_register",
    "hivefirm.finance.doctype.income_expense.income_expense.ensure_register",
    "hivefirm.settlements.doctype.supplier_settlements.supplier_settlements.ensure_register",
    "hivefirm.settlements.doctype.customer_settlements.customer_settlements.ensure_register",
    "hivefirm.assets.doctype.asset_depreciation_params.asset_depreciation_params.ensure_register",
    "hivefirm.assets.doctype.asset_balance.asset_balance.ensure_register",
    "hivefirm.purchases.doctype.purchases_register.purchases_register.ensure_register",
    "hivefirm.ledger.chart.ensure_ledger_entry_register",
    "hivefirm.purchases.doctype.supplier_orders_register.supplier_orders_register.ensure_register",
    "hivefirm.ledger.doctype.ledger_account_mapping.ledger_account_mapping.ensure_register",
    "hivefirm.ledger.doctype.ledger_policy.ledger_policy.ensure_register",
    "hivefirm.inventory.doctype.stock_in_warehouses.stock_in_warehouses.ensure_register",
    "hivefirm.inventory.doctype.consignment_stock.consignment_stock.ensure_register",
    "hivefirm.inventory.doctype.stock.stock.ensure_register",
    "hivefirm.inventory.doctype.stock_to_receive.stock_to_receive.ensure_register",
    "hivefirm.inventory.doctype.serial_numbers_stock.serial_numbers_stock.ensure_register",
    "hivefirm.inventory.doctype.stock_to_ship.stock_to_ship.ensure_register",
    "hivefirm.pricing.doctype.item_price.item_price.ensure_register",
    "hivefirm.pricing.doctype.counterparty_item_price.counterparty_item_price.ensure_register",
    "hivefirm.budgeting.doctype.budget_register.budget_register.ensure_register",
]

DOCUMENTS = [
    "hivefirm.settlements.doctype.debt_offset.debt_offset_settlement_movements.ensure_movement_registers",
    "hivefirm.settlements.doctype.debt_adjustment.debt_adjustment_movements.ensure_movement_registers",
    "hivefirm.purchases.purchase_documents_movements.ensure_movement_registers",
    "hivefirm.purchases.doctype.purchase_receipt.purchase_receipt_movements.ensure_movement_registers",
    "hivefirm.sales.doctype.service_act.service_act_sales_movements.ensure_movement_registers",
    "hivefirm.sales.doctype.commission_agent_report.commission_agent_report_movements.ensure_movement_registers",
    "hivefirm.sales.doctype.sales_shipment.sales_shipment_settlement_movements.ensure_settlement_registers",
    "hivefirm.sales.doctype.sales_shipment.sales_shipment_stock_movements.ensure_movement_registers",
    "hivefirm.sales.doctype.sales_shipment.sales_shipment_tax_movements.ensure_tax_registers",
    "hivefirm.sales.doctype.sales_shipment.sales_shipment_commission_movements.ensure_commission_register",
    "hivefirm.sales.doctype.customer_return.customer_return_movements.ensure_movement_registers",
    "hivefirm.sales.doctype.sales_shipment.sales_shipment_sales_movements.ensure_sales_registers",
    "hivefirm.company.doctype.opening_balance_entry.opening_balance_posting.ensure_movement_registers",
    "hivefirm.sales.doctype.service_act.service_act_settlements_movements.ensure_settlement_registers",
    "hivefirm.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal.ensure_movement_registers",
    "hivefirm.manufacturing.doctype.production.production_movements.ensure_movement_registers",
    "hivefirm.money.doctype.payment_request.payment_request.ensure_movement_registers",
    "hivefirm.money.doctype.cash_payment.cash_payment.ensure_movement_registers",
    "hivefirm.money.doctype.expense_report.expense_report.ensure_movement_registers",
    "hivefirm.money.doctype.cash_receipt.cash_receipt.ensure_movement_registers",
    "hivefirm.money.doctype.card_payment.card_payment.ensure_movement_registers",
    "hivefirm.money.doctype.bank_receipt.bank_receipt.ensure_movement_registers",
    "hivefirm.money.doctype.bank_payment.bank_payment.ensure_movement_registers",
    "hivefirm.services.doctype.time_sheet_entry.time_sheet_entry.ensure_movement_registers",
    "hivefirm.retail.posting_stock.ensure_movement_registers",
    "hivefirm.retail.posting_cash.ensure_movement_registers",
    "hivefirm.retail.posting_book.ensure_movement_registers",
    "hivefirm.retail.posting_sales.ensure_movement_registers",
    "hivefirm.retail.doctype.retail_sales_report.retail_sales_report_movements.ensure_movement_registers",
    "hivefirm.vat.doctype.incoming_tax_invoice.incoming_tax_invoice.ensure_movement_registers",
    "hivefirm.vat.doctype.tax_invoice.tax_invoice.ensure_movement_registers",
    "hivefirm.finance.doctype.other_expenses.other_expenses.ensure_movement_registers",
    "hivefirm.finance.doctype.manual_operation.manual_operation.ensure_movement_registers",
    "hivefirm.assets.doctype.depreciation.depreciation.ensure_movement_registers",
    "hivefirm.purchases.doctype.supplier_return.supplier_return_movements.ensure_movement_registers",
    "hivefirm.inventory.doctype.stock_surplus.stock_surplus.ensure_movement_registers",
    "hivefirm.inventory.doctype.warehouse_issue_order.warehouse_issue_order.ensure_movement_registers",
    "hivefirm.inventory.doctype.stock_write_off.stock_write_off.ensure_movement_registers",
    "hivefirm.inventory.doctype.stock_transfer.stock_transfer.ensure_movement_registers",
    "hivefirm.inventory.doctype.stock_reservation.stock_reservation.ensure_movement_registers",
    "hivefirm.inventory.doctype.warehouse_receipt_order.warehouse_receipt_order.ensure_movement_registers",
    "hivefirm.pricing.doctype.price_setting.price_setting.ensure_movement_registers",
    "hivefirm.payroll.doctype.payroll_accrual.payroll_accrual.ensure_movement_registers",
    "hivefirm.assets.doctype.asset_acquisition.asset_acquisition.ensure_movement_registers",
    "hivefirm.assets.doctype.asset_transfer.asset_transfer.ensure_movement_registers",
    "hivefirm.assets.doctype.asset_disposal.asset_disposal.ensure_movement_registers",
    "hivefirm.finance.doctype.month_closing.month_closing.ensure_movement_registers",
    "hivefirm.ledger.doctype.ledger_period_closing.ledger_period_closing.ensure_movement_registers",
    "hivefirm.vat.doctype.tax_invoice_adjustment.tax_invoice_adjustment_movements.ensure_movement_registers",
    "hivefirm.tax_reporting.budget_settlement_movements.ensure_movement_registers",
    "hivefirm.ledger.doctype.ledger_operation.ledger_operation.ensure_movement_registers",
    "hivefirm.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_movements.ensure_movement_registers",
    "hivefirm.purchases.doctype.supplier_invoice_for_payment.supplier_invoice_for_payment_movements.ensure_movement_registers",
    "hivefirm.purchases.doctype.consignor_report.consignor_report_movements.ensure_movement_registers",
]


def ensure_all():
    for path in REGISTERS + DOCUMENTS:
        try:
            frappe.get_attr(path)()
        except Exception:
            frappe.log_error(title=f"HiveFirm registration: {path}")
