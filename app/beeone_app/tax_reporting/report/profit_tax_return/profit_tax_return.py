"""Internal profit-return preview from the ledger and documented manual rows.

Source: docs/звітність/декларація-прибуток.md, including the T-2513 loss decision.
Official XML mapping and submission are separate from the internal line codes.
"""

from copy import deepcopy
from datetime import date

import frappe
from frappe.utils import add_days, cint, flt

from beeone_app.ledger.report import structure

REPORT_KIND = "profit_return"
REGULATED_DOCTYPE = "Regulated Report"

PERIODICITIES = "quarter\nhalf_year\nnine_months\nyear"

VARIANTS = [
    {"id": "declaration", "label": "Declaration"},
    {"id": "tax_differences_calculation", "label": "Tax differences calculation"},
]
VARIANT_OPTIONS = "\n".join(v["id"] for v in VARIANTS)

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "periodicity", "label": "Periodicity", "fieldtype": "Select",
     "options": PERIODICITIES, "default": "quarter", "reqd": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "period_number", "label": "Period Number", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "cumulative", "label": "Cumulative Total", "fieldtype": "Check",
     "default": 1, "reqd": 1},
    {"fieldname": "manual_differences", "label": "Manual Tax Differences",
     "fieldtype": "Check", "default": 1},
    {"fieldname": "variant", "label": "Variant", "fieldtype": "Select",
     "options": VARIANT_OPTIONS, "default": "declaration"},
]

COLUMNS = [
    {"fieldname": "section", "label": "Section", "fieldtype": "Data", "width": 160},
    {"fieldname": "line", "label": "Line", "fieldtype": "Data", "width": 80},
    {"fieldname": "indicator", "label": "Indicator", "fieldtype": "Data", "width": 360},
    {"fieldname": "amount", "label": "Amount", "fieldtype": "Currency", "width": 150},
]

