"""ЄП юрособи: cash income, VAT-dependent rate and quarterly payments."""

from copy import deepcopy

REPORT = "EP LLC Return"

REPORT_TYPES = "original\nnew_original\ncorrecting"

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "period_number", "label": "Period Number", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "report_type", "label": "Report Type", "fieldtype": "Select",
     "options": REPORT_TYPES, "default": "original", "reqd": 1},
]

COLUMNS = [
    {"fieldname": "line", "label": "Line", "fieldtype": "Data", "width": 70},
    {"fieldname": "indicator", "label": "Indicator", "fieldtype": "Data", "width": 360},
    {"fieldname": "value", "label": "Value", "fieldtype": "Float", "width": 140},
    {"fieldname": "source", "label": "Source", "fieldtype": "Data", "width": 200},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def get_report_structure(filters=None):
    """The tab «Структура» of the declaration: the lines of the declaration, as the blank has them (the only level is the line of the form); no resources (one
    value a line)."""
    from beeone_app.ledger.report import structure

    return structure.form_structure()


def execute(filters=None):
    """Cash-basis income and dated VAT-dependent tax, docs rows 1–10."""
    import calendar
    from datetime import date
    import frappe
    from frappe.utils import cint, flt
    from beeone_app.company.policy import policy_on_date
    from beeone_app.company.tax_parameters import tax_parameter

    filters = frappe._dict(filters or {})
    if not filters.organization:
        return get_columns(), []
    frappe.get_doc("Organization", filters.organization).check_permission("read")
    year, quarter = cint(filters.year), cint(filters.period_number or 1)
    if year < 2000 or year > 9998 or quarter not in (1, 2, 3, 4):
        frappe.throw(frappe._("Invalid reporting period"))
    end_month = quarter * 3
    end = date(year, end_month, calendar.monthrange(year, end_month)[1])
    start = date(year, end_month - 2, 1)
    policy = policy_on_date(filters.organization, end)
    vat = bool(policy and policy.vat_payer)
    rate = tax_parameter("ep3_rate_vat" if vat else "ep3_rate_no_vat", filters.organization, end)
    limit = tax_parameter("ep3_income_limit", filters.organization, date(year, 1, 1))
    if rate is None or limit is None:
        frappe.throw(frappe._("Tax parameters are not configured"))
    entries = frappe.get_list("Tax Book Entry", filters={
        "organization": filters.organization, "entry_kind": "income",
        "entry_date": ["between", [date(year, 1, 1), end]],
    }, fields=["entry_date", "amount"], limit_page_length=0)
    # Tax Book Entry.amount already excludes VAT; never subtract it twice.
    cumulative = flt(sum(flt(r.amount) for r in entries), 2)
    previous = flt(sum(flt(r.amount) for r in entries if r.entry_date < start), 2)
    income = flt(cumulative - previous, 2)
    tax = flt(income * flt(rate) / 100, 2)
    budget = frappe.get_list("Budget Settlement", filters={
        "organization": filters.organization, "charge_kind": "single_tax",
        "tax_period": ["between", [start, end]], "posting_date": ["<=", end],
    }, fields=["accrued", "paid"], limit_page_length=0)
    paid = flt(sum(flt(r.paid) for r in budget), 2)
    employees = frappe.get_list("Employee", filters={"organization": filters.organization},
        fields=["hire_date", "dismissal_date"], limit_page_length=0)
    count = sum(bool(e.hire_date and e.hire_date <= end and
                     (not e.dismissal_date or e.dismissal_date >= end)) for e in employees)
    values = [int(vat), cumulative, previous, income, rate, tax, paid, max(tax - paid, 0), count,
              max(cumulative - flt(limit), 0)]
    titles = ["Ознака платника ПДВ", "Дохід наростаючим підсумком", "Дохід попередніх періодів",
              "Дохід кварталу", "Ставка ЄП, %", "Сума ЄП за квартал", "Сплачено ЄП за квартал",
              "Сума до сплати", "Кількість працівників", "Перевищення ліміту доходу"]
    rows = [dict(line=str(i), indicator=title, value=flt(value, 2), amount=flt(value, 2),
                 source="Книга обліку / політика / розрахунки з бюджетом")
            for i, (title, value) in enumerate(zip(titles, values), 1)]
    from beeone_app.ledger.report import structure

    return structure.stacked(REPORT, get_columns(), rows, get_report_structure(filters))
