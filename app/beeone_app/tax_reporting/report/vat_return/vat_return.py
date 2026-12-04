"""VAT Return report: structure (ZVT-010) and formulas of sections I-III (ZVT-024).

The `vat_return` view of Regulated Report per docs/звітність/декларація-пдв.md.
Lines 1-21 are summed from the VAT Liabilities and VAT Credit registers by
`tax_period`; control ratios VAT-1..VAT-7 (ZVT-025) are `run_controls`; appendices D1/D5
are built by `build_appendices` (ZVT-026); the XML package is `integrations/vat_package.py`; signing and
submission belong to other tasks. Line numbers are internal; the mapping to the
official form and the form code/XSD version come from the XML schema registry
(docs/звітність/xml-формати.md), never from this module.
"""

from copy import deepcopy
import json
import re
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, today

from beeone_app.ledger.report import structure

REPORT = "VAT Return"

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
    "16.1": "Total tax credit with the negative value of the previous period",
    "18": "Negative value (refund / carry-forward)",
    "19": "Negative value of the previous period",
    "20": "Payable after the previous-period balance",
    "21": "Claimed for refund / carry-forward",
    "22": "Negative value carried to the next period",
}

SECTION_LINES = (
    ("I", ("1", "2", "3", "3.7", "3.14", "4", "5", "6.1", "6.7", "6.14", "10.1")),
    ("II", ("13", "15", "16", "19", "16.1")),
    ("III", ("17", "18", "20", "21", "22")),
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
    from beeone_app.company import policy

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
            "erpn_reg_number": ["!=", ""],
        },
        fields=["credit_vat"],
        limit_page_length=0,
    )
    return sum(flt(r.credit_vat) for r in rows)


def _current_report(filters):
    """Name of the newest usable Regulated Report of the filters' period and type, or None."""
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
    return reports[0].name if reports else None


def _manual_rows(filters):
    """Manual lines 15 / 21 of the current Regulated Report; a line counts only with a documented source."""
    name = _current_report(filters)
    reports = [frappe._dict(name=name)] if name else []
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
    """The negative value carried from the previous period's declaration (line 22; line 18 of a declaration filled
    before the line existed), only when that declaration is «Прийнято» (art. 200.1); the declarations filed from 1С
    are «Прийнято» too (migration.utp.vat_returns)."""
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
    rows = {r.row_code: r.value for r in frappe.get_all(
        "Regulated Report Row",
        filters={"parent": reports[0].name, "parenttype": "Regulated Report", "row_code": ["in", ["18", "22"]]},
        fields=["row_code", "value"],
    )}
    return _money(rows.get("22", rows.get("18")) or 0)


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
    # the totals of the settlement with the budget are whole hryvnias, as the user's declarations filed from 1С
    # (base and VAT of a rate keep the kopecks)
    liabilities = _uah(sum(v["vat_amount"] for v in totals.values()))
    put("10.1", vat=liabilities)
    lines["10.1"]["exact"] = _money(sum(v["vat_amount"] for v in totals.values()))  # VAT-1 compares the kopecks

    credit = _money(_credit(filters.organization, date_from, date_to))
    adjustment = manual.get("15", 0.0)
    total_credit = _money(credit + adjustment)
    put("13", vat=credit)
    put("15", vat=adjustment)
    put("16", vat=total_credit)

    # the negative value of the previous period joins the credit; what is left of it is carried further (1С: lines
    # 16, 17, 18 / 19, 21 of the form) instead of being lost when it is larger than the tax to pay
    previous = _uah(_previous_negative(filters))
    credit_all = _uah(total_credit + previous)
    payable = max(liabilities - credit_all, 0.0)
    negative = max(credit_all - liabilities, 0.0)
    refund = _money(manual.get("21", 0.0))
    put("19", vat=previous)
    put("16.1", vat=credit_all)
    put("17", vat=payable)
    put("18", vat=negative)
    put("20", vat=payable)
    put("21", vat=refund)
    put("22", vat=max(_money(negative - refund), 0.0))
    return lines


