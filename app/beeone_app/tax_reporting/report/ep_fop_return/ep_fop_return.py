"""ЄП ФОП: dated policy groups, cash income and dated tax parameters."""

from copy import deepcopy

REPORT = "EP FOP Return"

GROUPS = "\nep_group_1\nep_group_2\nep_group_3_3pct\nep_group_3_5pct"
REPORT_TYPES = "original\nnew_original\ncorrecting"

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "group", "label": "Group", "fieldtype": "Select", "options": GROUPS,
     "read_only": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "period_number", "label": "Period Number", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "report_type", "label": "Report Type", "fieldtype": "Select",
     "options": REPORT_TYPES, "default": "original", "reqd": 1},
]

COLUMNS = [
    {"fieldname": "line", "label": "Line", "fieldtype": "Data", "width": 70},
    {"fieldname": "indicator", "label": "Indicator", "fieldtype": "Data", "width": 360},
    {"fieldname": "group", "label": "Group", "fieldtype": "Data", "width": 110},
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
    """The tab «Структура» of the declaration: the lines of the declaration by the single tax group, as the blank has them (the only level is the line of the form); no resources (one
    value a line)."""
    from beeone_app.ledger.report import structure

    return structure.form_structure()


def execute(filters=None):
    """Annual/grouped declaration from dated policies, cash book and tax rates."""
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
    year_start = date(year, 1, 1)
    policy = policy_on_date(filters.organization, date(year, quarter * 3, 1))
    annual = policy and policy.tax_system in ("simplified_1", "simplified_2")
    end_month = 12 if annual else quarter * 3
    end = date(year, end_month, calendar.monthrange(year, end_month)[1])
    current_start = date(year, max(end_month - 2, 1), 1)
    entries = frappe.get_list("Tax Book Entry", filters={
        "organization": filters.organization, "entry_kind": "income",
        "entry_date": ["between", [year_start, end]],
    }, fields=["entry_date", "amount"], limit_page_length=0)
    employees = frappe.get_list("Employee", filters={"organization": filters.organization},
        fields=["hire_date", "dismissal_date"], limit_page_length=0)
    staff = sum(bool(e.hire_date and e.hire_date <= end and
                     (not e.dismissal_date or e.dismissal_date >= end)) for e in employees)
    months = {}
    policies = {}
    for month in range(1, end_month + 1):
        on = date(year, month, calendar.monthrange(year, month)[1])
        item = policy_on_date(filters.organization, on)
        if not item or item.tax_system not in ("simplified_1", "simplified_2", "simplified_3"):
            continue
        group = {"simplified_1": "ep_group_1", "simplified_2": "ep_group_2",
                 "simplified_3": "ep_group_3_3pct" if item.vat_payer else "ep_group_3_5pct"}[item.tax_system]
        months.setdefault(group, []).append(month)
        policies[month] = group
    liabilities = frappe.get_list("VAT Liabilities", filters={
        "organization": filters.organization, "posting_date": ["between", [year_start, end]],
    }, fields=["posting_date", "operation_class", "base"], limit_page_length=0)
    # the limit of the group 3 is one for the year: the income of the 3 % and 5 % sections counts together (п. 291.4 ПКУ),
    # chronologically; the excess is taxed at 15 % (п. 293.4 ПКУ)
    from beeone_app.tax_reporting.fop_taxes import EXCESS_RATE, split_by_limit

    third = {g: m for g, m in months.items() if g.startswith("ep_group_3")}
    group3_limit = tax_parameter("ep3_income_limit", filters.organization, year_start) if third else None
    in_year = lambda month: sum(flt(e.amount) for e in entries if e.entry_date.month == month)
    chronology = sorted((m, g) for g, ms in third.items() for m in ms)
    split_now = split_by_limit([(g, in_year(m)) for m, g in chronology], group3_limit or 0)
    split_before = split_by_limit([(g, in_year(m)) for m, g in chronology if m < current_start.month], group3_limit or 0)
    rows = []
    for group, active_months in sorted(months.items()):
        number = 1 if group == "ep_group_1" else 2 if group == "ep_group_2" else 3
        def parameter(key, on=end):
            value = tax_parameter(key, filters.organization, on)
            if value is None:
                frappe.throw(frappe._("Tax parameters are not configured: «{0}» on {1}").format(
                    key, on.strftime("%d.%m.%Y")))
            return flt(value)
        own = [e for e in entries if policies.get(e.entry_date.month) == group]
        income = flt(sum(flt(e.amount) for e in own), 2)
        previous = flt(sum(flt(e.amount) for e in own if e.entry_date < current_start), 2)
        current = flt(income - previous, 2)
        rate = parameter("ep3_rate_vat" if group.endswith("3pct") else "ep3_rate_no_vat") if number == 3 else 0
        ep1 = flt(parameter("ep1_rate", year_start) * parameter("living_wage", year_start) / 100, 2) if number == 1 else 0
        ep2 = flt(parameter("ep2_rate", year_start) * parameter("min_wage", year_start) / 100, 2) if number == 2 else 0
        fixed_tax = flt((ep1 + ep2) * len(active_months), 2)
        budget = frappe.get_list("Budget Settlement", filters={
            "organization": filters.organization, "charge_kind": "single_tax",
            "tax_period": ["between", [year_start, end]], "posting_date": ["<=", end],
        }, fields=["tax_period", "paid"], limit_page_length=0)
        paid = flt(sum(flt(b.paid) for b in budget if policies.get(b.tax_period.month) == group), 2)
        limit = parameter(f"ep{number}_income_limit", year_start)
        over = max(income - limit, 0)
        tax = flt(current * rate / 100, 2)
        if number == 3:
            (base_now, over), (base_then, over_then) = (split_now.get(group, (0, 0)), split_before.get(group, (0, 0)))
            tax = flt((base_now - base_then) * rate / 100 + (over - over_then) * EXCESS_RATE / 100, 2)
        vat_rows = [r for r in liabilities if policies.get(r.posting_date.month) == group]
        taxable = flt(sum(flt(r.base) for r in vat_rows if r.operation_class in
                          ("taxable_main", "taxable_other", "zero_export", "zero_other")), 2)
        non_taxable = flt(sum(flt(r.base) for r in vat_rows if r.operation_class in
                              ("exempt", "not_object")), 2)
        values = [number, len(active_months), staff, income, previous, current, rate, tax,
                  ep1, ep2, fixed_tax, paid, taxable + non_taxable, over,
                  tax if number == 3 else fixed_tax - paid]
        titles = ["Група ЄП", "Кількість місяців з групою", "Кількість працівників", "Дохід наростаючим підсумком",
                  "Дохід попередніх періодів", "Дохід поточного кварталу", "Ставка ЄП, %", "ЄП за квартал",
                  "Ставка групи 1 за місяць", "Ставка групи 2 за місяць", "ЄП за рік", "Сплачено ЄП",
                  "Дохід від операцій за класами ПДВ", "Перевищення ліміту", "Сума до сплати"]
        for i, (title, value) in enumerate(zip(titles, values), 1):
            rows.append(dict(line=str(i), indicator=title, group=group, value=flt(value, 2),
                             amount=flt(value, 2), source="Політика / книга обліку / параметри податків",
                             taxable_income=taxable if i == 13 else None,
                             non_taxable_income=non_taxable if i == 13 else None))
    from beeone_app.ledger.report import structure

    return structure.stacked(REPORT, get_columns(), rows, get_report_structure(filters))
