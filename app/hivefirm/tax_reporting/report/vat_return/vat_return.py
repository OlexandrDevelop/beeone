"""VAT Return report: structure (ZVT-010) and formulas of sections I-III (ZVT-024).

The `vat_return` view of Regulated Report per docs/звітність/декларація-пдв.md.
Lines 1-21 are summed from the VAT Liabilities and VAT Credit registers by
`tax_period`; control ratios (VAT-1..VAT-7), appendices D1/D5, official XML and
submission belong to other tasks. Line numbers are internal; the mapping to the
official form and the form code/XSD version come from the XML schema registry
(docs/звітність/xml-формати.md), never from this module.
"""

from copy import deepcopy
from datetime import date

import frappe
from frappe import _
from frappe.utils import flt

REPORT_KIND = "vat_return"
REGULATED_DOCTYPE = "Regulated Report"
SCHEMA_REGISTRY = "XML Schema Registry"

PERIODICITIES = "month\nquarter"
REPORT_TYPES = "original\nnew_original\ncorrecting"

VARIANTS = [
    {"id": "with_appendices", "label": "Declaration with appendices"},
    {"id": "sections_only", "label": "Sections I-III only"},
    {"id": "previous_period_comparison", "label": "Comparison with previous period"},
]
VARIANT_OPTIONS = "\n".join(v["id"] for v in VARIANTS)

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "periodicity", "label": "Periodicity", "fieldtype": "Select",
     "options": PERIODICITIES, "default": "month", "reqd": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "period_number", "label": "Period Number", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "report_type", "label": "Report Type", "fieldtype": "Select",
     "options": REPORT_TYPES, "default": "original", "reqd": 1},
    {"fieldname": "include_unregistered", "label": "Include Unregistered Tax Invoices",
     "fieldtype": "Check", "default": 0},
    {"fieldname": "variant", "label": "Variant", "fieldtype": "Select",
     "options": VARIANT_OPTIONS, "default": "with_appendices"},
]

COLUMNS = [
    {"fieldname": "section", "label": "Section", "fieldtype": "Data", "width": 120},
    {"fieldname": "line", "label": "Line", "fieldtype": "Data", "width": 80},
    {"fieldname": "indicator", "label": "Indicator", "fieldtype": "Data", "width": 320},
    {"fieldname": "base", "label": "Base", "fieldtype": "Currency", "width": 140},
    {"fieldname": "vat_amount", "label": "VAT Amount", "fieldtype": "Currency", "width": 140},
]