def _uah(value):
    """Whole hryvnias, half up."""
    from decimal import ROUND_HALF_UP, Decimal

    return float(Decimal(str(flt(value))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def get_report_structure(filters=None):
    """The tab «Структура» of the declaration: sections I-III and their lines as the blank has them (the only level is
    the line of the form); the resource is the base over the VAT."""
    return structure.form_structure([("amount", "Amount", (("base", "Base"), ("vat_amount", "VAT Amount")))])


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
    return structure.stacked(REPORT, get_columns(), data, get_report_structure(filters))


# --- ZVT-025: control ratios VAT-1..VAT-7 --------------------------------------------------------------------

ERROR, WARNING, PASSED = "Помилка", "Попередження", "Пройдено"  # Regulated Report Check.result
LEDGER_TOLERANCE = 1.0  # VAT-5: allowed |ledger turnover - register| in hryvnias (rounding of documents)
TIN_PATTERN = re.compile(r"^\d{9,12}$")
DEFAULT_PREVIEW = "sections_only"

CHECK_TEXTS = {
    "VAT-1": "The sum of appendix D1 by liabilities equals line 10.1",
    "VAT-2": "The sum of appendix D1 by credit equals line 16",
    "VAT-3": "No appendix row without a TIN",
    "VAT-4": "Lines 17 and 18 are not both non-zero",
    "VAT-5": "Turnovers of accounts 643 and 644 equal the registers for the period",
    "VAT-6": "Tax invoices of the period are registered by the deadline",
    "VAT-7": "The period does not overlap another return",
    "IDENTITY": "Line 17 - line 18 = line 10.1 - line 16.1",
    "QUARTER": "The sum of three months by the register equals the quarter result",
    "MANUAL": "Manual adjustments (lines 15, 21) have a documented source",
}
CHECK_LEVEL = {"VAT-5": WARNING, "VAT-6": WARNING, "MANUAL": WARNING}


def _check(code, problems, level=None):
    """One Regulated Report Check row; `problems` is a list of (message, row_ref)."""
    level = level or CHECK_LEVEL.get(code, ERROR)
    if not problems:
        return {"check_code": code, "check_text": _(CHECK_TEXTS[code]), "result": PASSED, "message": "",
                "row_ref": ""}
    return {"check_code": code, "check_text": _(CHECK_TEXTS[code]), "result": level,
            "message": "; ".join(m for m, _r in problems)[:500], "row_ref": problems[0][1] or ""}


def _appendix_rows(report):
    """Rows of appendices D1/D5 of the report as dicts: row data (JSON) + appendix, line, source document.

    Row data keys: `section` («supply» / «purchase»), `tin`, `non_payer` (flag), `vat` (signed liability or
    credit VAT of the row)."""
    rows = frappe.get_all(
        "Regulated Report Appendix Row",
        filters={"parent": report, "parenttype": "Regulated Report", "appendix_code": ["in", ["D1", "D5"]]},
        fields=["appendix_code", "line_no", "data", "source_document_type", "source_document"],
        order_by="appendix_code, line_no",
        limit_page_length=0,
    )
    result = []
    for row in rows:
        try:
            data = json.loads(row.data or "{}")
        except ValueError:
            data = {}
        data = data if isinstance(data, dict) else {}
        data.update(appendix_code=row.appendix_code, line_no=row.line_no,
                    source=row.source_document or "", source_type=row.source_document_type or "")
        result.append(data)
    return result


def _row_ref(row):
    return "{}/{}".format(row["appendix_code"], row["line_no"])


def _appendix_checks(lines, rows):
    """VAT-1 (liabilities of D1 = 10.1), VAT-2 (credit of D1 = 16), VAT-3 (TIN of every appendix row)."""
    supply = _money(sum(flt(r.get("vat")) for r in rows
                        if r["appendix_code"] == "D1" and r.get("section") == "supply"))
    purchase = _money(sum(flt(r.get("vat")) for r in rows
                          if r["appendix_code"] == "D1" and r.get("section") == "purchase"))
    liabilities, credit = lines["10.1"].get("exact", lines["10.1"]["vat_amount"]), lines["16"]["vat_amount"]
    vat1 = [(_("Appendix D1 liabilities {0} differ from line 10.1 {1}").format(supply, liabilities), "10.1")] \
        if supply != liabilities else []
    vat2 = [(_("Appendix D1 credit {0} differs from line 16 {1}").format(purchase, credit), "16")] \
        if purchase != credit else []
    vat3 = []
    for row in rows:
        tin = str(row.get("tin") or "").strip()
        if row.get("non_payer") or TIN_PATTERN.match(tin):
            continue
        origin = " ({} {})".format(row["source_type"], row["source"]) if row["source"] else ""
        vat3.append((_("For appendix {0} specify the TIN of the counterparty in the document {1}").format(
            row["appendix_code"], row["source"] or "#{}".format(row["line_no"])) + origin, _row_ref(row)))
    return [_check("VAT-1", vat1), _check("VAT-2", vat2), _check("VAT-3", vat3)]


def _identity_checks(lines):
    """VAT-4 (17 and 18 exclusive) and the identity 17 - 18 = 10.1 - 16."""
    v = {k: lines[k]["vat_amount"] for k in ("10.1", "16.1", "17", "18")}
    vat4 = [(_("Lines 17 ({0}) and 18 ({1}) are both non-zero").format(v["17"], v["18"]), "17")] \
        if v["17"] and v["18"] else []
    identity = []
    if _money(v["17"] - v["18"]) != _money(v["10.1"] - v["16.1"]):
        identity = [(_("Line 17 - line 18 = {0}, line 10.1 - line 16 = {1}").format(
            _money(v["17"] - v["18"]), _money(v["10.1"] - v["16.1"])), "17")]
    return [_check("VAT-4", vat4), _check("IDENTITY", identity)]


def _quarter_check(filters, lines, date_from):
    """For a quarterly return the sum of the three months by the register equals line 10.1."""
    if (filters.get("periodicity") or "month") != "quarter":
        return []
    total = 0.0
    for offset in range(3):
        month_start = date(date_from.year, date_from.month + offset, 1)
        next_start = date(month_start.year + (month_start.month == 12), month_start.month % 12 + 1, 1)
        month = _liabilities(filters["organization"], month_start, add_days(next_start, -1))
        total += sum(v["vat_amount"] for v in month.values())
    diff = [(_("Sum of three months {0} differs from line 10.1 {1}").format(
        _money(total), lines["10.1"]["vat_amount"]), "10.1")] if _money(total) != lines["10.1"]["vat_amount"] else []
    return [_check("QUARTER", diff)]


def _ledger_check(organization, date_from, date_to):
    """VAT-5 (warning): credit turnover of 643 and debit turnover of 644 against the registers; legal entities only.

    The ledger and the registers are only read; a difference never changes a form line."""
    from beeone_app.ledger import queries

    if frappe.db.get_value("Organization", organization, "legal_entity_kind") != "legal_entity":
        return []
    period = ["between", [date_from, date_to]]
    liabilities = sum(flt(r.vat_amount) for r in frappe.get_all(
        "VAT Liabilities", filters={"organization": organization, "tax_period": period},
        fields=["vat_amount"], limit_page_length=0))
    credit = sum(flt(r.credit_vat) for r in frappe.get_all(
        "VAT Credit", filters={"organization": organization, "tax_period": period},
        fields=["credit_vat"], limit_page_length=0))
    cr_643 = sum(flt(r["credit"]) for r in queries.turnover(organization, ["643"], date_from, date_to))
    dr_644 = sum(flt(r["debit"]) for r in queries.turnover(organization, ["644"], date_from, date_to))
    problems = []
    if abs(cr_643 - liabilities) > LEDGER_TOLERANCE:
        problems.append((_("Account 643 turnover {0} differs from the liabilities register {1}").format(
            _money(cr_643), _money(liabilities)), "643"))
    if abs(dr_644 - credit) > LEDGER_TOLERANCE:
        problems.append((_("Account 644 turnover {0} differs from the credit register {1}").format(
            _money(dr_644), _money(credit)), "644"))
    return [_check("VAT-5", problems)]


def _unregistered_check(organization, date_from, date_to):
    """VAT-6 (warning): tax invoices dated in the period still «Не зареєстровано» after their deadline."""
    late = frappe.get_all(
        "Tax Invoice",
        filters={"organization": organization, "invoice_date": ["between", [date_from, date_to]],
                 "erpn_status": "not_registered", "docstatus": ["!=", 2], "deletion_mark": 0,
                 "register_deadline": ["<", getdate(today())]},
        fields=["name"],
        order_by="invoice_date, name",
        limit_page_length=0,
    )
    problems = [(_("Tax invoice {0} is not registered after the deadline").format(r.name), r.name) for r in late]
    return [_check("VAT-6", problems)]


def _overlap_check(filters, date_from, date_to, current):
    """VAT-7: the period does not overlap another return of the organization (corrections excluded)."""
    others = frappe.get_all(
        "Regulated Report",
        filters={"organization": filters["organization"], "report_kind": REPORT_KIND,
                 "report_type": ["!=", "correcting"], "status": ["not in", list(UNUSABLE_STATUSES)],
                 "period_from": ["<=", date_to], "period_to": [">=", date_from],
                 "name": ["!=", current or ""]},
        fields=["name"],
        order_by="period_from, name",
        limit_page_length=0,
    )
    problems = [(_("The period overlaps the return {0}").format(r.name), r.name) for r in others]
    return [_check("VAT-7", problems)]


def _manual_audit(report, lines):
    """Audit of the manual adjustments: every manual line (15, 21) must carry a documented source."""
    if not report:
        return []
    rows = frappe.get_all(
        "Regulated Report Row",
        filters={"parent": report, "parenttype": "Regulated Report",
                 "row_code": ["in", list(MANUAL_ROWS)], "is_manual": 1},
        fields=["row_code", "value", "source"],
    )
    problems = [(_("Manual line {0} ({1}) has no documented source and is not counted").format(
        r.row_code, _money(r.value)), r.row_code) for r in rows if flt(r.value) and not (r.source or "").strip()]
    return [_check("MANUAL", problems)]


def run_controls(filters):
    """Control ratios VAT-1..VAT-7 plus the identity, quarter and manual-adjustment audits.

    Returns Regulated Report Check rows (`check_code`, `check_text`, `result`, `message`, `row_ref`);
    «Помилка» blocks submission, «Попередження» does not. Appendix controls VAT-1..3 are skipped for the
    «Sections I-III only» preview and when the return is not stored yet."""
    filters = frappe._dict(filters)
    lines = calculate(filters)
    date_from, date_to = get_period(filters)
    report = _current_report(filters)
    checks = []
    if report and filters.get("variant") != DEFAULT_PREVIEW:
        checks += _appendix_checks(lines, _appendix_rows(report))
    checks += _identity_checks(lines)
    checks += _ledger_check(filters.organization, date_from, date_to)
    checks += _unregistered_check(filters.organization, date_from, date_to)
    checks += _overlap_check(filters, date_from, date_to, report)
    checks += _quarter_check(filters, lines, date_from)
    checks += _manual_audit(report, lines)
    return checks


def blocking_errors(checks):
    return [c for c in checks if c["result"] == ERROR]


def ensure_submittable(filters):
    """Throw when a blocking control fails: the return is not issued for submission (review print is separate)."""
    errors = blocking_errors(run_controls(filters))
    if errors:
        frappe.throw(_("The VAT return cannot be submitted: {0}").format(
            "; ".join("{} — {}".format(c["check_code"], c["message"]) for c in errors)))


# --- ZVT-026: appendices D1 / D5 ---------------------------------------------------------------------------

ADJUSTMENT_DOCTYPE = "Tax Invoice Adjustment"
MISSING_TIN_TEXT = "For appendix {0} specify the TIN of the counterparty in the document {1}"


def _counterparty_tin(counterparty, cache):
    """TIN (`itn`) of a counterparty; empty when the counterparty is absent or has none."""
    if counterparty not in cache:
        cache[counterparty] = (frappe.db.get_value("Counterparty", counterparty, "itn") or "").strip() \
            if counterparty else ""
    return cache[counterparty]


def _appendix_row(section, counterparty, tins, non_payers, **data):
    tin = _counterparty_tin(counterparty, tins)
    data.update(section=section, counterparty=counterparty or "", tin=tin,
                non_payer=1 if counterparty in non_payers else 0)
    return data


def appendix_rows(filters, non_payers=()):
    """Rows of D1 (every liability and credit line of the period by counterparty) and D5 (adjustments only).

    The same register lines as lines 10.1 / 13 of `calculate`: an unregistered decrease by an adjustment and a
    credit without a registered tax invoice are left out, so VAT-1 / VAT-2 hold. `non_payers` are the counterparties
    flagged as non-payers by the caller. Nothing is dropped: one row per register line, signed amounts.
    Returns (rows, adjustment_rows); each row has `appendix_code`, `line_no`, `source`, `source_type` and the
    data keys of `_appendix_rows` plus `counterparty`, `invoice_number`, `invoice_date`, `base`.
    """
    filters = frappe._dict(filters)
    date_from, date_to = get_period(filters)
    non_payers = set(non_payers or ())
    tins = {}
    d1, d5 = [], []

    liabilities = frappe.get_all(
        "VAT Liabilities",
        filters={"organization": filters.organization, "tax_period": ["between", [date_from, date_to]],
                 "operation_class": ["not in", list(NOT_TAXED_LINES)]},
        fields=["name", "counterparty", "tax_document_type", "tax_document", "invoice_number", "registered",
                "registered_date", "posting_date", "base", "vat_amount"],
        order_by="tax_period, counterparty, invoice_number, name",
        limit_page_length=0,
    )
    for row in liabilities:
        adjustment = row.tax_document_type == ADJUSTMENT_DOCTYPE
        if adjustment and not row.registered and (flt(row.base) < 0 or flt(row.vat_amount) < 0):
            continue
        item = _appendix_row("supply", row.counterparty, tins, non_payers, invoice_number=row.invoice_number or "",
                             invoice_date=str(row.registered_date or row.posting_date or ""),
                             base=_money(row.base), vat=_money(row.vat_amount), adjustment=int(adjustment),
                             source=row.tax_document or row.name,
                             source_type=row.tax_document_type or "VAT Liabilities")
        d1.append(item)
        if adjustment:
            d5.append(dict(item))

    credit = frappe.get_all(
        "VAT Credit",
        filters={"organization": filters.organization, "tax_period": ["between", [date_from, date_to]],
                 "credit_kind": ["in", ["full", "pro_rata"]], "erpn_reg_number": ["!=", ""]},
        fields=["name", "counterparty", "tax_document", "erpn_reg_number", "supplier_invoice_date",
                "base", "credit_vat"],
        order_by="tax_period, counterparty, erpn_reg_number, name",
        limit_page_length=0,
    )
    for row in credit:
        item = _appendix_row("purchase", row.counterparty, tins, non_payers, invoice_number=row.erpn_reg_number,
                             invoice_date=str(row.supplier_invoice_date or ""), base=_money(row.base),
                             vat=_money(row.credit_vat), adjustment=int(flt(row.credit_vat) < 0),
                             source=row.tax_document or row.name, source_type="VAT Credit")
        d1.append(item)
        if item["adjustment"]:
            d5.append(dict(item))

    for code, rows in (("D1", d1), ("D5", d5)):
        for number, item in enumerate(rows, 1):
            item.update(appendix_code=code, line_no=number)
    return d1, d5


def build_appendices(filters, non_payers=()):
    """{"D1": rows, "D5": rows} by the inclusion conditions of docs: D1 when it has rows, D5 only with adjustments.

    A row without a TIN (9-12 digits) and without the non-payer flag blocks the build."""
    d1, d5 = appendix_rows(filters, non_payers)
    for row in d1:
        if row["non_payer"] or TIN_PATTERN.match(row["tin"]):
            continue
        frappe.throw(_(MISSING_TIN_TEXT).format("D1", row["source"] or "#{}".format(row["line_no"])))
    result = {}
    if d1:
        result["D1"] = d1
    if d5:
        result["D5"] = d5
    return result
