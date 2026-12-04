"""Annual FOP income less documented expenses, taxes and advances."""

from copy import deepcopy

REPORT = "Property Income Return"

REPORT_TYPES = "original\nnew_original\ncorrecting"

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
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
    """The tab «Структура» of the declaration: the lines as the blank has them (the only level is the line of the
    form); no resources (one value a line)."""
    from beeone_app.ledger.report import structure

    return structure.form_structure()


def execute(filters=None):
    """Annual cash income less documented expenses; docs rows 1–13.

    Rates are dated register values. Self SSC is a breakdown of expenses,
    never a second deduction. Payments may produce a negative balance.
    """
    import frappe
    from frappe.utils import cint, flt
    from beeone_app.company.tax_parameters import tax_parameter

    filters = frappe._dict(filters or {})
    if not filters.organization:
        return get_columns(), []
    frappe.get_doc("Organization", filters.organization).check_permission("read")
    year = cint(filters.year or frappe.utils.nowdate()[:4])
    if year < 2000 or year > 9998:
        frappe.throw(frappe._("Invalid reporting period"))
    start, end = f"{year}-01-01", f"{year}-12-31"
    entries = frappe.get_list("Tax Book Entry", filters={
        "organization": filters.organization, "entry_date": ["between", [start, end]],
        "entry_kind": ["in", ["income", "expense"]],
    }, fields=["entry_kind", "amount", "proof_document"], limit_page_length=0)
    income = flt(sum(flt(r.amount) for r in entries if r.entry_kind == "income"), 2)
    expenses = flt(sum(flt(r.amount) for r in entries
                       if r.entry_kind == "expense" and r.proof_document), 2)
    payments = frappe.get_list("Budget Settlement", filters={
        "organization": filters.organization, "posting_date": ["between", [start, end]],
    }, fields=["charge_kind", "paid"], limit_page_length=0)
    paid = {kind: flt(sum(flt(r.paid) for r in payments if r.charge_kind == kind), 2)
            for kind in ("ssc_self", "pit", "military_levy")}
    rates = {key: tax_parameter(key, filters.organization, end)
             for key in ("pit_rate", "military_levy_rate")}
    if any(value is None for value in rates.values()):
        frappe.throw(frappe._("Tax parameters are not configured"))
    net = max(income - expenses, 0)
    pit = flt(net * flt(rates["pit_rate"]) / 100, 2)
    military = flt(net * flt(rates["military_levy_rate"]) / 100, 2)
    # Manual other-income rows retain their documented tax amounts. They are
    # read from the persisted return, never from untrusted report filters.
    # Property appendices have their own section; do not reuse profit-loss codes.
    reports = frappe.get_list("Regulated Report", filters={
        "organization": filters.organization, "report_kind": "property_income_return",
        "year": year, "docstatus": ["!=", 2], "status": ["not in", ["outdated", "rejected"]],
        "report_type": filters.report_type or "original",
    }, pluck="name", order_by="creation desc", limit_page_length=1)
    other_income = 0.0
    if reports:
        for row in frappe.get_doc("Regulated Report", reports[0]).rows:
            if row.section != "other_income" or not row.is_manual:
                continue
            if flt(row.value) and not (row.source or "").strip():
                frappe.throw(frappe._("Manual row {0} requires a documented source").format(row.row_code))
            if row.row_code == "income":
                other_income += flt(row.value)
            elif row.row_code == "pit":
                pit += flt(row.value)
            elif row.row_code == "military_levy":
                military += flt(row.value)
    values = [income, expenses, paid["ssc_self"], net, rates["pit_rate"], pit,
              rates["military_levy_rate"], military, paid["pit"], pit - paid["pit"],
              military - paid["military_levy"], other_income, max(expenses - income, 0)]
    titles = ["Дохід від підприємницької діяльності", "Документально підтверджені витрати",
              "З них ЄСВ за себе", "Чистий оподатковуваний дохід", "Ставка ПДФО, %", "Сума ПДФО",
              "Ставка ВЗ, %", "Сума ВЗ", "Сплачено авансових внесків ПДФО",
              "ПДФО до доплати / зменшення", "ВЗ до доплати / зменшення", "Інші доходи",
              "Збиток (довідково, без перенесення)"]
    rows = [dict(line=str(i), indicator=title, value=flt(value, 2),
                 amount=flt(value, 2), source="Книга обліку / розрахунки з бюджетом")
            for i, (title, value) in enumerate(zip(titles, values), 1)]
    from beeone_app.ledger.report import structure

    return structure.stacked(REPORT, get_columns(), rows, get_report_structure(filters))
