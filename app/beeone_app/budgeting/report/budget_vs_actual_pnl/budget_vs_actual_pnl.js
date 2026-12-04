frappe.query_reports["Budget vs Actual P&L"] = {
  "filters": [
    {
      "fieldname": "period_from",
      "label": "Period From",
      "fieldtype": "Date",
      "reqd": 1
    },
    {
      "fieldname": "period_to",
      "label": "Period To",
      "fieldtype": "Date",
      "reqd": 1
    },
    {
      "fieldname": "organization",
      "label": "Organization",
      "fieldtype": "Link",
      "options": "Organization"
    },
    {
      "fieldname": "scenario",
      "label": "Planning Scenario",
      "fieldtype": "Link",
      "options": "Planning Scenario",
      "reqd": 1
    },
    {
      "fieldname": "department",
      "label": "Department",
      "fieldtype": "Link",
      "options": "Business Unit"
    },
    {
      "fieldname": "business_line",
      "label": "Business Line",
      "fieldtype": "Link",
      "options": "Business Line"
    },
    {
      "fieldname": "income_expense_item",
      "label": "Income and Expense Item",
      "fieldtype": "Link",
      "options": "Income Expense Item"
    },
    {
      "fieldname": "fact_basis",
      "label": "Fact Basis",
      "fieldtype": "Select",
      "options": "accrual\ncash",
      "default": "accrual",
      "reqd": 1
    },
    {
      "fieldname": "periodicity",
      "label": "Periodicity",
      "fieldtype": "Select",
      "options": "scenario_step\nyear\nnone",
      "default": "scenario_step",
      "reqd": 1
    },
    {
      "fieldname": "deviation_view",
      "label": "Show Deviation In",
      "fieldtype": "Select",
      "options": "amount\npercent\nboth",
      "default": "both",
      "reqd": 1
    },
    {
      "fieldname": "threshold_percent",
      "label": "Only Deviation Above, %",
      "fieldtype": "Float",
      "precision": 2
    }
  ]
};