# Empty section templates; rows are filled by the calculation tasks.
SECTIONS = [
    {"id": "I", "label": "Section I. Tax liabilities", "rows": []},
    {"id": "II", "label": "Section II. Tax credit", "rows": []},
    {"id": "III", "label": "Section III. Total", "rows": []},
]
APPENDICES = [
    {"id": "D1", "label": "Appendix D1. Breakdown by counterparties", "rows": []},
    {"id": "D5", "label": "Appendix D5. Adjustments", "rows": []},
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


def get_templates(variant="with_appendices"):
    """Return empty section templates; appendices only for the full variant."""
    templates = deepcopy(SECTIONS)
    if variant == "with_appendices":
        templates += deepcopy(APPENDICES)
    return templates


# --- ZVT-024: formulas of sections I-III -------------------------------------------------------------------

PRECISION = 2  # kopecks, no rounding to whole hryvnias (docs: «Показники форми»)
RATE_SYSTEM = "simplified_3"  # single tax group 3: the only quarterly payers
MANUAL_ROWS = ("15", "21")  # lines entered by hand in the Regulated Report
UNUSABLE_STATUSES = ("outdated", "rejected")

# standard rate (percent) -> (base line, VAT line)
RATE_LINES = {20: ("1", "6.1"), 14: ("3.14", "6.14"), 7: ("3.7", "6.7")}
NOT_TAXED_LINES = {"exempt": "4", "not_object": "5"}
ZERO_CLASSES = ("zero_export", "zero_other")

LINE_TITLES = {
    "1": "Supplies at 20 %, base",
    "2": "Supplies at 0 %, base",
    "3": "Supplies at other rates, base",
    "3.7": "Supplies at 7 %, base",
    "3.14": "Supplies at 14 %, base",
    "4": "Exempt supplies, base",
    "5": "Supplies outside the scope, base",
    "6.1": "VAT at 20 %",
    "6.7": "VAT at 7 %",
    "6.14": "VAT at 14 %",
    "10.1": "Total tax liabilities",
    "13": "Tax credit by registered tax invoices",
    "15": "Credit adjustment by apportionment (art. 198/199)",
    "16": "Total tax credit",
    "17": "VAT payable",
    "18": "Negative value (refund / carry-forward)",
    "19": "Negative value of the previous period",
    "20": "Payable after the previous-period balance",
    "21": "Claimed for refund / carry-forward",
}

SECTION_LINES = (
    ("I", ("1", "2", "3", "3.7", "3.14", "4", "5", "6.1", "6.7", "6.14", "10.1")),
    ("II", ("13", "15", "16")),
    ("III", ("17", "18", "19", "20", "21")),
)


def _money(value):
    return flt(value, PRECISION)


def get_period(filters):
    """Exact (date_from, date_to) of the period by periodicity, year and number."""
    year = int(filters.get("year") or 0)
    number = int(filters.get("period_number") or 0)
    periodicity = filters.get("periodicity") or "month"
    if periodicity == "quarter":
        if not 1 <= number <= 4:
            frappe.throw(_("Quarter number must be 1-4"))
        first_month, last_month = 3 * number - 2, 3 * number
    elif periodicity == "month":
        if not 1 <= number <= 12:
            frappe.throw(_("Month number must be 1-12"))
        first_month = last_month = number
    else:
        frappe.throw(_("Unknown periodicity {0}").format(periodicity))
    next_month = date(year + (last_month == 12), last_month % 12 + 1, 1)
    return date(year, first_month, 1), date.fromordinal(next_month.toordinal() - 1)


def check_organization(organization, periodicity, date_to):
    """Organization must be a VAT payer on period_to; «Квартал» only for single tax group 3."""
    from hivefirm.company import policy

    found = policy.policy_on_date(organization, date_to)
    if not (found and found.get("vat_payer")):
        frappe.throw(_("Organization {0} is not a VAT payer on {1}").format(organization, date_to))
    if periodicity == "quarter" and found.get("tax_system") != RATE_SYSTEM:
        frappe.throw(_("Quarterly VAT return is available only to single tax group 3 payers"))


def _previous_period(filters):
    year, number = int(filters["year"]), int(filters["period_number"])
    last = 4 if filters.get("periodicity") == "quarter" else 12
    return (year - 1, last) if number == 1 else (year, number - 1)


def _rate_percent(rate_name, cache):
    if rate_name not in cache:
        cache[rate_name] = flt(frappe.db.get_value("VAT Rate", rate_name, "rate"))
    return cache[rate_name]


def _liabilities(organization, date_from, date_to):
    rows = frappe.get_all(
        "VAT Liabilities",
        filters={"organization": organization, "tax_period": ["between", [date_from, date_to]]},
        fields=["vat_rate", "operation_class", "tax_document_type", "base", "vat_amount", "registered"],
        limit_page_length=0,
    )
    rates = {}
    totals = {}

    def add(line, key, value):
        entry = totals.setdefault(line, {"base": 0.0, "vat_amount": 0.0})
        entry[key] += flt(value)

    for row in rows:
        # An unregistered tax invoice stays in section I (art. 187, 192); a decrease by an
        # adjustment counts only when the adjustment is registered.
        if (
            row.tax_document_type == "Tax Invoice Adjustment"
            and not row.registered
            and (flt(row.base) < 0 or flt(row.vat_amount) < 0)
        ):
            continue
        klass = row.operation_class
        if klass in NOT_TAXED_LINES:
            add(NOT_TAXED_LINES[klass], "base", row.base)
            continue
        percent = _rate_percent(row.vat_rate, rates) if row.vat_rate else 0
        if klass in ZERO_CLASSES or percent == 0:
            add("2", "base", row.base)
            add("6.0", "vat_amount", row.vat_amount)
            continue
        lines = RATE_LINES.get(int(percent))
        if not lines:
            frappe.throw(_("VAT rate {0} % has no line in the VAT return").format(percent))
        add(lines[0], "base", row.base)
        add(lines[1], "vat_amount", row.vat_amount)
    return totals


def _credit(organization, date_from, date_to):
    """Σ credit_vat of registered tax invoices: «Повний» + «Пропорційно» share."""
    rows = frappe.get_all(
        "VAT Credit",
        filters={
            "organization": organization,
            "tax_period": ["between", [date_from, date_to]],
            "credit_kind": ["in", ["full", "pro_rata"]],
            "erpn_reg_number": ["not in", ["", None]],
        },
        fields=["credit_vat"],
        limit_page_length=0,
    )
    return sum(flt(r.credit_vat) for r in rows)


def _manual_rows(filters):
    """Manual lines 15 / 21 of the current Regulated Report; a line counts only with a documented source."""
    reports = frappe.get_all(
        "Regulated Report",
        filters={
            "organization": filters["organization"],
            "report_kind": REPORT_KIND,
            "year": int(filters["year"]),
            "period_number": int(filters["period_number"]),
            "periodicity": filters.get("periodicity") or "month",
            "report_type": filters.get("report_type") or "original",
            "status": ["not in", list(UNUSABLE_STATUSES)],
        },
        fields=["name"],
        order_by="creation desc",
        limit=1,
    )
    if not reports:
        return {}
    rows = frappe.get_all(
        "Regulated Report Row",
        filters={"parent": reports[0].name, "parenttype": "Regulated Report",
                 "row_code": ["in", list(MANUAL_ROWS)], "is_manual": 1},
        fields=["row_code", "value", "source"],
    )
    return {r.row_code: _money(r.value) for r in rows if (r.source or "").strip()}


def _previous_negative(filters):
    """Line 18 of the previous period's declaration, only when that declaration is «Прийнято» (art. 200.1)."""
    year, number = _previous_period(filters)
    reports = frappe.get_all(
        "Regulated Report",
        filters={"organization": filters["organization"], "report_kind": REPORT_KIND, "year": year,
                 "period_number": number, "periodicity": filters.get("periodicity") or "month",
                 "status": "accepted"},
        fields=["name"],
        order_by="creation desc",
        limit=1,
    )
    if not reports:
        return 0.0
    rows = frappe.get_all(
        "Regulated Report Row",
        filters={"parent": reports[0].name, "parenttype": "Regulated Report", "row_code": "18"},
        fields=["value"],
        limit=1,
    )
    return _money(rows[0].value) if rows else 0.0


def calculate(filters):
    """Internal lines 1-21 as {line: {"base": .., "vat_amount": ..}} for the organization and period."""
    filters = frappe._dict(filters)
    if not filters.get("organization"):
        frappe.throw(_("Organization is required"))
    date_from, date_to = get_period(filters)
    check_organization(filters.organization, filters.get("periodicity") or "month", date_to)

    totals = _liabilities(filters.organization, date_from, date_to)
    manual = _manual_rows(filters)
    lines = {}

    def put(line, base=None, vat=None):
        lines[line] = {"base": None if base is None else _money(base),
                       "vat_amount": None if vat is None else _money(vat)}

    def get(line, key):
        return totals.get(line, {}).get(key, 0.0)

    put("1", base=get("1", "base"))
    put("2", base=get("2", "base"))
    put("3", base=get("3.7", "base") + get("3.14", "base"))
    put("3.7", base=get("3.7", "base"))
    put("3.14", base=get("3.14", "base"))
    put("4", base=get("4", "base"))
    put("5", base=get("5", "base"))
    put("6.1", vat=get("6.1", "vat_amount"))
    put("6.7", vat=get("6.7", "vat_amount"))
    put("6.14", vat=get("6.14", "vat_amount"))
    liabilities = _money(sum(v["vat_amount"] for v in totals.values()))
    put("10.1", vat=liabilities)

    credit = _money(_credit(filters.organization, date_from, date_to))
    adjustment = manual.get("15", 0.0)
    total_credit = _money(credit + adjustment)
    put("13", vat=credit)
    put("15", vat=adjustment)
    put("16", vat=total_credit)

    payable = max(_money(liabilities - total_credit), 0.0)
    negative = max(_money(total_credit - liabilities), 0.0)
    previous = _previous_negative(filters)
    put("17", vat=payable)
    put("18", vat=negative)
    put("19", vat=previous)
    put("20", vat=max(_money(payable - previous), 0.0))
    put("21", vat=manual.get("21", 0.0))
    return lines


def execute(filters=None):
    """Script Report entry: section I-III rows with the internal line values."""
    filters = frappe._dict(filters or {})
    lines = calculate(filters)
    section_labels = {s["id"]: s["label"] for s in SECTIONS}
    data = []
    for section, codes in SECTION_LINES:
        data.append({"section": section_labels[section], "line": "", "indicator": "", "indent": 0})
        for code in codes:
            data.append({
                "section": section,
                "line": code,
                "indicator": _(LINE_TITLES[code]),
                "base": lines[code]["base"],
                "vat_amount": lines[code]["vat_amount"],
                "indent": 1,
            })
    return get_columns(), data
