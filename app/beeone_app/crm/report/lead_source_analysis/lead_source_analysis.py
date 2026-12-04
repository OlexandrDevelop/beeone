"""CRM-013 report structure: Lead Source Analysis.

Data selection, grouping and totals belong to the behavior tasks;
this module defines the shared filter and column contract only.
"""

from copy import deepcopy


FILTERS = [
    {
        "fieldname": "date_from",
        "label": "Period From",
        "fieldtype": "Date",
        "reqd": 1
    },
    {
        "fieldname": "date_to",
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
        "fieldname": "source",
        "label": "Source",
        "fieldtype": "MultiSelectList",
        "options": "Lead Source"
    },
    {
        "fieldname": "responsible",
        "label": "Responsible",
        "fieldtype": "Link",
        "options": "Employee"
    },
    {
        "fieldname": "sales_period_mode",
        "label": "Sales Period",
        "fieldtype": "Select",
        "options": "For report period\nSince conversion",
        "default": "Since conversion",
        "reqd": 1
    }
]

COLUMNS = [
    {
        "fieldname": "source",
        "label": "Source",
        "fieldtype": "Link",
        "options": "Lead Source",
        "width": 200
    },
    {
        "fieldname": "leads",
        "label": "Leads",
        "fieldtype": "Int",
        "width": 90
    },
    {
        "fieldname": "converted",
        "label": "Converted",
        "fieldtype": "Int",
        "width": 100
    },
    {
        "fieldname": "conversion",
        "label": "Conversion, %",
        "fieldtype": "Percent",
        "width": 110
    },
    {
        "fieldname": "lost",
        "label": "Lost",
        "fieldtype": "Int",
        "width": 90
    },
    {
        "fieldname": "new_customers",
        "label": "New Customers",
        "fieldtype": "Int",
        "width": 120
    },
    {
        "fieldname": "buyers",
        "label": "Buyers With Sales",
        "fieldtype": "Int",
        "width": 140
    },
    {
        "fieldname": "sales_amount",
        "label": "Sales",
        "fieldtype": "Currency",
        "width": 130
    },
    {
        "fieldname": "gross_profit",
        "label": "Gross Profit",
        "fieldtype": "Currency",
        "width": 130
    },
    {
        "fieldname": "avg_check",
        "label": "Average Check",
        "fieldtype": "Currency",
        "width": 130
    },
    {
        "fieldname": "acquisition_cost",
        "label": "Acquisition Cost",
        "fieldtype": "Currency",
        "width": 140
    },
    {
        "fieldname": "cost_per_customer",
        "label": "Cost Per Customer",
        "fieldtype": "Currency",
        "width": 140
    },
    {
        "fieldname": "roi",
        "label": "ROI, %",
        "fieldtype": "Percent",
        "width": 100
    }
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


REPORT = "Lead Source Analysis"


def get_report_structure(filters=None):
    """The tab «Структура»: the cohort figures and the ratios (conversion, ROI) are computed per source, so the
    source is the only level. Resources: the leads over the converted ones, the sales over the gross profit, the
    acquisition cost over the cost per customer."""
    from beeone_app.administration.report import report_structure

    return report_structure.build(
        dimensions=[("source", "Source")],
        default=["source"],
        resources=[
            ("leads_converted", "Leads", ("leads", "Leads"), ("converted", "Converted")),
            ("sales_profit", "Sales", ("sales_amount", "Sales"), ("gross_profit", "Gross Profit")),
            ("acquisition", "Acquisition Cost", ("acquisition_cost", "Acquisition Cost"),
             ("cost_per_customer", "Cost Per Customer")),
        ],
    )


def execute(filters=None):
    """Lead cohorts and independent sales totals by acquisition source."""
    import json
    import frappe
    from frappe.utils import getdate, flt, nowdate

    filters = frappe._dict(filters or {})
    end = getdate(filters.date_to or nowdate())
    start = getdate(filters.date_from or end.replace(day=1))
    if start > end:
        frappe.throw(frappe._("Invalid reporting period"))
    selected = filters.source or []
    if isinstance(selected, str):
        try:
            selected = json.loads(selected)
        except ValueError:
            selected = [selected]
    if not isinstance(selected, list):
        selected = [selected]
    leads_filter = {"created_on": ["between", [start, end]], "deletion_mark": 0}
    if filters.responsible:
        leads_filter["responsible"] = filters.responsible
    leads = frappe.get_list("Lead", filters=leads_filter,
        fields=["source", "status", "counterparty", "converted_on"], limit_page_length=0)
    customers_filter = {"is_group": 0}
    if filters.responsible:
        customers_filter["responsible"] = filters.responsible
    customers = frappe.get_list("Counterparty", filters=customers_filter,
        fields=["name", "lead_source", "creation"], limit_page_length=0)
    customer_source = {r.name: r.lead_source for r in customers}
    months = (end.year - start.year) * 12 + end.month - start.month + 1
    sources = {r.name: r for r in frappe.get_list("Lead Source", fields=["name", "monthly_cost"], limit_page_length=0)}
    groups = {}
    def group(source):
        return groups.setdefault(source or "", dict(source=source or "", leads=0, converted=0, lost=0,
            new_customers=0, sales_amount=0.0, gross_profit=0.0, buyers=set(), documents=set()))
    converted = {}
    for lead in leads:
        row = group(lead.source)
        row["leads"] += 1
        row["converted"] += lead.status == "converted"
        row["lost"] += lead.status == "lost"
        if lead.status == "converted" and lead.counterparty:
            converted[lead.counterparty] = getdate(lead.converted_on or start)
    for customer in customers:
        if start <= getdate(customer.creation) <= end:
            group(customer.lead_source)["new_customers"] += 1
    sales_filter = {"posting_date": ["<=", end]}
    if filters.organization:
        sales_filter["organization"] = filters.organization
    if filters.responsible:
        sales_filter["responsible"] = filters.responsible
    for sale in frappe.get_list("Sales Register", filters=sales_filter,
        fields=["counterparty", "posting_date", "amount", "cost", "direction", "sales_document_type", "sales_document"],
        limit_page_length=0):
        if sale.counterparty not in customer_source:
            continue
        if filters.sales_period_mode == "Since conversion":
            since = converted.get(sale.counterparty)
            if not since or sale.posting_date < since:
                continue
        elif sale.posting_date < start:
            continue
        row = group(customer_source[sale.counterparty])
        sign = -1 if sale.direction == "expense" else 1
        row["sales_amount"] += flt(sale.amount) * sign
        row["gross_profit"] += (flt(sale.amount) - flt(sale.cost)) * sign
        row["buyers"].add(sale.counterparty)
        row["documents"].add((sale.sales_document_type, sale.sales_document))
    for source, settings in sources.items():
        if flt(settings.monthly_cost) or source in selected:
            group(source)
    rows = []
    for source, row in groups.items():
        if selected and source not in selected:
            continue
        row["conversion"] = flt(row["converted"] / row["leads"] * 100, 2) if row["leads"] else 0
        row["avg_check"] = flt(row["sales_amount"] / len(row["documents"]), 2) if row["documents"] else 0
        row["buyers"] = len(row["buyers"])
        del row["documents"]
        row["acquisition_cost"] = flt(flt(sources[source].monthly_cost) * months, 2) if source in sources else 0
        row["cost_per_customer"] = flt(row["acquisition_cost"] / row["new_customers"], 2) if row["new_customers"] else 0
        row["roi"] = flt((row["gross_profit"] - row["acquisition_cost"]) / row["acquisition_cost"] * 100, 2) if row["acquisition_cost"] else None
        for key in ("sales_amount", "gross_profit"):
            row[key] = flt(row[key], 2)
        rows.append(row)
    from beeone_app.administration.report import report_structure

    rows = sorted(rows, key=lambda r: (-r["sales_amount"], r["source"]))
    return report_structure.apply_list(REPORT, get_report_structure(filters), get_columns(), rows, detail="source")
