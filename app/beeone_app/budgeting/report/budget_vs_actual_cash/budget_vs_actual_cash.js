frappe.query_reports["Budget vs Actual Cash"] = {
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
      "fieldname": "cash_kind",
      "label": "Cash Kind",
      "fieldtype": "Select",
      "options": "\ncash\nbank"
    },
    {
      "fieldname": "cash_account",
      "label": "Cash Account",
      "fieldtype": "Dynamic Link",
      "options": "cash_kind"
    },
    {
      "fieldname": "cash_flow_item",
      "label": "Cash Flow Item",
      "fieldtype": "Link",
      "options": "Cash Flow Item"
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
      "fieldname": "cash_flow_activity",
      "label": "Cash Flow Activity",
      "fieldtype": "Select",
      "options": "\noperating\ninvesting\nfinancing"
    },
    {
      "fieldname": "include_transfers",
      "label": "Include Transfers",
      "fieldtype": "Check",
      "default": "0"
    },
    {
      "fieldname": "periodicity",
      "label": "Periodicity",
      "fieldtype": "Select",
      "options": "scenario_step\nyear\nnone",
      "default": "scenario_step",
      "reqd": 1
    }
  ]
};
