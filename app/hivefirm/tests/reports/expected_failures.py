"""Scenarios that fail because of defects of the reports (not fixed in this task): {(report, scenario): the error}.

Each is run as an expected failure: when a report is fixed its scenario passes, the run reports an unexpected
success and the entry is to be removed."""

EXPECTED_FAILURES = {
    ('Activity Log Report', 'default'):
        'AttributeError: report module has no execute()',
    ('Activity Log Report', "log_level=''"):
        'AttributeError: report module has no execute()',
    ('Activity Log Report', "log_level='error'"):
        'AttributeError: report module has no execute()',
    ('Activity Log Report', "log_level='info'"):
        'AttributeError: report module has no execute()',
    ('Activity Log Report', "log_level='warning'"):
        'AttributeError: report module has no execute()',
    ('Activity Log Report', "operation=''"):
        'AttributeError: report module has no execute()',
    ('Activity Log Report', "operation='Exchange'"):
        'AttributeError: report module has no execute()',
    ('Activity Log Report', "operation='Impersonate'"):
        'AttributeError: report module has no execute()',
    ('Activity Log Report', "operation='Login'"):
        'AttributeError: report module has no execute()',
    ('Activity Log Report', "operation='Logout'"):
        'AttributeError: report module has no execute()',
    ('Activity Log Report', "operation='Processing'"):
        'AttributeError: report module has no execute()',
    ('Activity Log Report', "operation='Settings'"):
        'AttributeError: report module has no execute()',
    ('Activity Log Report', "status=''"):
        'AttributeError: report module has no execute()',
    ('Activity Log Report', "status='Failed'"):
        'AttributeError: report module has no execute()',
    ('Activity Log Report', "status='Success'"):
        'AttributeError: report module has no execute()',
    ('Budget vs Actual P&L', 'default'):
        "ModuleNotFoundError: No module named 'hivefirm.budgeting.report.budget_vs_actual_p&l'",
    ('Budget vs Actual P&L', "deviation_view='amount'"):
        "ModuleNotFoundError: No module named 'hivefirm.budgeting.report.budget_vs_actual_p&l'",
    ('Budget vs Actual P&L', "deviation_view='both'"):
        "ModuleNotFoundError: No module named 'hivefirm.budgeting.report.budget_vs_actual_p&l'",
    ('Budget vs Actual P&L', "deviation_view='percent'"):
        "ModuleNotFoundError: No module named 'hivefirm.budgeting.report.budget_vs_actual_p&l'",
    ('Budget vs Actual P&L', "fact_basis='accrual'"):
        "ModuleNotFoundError: No module named 'hivefirm.budgeting.report.budget_vs_actual_p&l'",
    ('Budget vs Actual P&L', "fact_basis='cash'"):
        "ModuleNotFoundError: No module named 'hivefirm.budgeting.report.budget_vs_actual_p&l'",
    ('Budget vs Actual P&L', 'organization=second organization'):
        "ModuleNotFoundError: No module named 'hivefirm.budgeting.report.budget_vs_actual_p&l'",
    ('Budget vs Actual P&L', "periodicity='none'"):
        "ModuleNotFoundError: No module named 'hivefirm.budgeting.report.budget_vs_actual_p&l'",
    ('Budget vs Actual P&L', "periodicity='scenario_step'"):
        "ModuleNotFoundError: No module named 'hivefirm.budgeting.report.budget_vs_actual_p&l'",
    ('Budget vs Actual P&L', "periodicity='year'"):
        "ModuleNotFoundError: No module named 'hivefirm.budgeting.report.budget_vs_actual_p&l'",
    ('Cash Book', 'default'):
        'SQL error (frappe.log_error then fails with InFailedSqlTransaction): GroupingError: column "tabCash Balance.posting_date" must appear in the GROUP BY clause or be used in an aggregate function',
    ('Cash Book', 'organization=second organization'):
        'SQL error (frappe.log_error then fails with InFailedSqlTransaction): GroupingError: column "tabCash Balance.posting_date" must appear in the GROUP BY clause or be used in an aggregate function',
    ('Cash Book', "part='Вкладний аркуш'"):
        'SQL error (frappe.log_error then fails with InFailedSqlTransaction): GroupingError: column "tabCash Balance.posting_date" must appear in the GROUP BY clause or be used in an aggregate function',
    ('Cash Book', "part='Звіт касира'"):
        'SQL error (frappe.log_error then fails with InFailedSqlTransaction): GroupingError: column "tabCash Balance.posting_date" must appear in the GROUP BY clause or be used in an aggregate function',
    ('Cash Book', "part='Обидва'"):
        'SQL error (frappe.log_error then fails with InFailedSqlTransaction): GroupingError: column "tabCash Balance.posting_date" must appear in the GROUP BY clause or be used in an aggregate function',
    ('EP FOP Return', 'default'):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "group=''"):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "group='ep_group_1'"):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "group='ep_group_2'"):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "group='ep_group_3_3pct'"):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "group='ep_group_3_5pct'"):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', 'organization=second organization'):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "report_type='correcting'"):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "report_type='new_original'"):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "report_type='original'"):
        'AttributeError: report module has no execute()',
    ('EP LLC Return', 'default'):
        'AttributeError: report module has no execute()',
    ('EP LLC Return', 'organization=second organization'):
        'AttributeError: report module has no execute()',
    ('EP LLC Return', "report_type='correcting'"):
        'AttributeError: report module has no execute()',
    ('EP LLC Return', "report_type='new_original'"):
        'AttributeError: report module has no execute()',
    ('EP LLC Return', "report_type='original'"):
        'AttributeError: report module has no execute()',
    ('Income Book', 'default'):
        'AttributeError: report module has no execute()',
    ('Income Book', 'organization=second organization'):
        'AttributeError: report module has no execute()',
    ('Income Book', "quarter=''"):
        'AttributeError: report module has no execute()',
    ('Income Book', "quarter='1'"):
        'AttributeError: report module has no execute()',
    ('Income Book', "quarter='2'"):
        'AttributeError: report module has no execute()',
    ('Income Book', "quarter='3'"):
        'AttributeError: report module has no execute()',
    ('Income Book', "quarter='4'"):
        'AttributeError: report module has no execute()',
    ('Income Book', 'show_non_income=0'):
        'AttributeError: report module has no execute()',
    ('Income Book', 'show_non_income=1'):
        'AttributeError: report module has no execute()',
    ('Income Expense Book', 'confirmed_only=0'):
        'AttributeError: report module has no execute()',
    ('Income Expense Book', 'confirmed_only=1'):
        'AttributeError: report module has no execute()',
    ('Income Expense Book', 'default'):
        'AttributeError: report module has no execute()',
    ('Income Expense Book', 'organization=second organization'):
        'AttributeError: report module has no execute()',
    ('Income Expense Book', "section='All'"):
        'AttributeError: report module has no execute()',
    ('Income Expense Book', "section='Expenses'"):
        'AttributeError: report module has no execute()',
    ('Income Expense Book', "section='Income'"):
        'AttributeError: report module has no execute()',
    ('Ledger Account Card', 'default'):
        "TypeError: '<' not supported between instances of 'NoneType' and 'datetime.time'",
    ('Ledger Account Card', 'organization=second organization'):
        "TypeError: '<' not supported between instances of 'NoneType' and 'datetime.time'",
    ('Ledger Account Card', "side='both'"):
        "TypeError: '<' not supported between instances of 'NoneType' and 'datetime.time'",
    ('Ledger Account Card', "side='debit'"):
        "TypeError: '<' not supported between instances of 'NoneType' and 'datetime.time'",
    ('Ledger Account Card', 'with_quantity=0'):
        "TypeError: '<' not supported between instances of 'NoneType' and 'datetime.time'",
    ('Ledger Account Card', 'with_quantity=1'):
        "TypeError: '<' not supported between instances of 'NoneType' and 'datetime.time'",
    ('Profit Tax Return', 'cumulative=0'):
        'AttributeError: report module has no execute()',
    ('Profit Tax Return', 'cumulative=1'):
        'AttributeError: report module has no execute()',
    ('Profit Tax Return', 'default'):
        'AttributeError: report module has no execute()',
    ('Profit Tax Return', 'manual_differences=0'):
        'AttributeError: report module has no execute()',
    ('Profit Tax Return', 'manual_differences=1'):
        'AttributeError: report module has no execute()',
    ('Profit Tax Return', 'organization=second organization'):
        'AttributeError: report module has no execute()',
    ('Profit Tax Return', "periodicity='half_year'"):
        'AttributeError: report module has no execute()',
    ('Profit Tax Return', "periodicity='nine_months'"):
        'AttributeError: report module has no execute()',
    ('Profit Tax Return', "periodicity='quarter'"):
        'AttributeError: report module has no execute()',
    ('Profit Tax Return', "periodicity='year'"):
        'AttributeError: report module has no execute()',
    ('Profit Tax Return', "variant='declaration'"):
        'AttributeError: report module has no execute()',
    ('Profit Tax Return', "variant='tax_differences_calculation'"):
        'AttributeError: report module has no execute()',
    ('Property Income Return', 'default'):
        'AttributeError: report module has no execute()',
    ('Property Income Return', 'organization=second organization'):
        'AttributeError: report module has no execute()',
    ('Property Income Return', "report_type='correcting'"):
        'AttributeError: report module has no execute()',
    ('Property Income Return', "report_type='new_original'"):
        'AttributeError: report module has no execute()',
    ('Property Income Return', "report_type='original'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', 'default'):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "kind='Certificates'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "kind='Payments'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "kind='Reports'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', 'organizations=second organization'):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', 'pending_only=0'):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', 'pending_only=1'):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status=''"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='accepted'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='checked'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='draft'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='filled'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='not_created'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='outdated'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='rejected'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='sent'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='signed'"):
        'AttributeError: report module has no execute()',
    ('Retail Fiscal Report', 'default'):
        'AttributeError: report module has no execute()',
    ('Retail Fiscal Report', 'only_differences=0'):
        'AttributeError: report module has no execute()',
    ('Retail Fiscal Report', 'only_differences=1'):
        'AttributeError: report module has no execute()',
    ('Retail Fiscal Report', 'organization=second organization'):
        'AttributeError: report module has no execute()',
    ('Serial Number History', 'default'):
        'SQL error (frappe.log_error then fails with InFailedSqlTransaction): UndefinedColumn: column "state" does not exist',
    ('Serial Number History', 'organization=second organization'):
        'SQL error (frappe.log_error then fails with InFailedSqlTransaction): UndefinedColumn: column "state" does not exist',
    ('Serial Number History', "variant='Історія номера'"):
        'SQL error (frappe.log_error then fails with InFailedSqlTransaction): UndefinedColumn: column "state" does not exist',
    ('Serial Number History', "variant='Відвантажені контрагенту'"):
        'SQL error (frappe.log_error then fails with InFailedSqlTransaction): UndefinedColumn: column "state" does not exist',
    ('Serial Number History', "variant='Номери на складі'"):
        'SQL error (frappe.log_error then fails with InFailedSqlTransaction): UndefinedColumn: column "state" does not exist',
    ('Warehouse Stock Report', 'show_bins=0'):
        'SQL error (frappe.log_error then fails with InFailedSqlTransaction): UndefinedColumn: column s.basis_document_type does not exist',
    ('Warehouse Stock Report', 'show_pending=1'):
        'SQL error (frappe.log_error then fails with InFailedSqlTransaction): SyntaxError: non-integer constant in GROUP BY',
    ('Warehouse Stock Report', "variant='Очікуване'"):
        'SQL error (frappe.log_error then fails with InFailedSqlTransaction): SyntaxError: non-integer constant in GROUP BY',
}