# Groups in the order of the form: income, expenses, financial result,
# adjustments, taxable object, tax. Rows are filled by the calculation tasks.
SECTIONS = [
    {"id": "income", "label": "Income", "rows": []},
    {"id": "expenses", "label": "Expenses", "rows": []},
    {"id": "financial_result", "label": "Financial result", "rows": []},
    {"id": "adjustments", "label": "Adjustments", "rows": []},
    {"id": "taxable_object", "label": "Taxable object", "rows": []},
    {"id": "tax", "label": "Tax", "rows": []},
]
APPENDICES = [
    {"id": "differences", "label": "Tax differences", "rows": []},
    {"id": "depreciation", "label": "Depreciation", "rows": []},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def get_variants():
    """Return the display variants of the report."""
    return deepcopy(VARIANTS)


def get_templates(variant="declaration"):
    """Return empty group templates; appendices only for the declaration."""
    templates = deepcopy(SECTIONS)
    if variant == "declaration":
        templates += deepcopy(APPENDICES)
    return templates


# Internal row codes, deliberately independent of the official XML mapping.
LINE_TITLES = (
    "Дохід від реалізації", "Інші операційні доходи", "Фінансові та інші доходи", "Усього доходів",
    "Собівартість реалізації", "Адміністративні, збутові та інші операційні витрати",
    "Фінансові та інші витрати", "Усього витрат", "Фінансовий результат до оподаткування",
    "Коригування збільшення", "Коригування зменшення", "Об'єкт оподаткування", "Податок за ставкою",
    "Звільнення і пільги", "Податок до сплати наростаючим підсумком", "Сплачено у попередніх періодах",
    "До сплати / зменшення", "Збиток минулих років",
)
MANUAL_CODES = ("10", "11", "14", "18", "loss_used")


def period(filters):
    year = cint(filters.get("year"))
    number = cint(filters.get("period_number")) or 1
    periodicity = filters.get("periodicity") or "quarter"
    length = {"quarter": 3, "half_year": 6, "nine_months": 9, "year": 12}.get(periodicity)
    if not length or year < 2000 or number < 1 or number * length > 12:
        frappe.throw(frappe._("Invalid reporting period"))
    last = number * length
    end = add_days(date(year + (last == 12), last % 12 + 1, 1), -1)
    current_start = date(year, last - length + 1, 1)
    start = date(year, 1, 1) if cint(filters.get("cumulative", 1)) else current_start
    return start, end, current_start


def form_values(account_values, manual, rate, paid=0):
    """Pure arithmetic of docs «Показники форми»; loss_used is a breakdown of 11.

    No automatic VPP classification or legal-limit calculation is inferred from
    revenue. The manual source must document the permitted used loss for the period.
    """
    values = {str(i).zfill(2): 0.0 for i in range(1, 19)}
    values.update({key: flt(value, 2) for key, value in account_values.items()})
    values.update({code: flt(manual.get(code), 2) for code in ("10", "11", "14", "18")})
    used = flt(manual.get("loss_used"), 2)
    if any(values[code] < 0 for code in ("10", "11", "14", "18")) or used < 0:
        frappe.throw(frappe._("Manual amounts must not be negative"))
    if used > values["18"] or used > values["11"]:
        frappe.throw(frappe._("Used loss must not exceed the carried loss or line 11"))
    values["04"] = sum(values[k] for k in ("01", "02", "03"))
    values["08"] = sum(values[k] for k in ("05", "06", "07"))
    values["09"] = values["04"] - values["08"]
    values["12"] = values["09"] + values["10"] - values["11"]
    values["13"] = flt(max(values["12"], 0) * rate / 100, 2)
    values["15"] = values["13"] - values["14"]
    values["16"] = flt(paid, 2)
    values["17"] = values["15"] - values["16"]
    # Inclusion in a return and extinguishment are different: only the part
    # that offsets a positive object consumes the carried stock (140.4.4).
    extinguished = min(used, max(values["12"] + used, 0))
    return {key: flt(value, 2) for key, value in values.items()}, flt(values["18"] - extinguished, 2)


def _manual(filters):
    names = frappe.get_list("Regulated Report", filters={
        "organization": filters.organization, "report_kind": REPORT_KIND,
        "year": cint(filters.year), "period_number": cint(filters.period_number) or 1,
        "periodicity": filters.get("periodicity") or "quarter",
        "report_type": filters.get("report_type") or "original",
        "status": ["not in", ["rejected", "outdated"]],
        "docstatus": ["!=", 2],
    }, pluck="name", order_by="creation desc", limit_page_length=1)
    if not names:
        return {}
    doc = frappe.get_doc("Regulated Report", names[0])
    result = {}
    for row in doc.rows:
        if row.row_code not in MANUAL_CODES or not row.is_manual:
            continue
        if row.row_code in result:
            frappe.throw(frappe._("Duplicate manual row {0}").format(row.row_code))
        if flt(row.value) and not (row.source or "").strip():
            frappe.throw(frappe._("Manual row {0} requires a documented source").format(row.row_code))
        result[row.row_code] = row.value
    if result.get("18") and "loss_used" not in result:
        frappe.throw(frappe._("Specify the used loss breakdown, including zero"))
    return result


def calculate(filters):
    from beeone_app.company.policy import policy_on_date
    from beeone_app.company.tax_parameters import tax_parameter
    from beeone_app.ledger.policy import ledger_enabled_on
    from beeone_app.ledger.report.income_statement_f2.formulas import evaluate

    filters = frappe._dict(filters or {})
    start, end, current_start = period(filters)
    if not filters.get("organization"):
        frappe.throw(frappe._("Organization is required"))
    frappe.get_doc("Organization", filters.organization).check_permission("read")
    policy = policy_on_date(filters.organization, end)
    legal = frappe.db.get_value("Organization", filters.organization, "legal_entity_kind") == "legal_entity"
    if not legal or not policy or policy.tax_system != "general" or not ledger_enabled_on(filters.organization, end):
        frappe.throw(frappe._("Для ТОВ потрібен регламентований бухоблік"))
    formulas = [
        {"code": code, "formula": formula} for code, formula in (
            ("01", "ЧК(70)"), ("02", "ЧК(71)"), ("03", "ЧК(73) + ЧК(74)"),
            ("05", "ЧД(90)"), ("06", "ЧД(92) + ЧД(93) + ЧД(94)"), ("07", "ЧД(95) + ЧД(97)"))
    ]
    accounts = evaluate(formulas, filters.organization, start, end)
    rate = tax_parameter("profit_tax_rate", filters.organization, end)
    if rate is None:
        frappe.throw(frappe._("Profit tax rate is not configured for the reporting period"))
    payments = frappe.get_list("Budget Settlement", filters={
        "organization": filters.organization, "charge_kind": "income_tax",
        "tax_period": ["between", [date(end.year, 1, 1), add_days(current_start, -1)]],
        "posting_date": ["<=", end],
    }, fields=["paid"], limit_page_length=0) if current_start.month > 1 else []
    return form_values(accounts, _manual(filters), flt(rate), sum(flt(row.paid) for row in payments))


REPORT = "Profit Tax Return"


def get_report_structure(filters=None):
    """The tab «Структура» of the declaration: the lines as the blank has them (the only level is the line of the
    form); no resources (one amount a line)."""
    return structure.form_structure()


def execute(filters=None):
    filters = frappe._dict(filters or {})
    values, remaining = calculate(filters)
    codes = ("10", "11", "18") if filters.get("variant") == "tax_differences_calculation" else values
    rows = [{"line": code, "indicator": LINE_TITLES[int(code) - 1], "amount": values[code],
             "section": "adjustments" if code in ("10", "11", "18") else "declaration",
             "loss_remaining": remaining if code == "18" else None} for code in codes]
    return structure.stacked(REPORT, get_columns(), rows, get_report_structure(filters))
