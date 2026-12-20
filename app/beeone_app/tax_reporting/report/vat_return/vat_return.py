"""VAT Return report: structure (ZVT-010) and formulas of sections I-III (ZVT-024).

The `vat_return` view of Regulated Report per docs/звітність/декларація-пдв.md.
Lines 1-22 are summed from the VAT Liabilities and VAT Credit registers by
`tax_period`; control ratios VAT-1..VAT-10 (ZVT-025) are `run_controls`; appendix D1 (its adjustments are rows of D1)
is built by `build_appendices` (ZVT-026); the XML is `xml_forms/vat_return.py`; signing and
submission belong to other tasks. Line numbers are internal; the lines «F…» are the lines of the official form
(наказ МФУ № 21 у ред. № 400) BeeOne fills beside them, `blanks.values.VAT_FIELDS` maps both to the XSD.
"""

from copy import deepcopy
import json
import re
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, today

from beeone_app.ledger.report import structure
from beeone_app.vat import pro_rata
from beeone_app.vat.pro_rata import annual_recalculation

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
# the adjustments are rows of D1 (tables 1.2 / 2.2 of J0200526): the official Д5 (J0215726) is the pro rata share, not
# a list of adjustments, so the report has no appendix of its own named D5
APPENDICES = [
    {"id": "D1", "label": "Appendix D1. Breakdown by counterparties", "rows": []},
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
# lines entered by hand in the Regulated Report: 15 the credit adjustment, 21 the refund to the bank account (form line
# 20.2.1), F20.2.2 the refund against other payments, F20.1 the sum against the VAT debt, F19.1G3 the sum of art. 200¹.3
# (the registration sum of СЕА ПДВ on the day of filing)
REGISTRATION_SUM = "F19.1G3"
MANUAL_ROWS = ("15", "21", "F20.1", "F20.2.2", REGISTRATION_SUM)
UNUSABLE_STATUSES = ("outdated", "rejected")

# standard rate (percent) -> (base line, VAT line)
RATE_LINES = {20: ("1", "6.1"), 14: ("3.14", "6.14"), 7: ("3.7", "6.7")}
NOT_TAXED_LINES = {"exempt": "4", "not_object": "5"}
# line 5 of the form = the exempt operations (line 5.1, BeeOne «4») + the operations outside the scope of art. 196 («5») +
# the services of which the place of supply is outside the customs territory, art. 186.2 / 186.3 («5.2», T-3040)
ABROAD_LINE = "5.2"
# the sales documents (not the tax invoices: a tax invoice does not show such rows) that carry the outside-scope supplies
OUTSIDE_SCOPE_SOURCES = (("Sales Shipment", "inventory"), ("Service Act", "services"))
ZERO_CLASSES = ("zero_export", "zero_other")
# the lines of the official form (наказ МФУ № 21 у ред. № 400) that BeeOne fills beside its own numbering: «F» + the
# line of the form + the column (A the base, B the VAT); `blanks.values.VAT_FIELDS` maps them to the XSD
EXPORT_ZERO, EXPORT_EXEMPT, OTHER_ZERO = "F2.1A", "F2.2A", "F3A"
# the rate (percent) -> the form line of the credit by rate: 10.x domestic, 11.x import by a customs declaration; 4.x the
# liabilities of art. 198.5 / 199.1 that compensate the credit without the right to it
CREDIT_FORM_LINES = {"domestic": {20: "F10.1", 7: "F10.2", 14: "F10.3", 0: "F10.4"},
                     "import": {20: "F11.1", 7: "F11.2", 14: "F11.3", 0: "F11.4"}}
COMPENSATING_LINES = {20: "F4.1", 7: "F4.2", 14: "F4.3"}
# art. 199.4: the correction of the liabilities of line 4.x by the annual recalculation of the share (lines 4.1.1, 4.2.1, 4.3.1)
ANNUAL_LINES = {20: "F4.1.1", 7: "F4.2.1", 14: "F4.3.1"}
D5_CODE = "D5"
COMPENSATING_CLASS = "compensating"  # VAT Liabilities.operation_class of the invoices «на себе» (T-3030)
NON_CREDIT_REASONS = ("non_object_operations", "exempt_operations")  # the invoices of 08 / 09 replace the line 4 of a credit «none»
CREDIT_ADJUSTMENT_LINE = "F14"
D1_CREDIT_LINES = ("F10.1B", "F10.2B", "F10.3B", "F14B")  # the credit lines of the form marked «Д1»
IMPORT_KIND, ADJUSTMENT_KIND = "import", "adjustment"  # Incoming Tax Invoice.operation_kind

LINE_TITLES = {
    "1": "Supplies at 20 %, base",
    "2": "Supplies at 0 %, base",
    "3": "Supplies at other rates, base",
    "3.7": "Supplies at 7 %, base",
    "3.14": "Supplies at 14 %, base",
    "4": "Exempt supplies, base",
    "5": "Supplies outside the scope, base",
    "5.2": "Services with the place of supply outside Ukraine (art. 186.2, 186.3), base",
    "6.1": "VAT at 20 %",
    "6.7": "VAT at 7 %",
    "6.14": "VAT at 14 %",
    "F2.1A": "Export at 0 %, base (form line 2.1)",
    "F2.2A": "Exempt export, base (form line 2.2)",
    "F3A": "Other supplies at 0 %, base (form line 3)",
    "F4.1A": "Compensating liabilities art. 198.5 / 199 at 20 %, base (form line 4.1)",
    "F4.1B": "Compensating liabilities art. 198.5 / 199 at 20 %, VAT (form line 4.1)",
    "F4.2A": "Compensating liabilities art. 198.5 / 199 at 7 %, base (form line 4.2)",
    "F4.2B": "Compensating liabilities art. 198.5 / 199 at 7 %, VAT (form line 4.2)",
    "F4.3A": "Compensating liabilities art. 198.5 / 199 at 14 %, base (form line 4.3)",
    "F4.3B": "Compensating liabilities art. 198.5 / 199 at 14 %, VAT (form line 4.3)",
    "F4.1.1A": "Correction of the liabilities by the annual share, art. 199.4, at 20 %, base (form line 4.1.1)",
    "F4.1.1B": "Correction of the liabilities by the annual share, art. 199.4, at 20 %, VAT (form line 4.1.1)",
    "F4.2.1A": "Correction of the liabilities by the annual share, art. 199.4, at 7 %, base (form line 4.2.1)",
    "F4.2.1B": "Correction of the liabilities by the annual share, art. 199.4, at 7 %, VAT (form line 4.2.1)",
    "F4.3.1A": "Correction of the liabilities by the annual share, art. 199.4, at 14 %, base (form line 4.3.1)",
    "F4.3.1B": "Correction of the liabilities by the annual share, art. 199.4, at 14 %, VAT (form line 4.3.1)",
    "10.1": "Total tax liabilities",
    "F10.1A": "Purchases at 20 %, base (form line 10.1)",
    "F10.1B": "Purchases at 20 %, VAT (form line 10.1)",
    "F10.2A": "Purchases at 7 %, base (form line 10.2)",
    "F10.2B": "Purchases at 7 %, VAT (form line 10.2)",
    "F10.3A": "Purchases at 14 %, base (form line 10.3)",
    "F10.3B": "Purchases at 14 %, VAT (form line 10.3)",
    "F10.4A": "Purchases at 0 % or without VAT, base (form line 10.4)",
    "F11.1A": "Import at 20 % by customs declarations, base (form line 11.1)",
    "F11.1B": "Import at 20 % by customs declarations, VAT (form line 11.1)",
    "F11.2A": "Import at 7 % by customs declarations, base (form line 11.2)",
    "F11.2B": "Import at 7 % by customs declarations, VAT (form line 11.2)",
    "F11.3A": "Import at 14 % by customs declarations, base (form line 11.3)",
    "F11.3B": "Import at 14 % by customs declarations, VAT (form line 11.3)",
    "F11.4A": "Import without VAT, base (form line 11.4)",
    "F14A": "Credit adjustments by received adjustment calculations, base (form line 14)",
    "F14B": "Credit adjustments by received adjustment calculations, VAT (form line 14)",
    "13": "Tax credit by registered tax invoices",
    "15": "Credit adjustment by apportionment (art. 198/199)",
    "16": "Total tax credit",
    "17": "VAT payable",
    "16.1": "Total tax credit with the negative value of the previous period",
    "18": "Negative value (refund / carry-forward)",
    "19": "Negative value of the previous period",
    "F19.1G3": "Sum of art. 200¹.3 on the day of filing (registration sum)",
    "F19.1": "Negative value over the sum of art. 200¹.3 (form line 19.1)",
    "F20": "Negative value within the sum of art. 200¹.3 (form line 20)",
    "F20.1": "Against the VAT debt (form line 20.1)",
    "F20.2": "Budget refund (form line 20.2)",
    "F20.2.2": "Refund against other payments to the budget (form line 20.2.2)",
    "F20.3": "Within the sum, carried to the next period (form line 20.3)",
    "20": "Payable after the previous-period balance",
    "21": "Refund to the bank account (form line 20.2.1)",
    "22": "Negative value carried to the next period",
}

SECTION_LINES = (
    ("I", ("1", "2", "3", "3.7", "3.14", "4", "5", "5.2", "6.1", "6.7", "6.14", "F2.1A", "F2.2A", "F3A", "F4.1A", "F4.1B",
           "F4.2A", "F4.2B", "F4.3A", "F4.3B", "F4.1.1A", "F4.1.1B", "F4.2.1A", "F4.2.1B", "F4.3.1A", "F4.3.1B", "10.1")),
    ("II", ("F10.1A", "F10.1B", "F10.2A", "F10.2B", "F10.3A", "F10.3B", "F10.4A", "F11.1A", "F11.1B", "F11.2A",
            "F11.2B", "F11.3A", "F11.3B", "F11.4A", "F14A", "F14B", "13", "15", "16", "19", "16.1")),
    ("III", ("17", "18", "20", "F19.1G3", "F19.1", "F20", "F20.1", "F20.2", "21", "F20.2.2", "F20.3", "22")),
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


def _nonresident(counterparty, cache):
    if counterparty not in cache:
        cache[counterparty] = bool(counterparty and frappe.db.get_value("Counterparty", counterparty, "is_nonresident"))
    return cache[counterparty]


def _liabilities(organization, date_from, date_to):
    rows = frappe.get_all(
        "VAT Liabilities",
        filters={"organization": organization, "tax_period": ["between", [date_from, date_to]]},
        fields=["vat_rate", "operation_class", "tax_document_type", "base", "vat_amount", "registered", "counterparty"],
        limit_page_length=0,
    )
    rates, nonresidents = {}, {}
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
        # the export (form line 2): the zero rate of an export, or a supply to a non-resident buyer (the goods leave
        # the customs territory by its customs declaration)
        export = klass == "zero_export" or _nonresident(row.counterparty, nonresidents)
        if klass == "exempt" and export:
            add(EXPORT_EXEMPT, "base", row.base)
            continue
        if klass in NOT_TAXED_LINES:
            add(NOT_TAXED_LINES[klass], "base", row.base)
            continue
        percent = _rate_percent(row.vat_rate, rates) if row.vat_rate else 0
        if klass == COMPENSATING_CLASS:
            # an invoice «на себе» of art. 198.5 (the reasons 04, 05, 08, 09, 13, ...): line 4.x of the form by the rate, not line 1 / 3
            line = COMPENSATING_LINES.get(int(percent))
            if not line:
                frappe.throw(_("VAT rate {0} % has no line in the VAT return").format(percent))
            add(line, "base", row.base)
            add(line, "vat_amount", row.vat_amount)
            continue
        if klass in ZERO_CLASSES or percent == 0:
            add("2", "base", row.base)
            add(EXPORT_ZERO if export else OTHER_ZERO, "base", row.base)
            add("6.0", "vat_amount", row.vat_amount)
            continue
        lines = RATE_LINES.get(int(percent))
        if not lines:
            frappe.throw(_("VAT rate {0} % has no line in the VAT return").format(percent))
        add(lines[0], "base", row.base)
        add(lines[1], "vat_amount", row.vat_amount)
    return totals


def _outside_scope(organization, date_from, date_to):
    """{line: base in UAH} of the posted sales documents of the period whose rows have the VAT rate «Не об'єкт»: line «5»
    (art. 196) and line «5.2» (a service act to a non-resident: the place of supply is abroad, art. 186.2, 186.3). The base is the row
    total without VAT in the currency of the document × its rate; a cancelled document (docstatus 2) is not counted."""
    totals = {}
    nonresidents = {}
    for doctype, table in OUTSIDE_SCOPE_SOURCES:
        head = frappe.get_all(
            doctype,
            filters={"organization": organization, "docstatus": 1, "posting_date": ["between", [date_from, date_to]]},
            fields=["name", "counterparty", "exchange_rate", "exchange_multiplicity"],
            limit_page_length=0,
        )
        for doc in head:
            rows = frappe.get_all(
                "Sales Shipment Inventory" if doctype == "Sales Shipment" else "Service Act Service",
                filters={"parent": doc.name, "parenttype": doctype, "parentfield": table},
                fields=["vat_rate", "total", "vat_amount"],
                limit_page_length=0,
            )
            rate = flt(doc.exchange_rate) / (flt(doc.exchange_multiplicity) or 1) if flt(doc.exchange_rate) else 1.0
            for row in rows:
                if not row.vat_rate or frappe.db.get_value("VAT Rate", row.vat_rate, "vat_kind") != "not_object":
                    continue
                line = ABROAD_LINE if doctype == "Service Act" and _nonresident(doc.counterparty, nonresidents) \
                    else NOT_TAXED_LINES["not_object"]
                totals[line] = totals.get(line, 0.0) + _money((flt(row.total) - flt(row.vat_amount)) * rate)
    return totals


def _covered_by_self_invoice(organization, incoming):
    """{(incoming tax invoice, tax period)} that a posted invoice «на себе» of the reason 08 / 09 is made on: the period of the
    invoice is the month of its date, as in the register of the liabilities."""
    if not incoming:
        return set()
    return {(r[0], getdate(r[1]).replace(day=1)) for r in frappe.db.sql(
        """select i.event_document, t.invoice_date from `tabTax Invoice Item` i join `tabTax Invoice` t on t.name = i.parent
           where t.docstatus = 1 and t.organization = %s and t.no_invoice_reason in %s
             and i.event_document_type = 'Incoming Tax Invoice' and i.event_document in %s""",
        (organization, NON_CREDIT_REASONS, tuple(incoming)))}


def credit_rows(organization, date_from, date_to):
    """The VAT Credit lines of the period by registered tax invoices (and customs declarations), every kind of the
    credit: the whole VAT of a line (`vat` = credit + without the right) is the credit of the form (lines 10, 11, 14),
    the part without the right goes to the compensating liabilities of line 4 (art. 198.5 / 199.1). `kind` is the
    operation kind of the incoming tax invoice («import» — the customs declaration, «adjustment» — a received
    adjustment calculation)."""
    rows = frappe.get_all(
        "VAT Credit",
        filters={
            "organization": organization,
            "tax_period": ["between", [date_from, date_to]],
            "erpn_reg_number": ["!=", ""],
        },
        fields=["name", "counterparty", "tax_document", "erpn_reg_number", "supplier_invoice_date", "vat_rate", "tax_period",
                "credit_kind", "base", "credit_vat", "non_credit_vat"],
        order_by="tax_period, counterparty, erpn_reg_number, name",
        limit_page_length=0,
    )
    names = list({r.tax_document for r in rows if r.tax_document})
    kinds = {}
    if names:
        kinds = {d.name: d.operation_kind for d in frappe.get_all(
            "Incoming Tax Invoice", filters={"name": ["in", names]}, fields=["name", "operation_kind"],
            limit_page_length=0)}
    covered = _covered_by_self_invoice(organization, names)
    rates = {}
    for row in rows:
        # the line 4 of the credit «none» is the invoice «на себе» 08 / 09 of the register (T-3030): not twice
        row.on_self_invoice = row.credit_kind == "none" and (row.tax_document, getdate(row.tax_period).replace(day=1)) in covered
        row.vat = _money(flt(row.credit_vat) + flt(row.non_credit_vat))
        row.percent = int(_rate_percent(row.vat_rate, rates)) if row.vat_rate else 0
        kind = kinds.get(row.tax_document) or "invoice"
        row.kind = ADJUSTMENT_KIND if kind == ADJUSTMENT_KIND or row.vat < 0 else kind
    return rows


def _credit(organization, date_from, date_to):
    """{form line: amount} of section II and of line 4: the credit by rate (10.x), the import (11.x), the received
    adjustments (14) and the compensating liabilities by rate (4.x)."""
    totals = {}

    def add(line, value):
        totals[line] = totals.get(line, 0.0) + flt(value)

    for row in credit_rows(organization, date_from, date_to):
        if row.kind == ADJUSTMENT_KIND:
            add(CREDIT_ADJUSTMENT_LINE + "A", row.base)
            add(CREDIT_ADJUSTMENT_LINE + "B", row.vat)
        else:
            lines = CREDIT_FORM_LINES[IMPORT_KIND if row.kind == IMPORT_KIND else "domestic"]
            line = lines.get(row.percent)
            if line is None:
                frappe.throw(_("VAT rate {0} % has no line in the VAT return").format(row.percent))
            add(line + "A", row.base)
            if row.percent:
                add(line + "B", row.vat)
        non_credit = flt(row.non_credit_vat)
        if non_credit and row.percent in COMPENSATING_LINES and not row.on_self_invoice:
            # the base of the part without the right to the credit: the base of the line in the share of that part
            share = non_credit / row.vat if row.vat else 0.0
            add(COMPENSATING_LINES[row.percent] + "A", flt(row.base) * share)
            add(COMPENSATING_LINES[row.percent] + "B", non_credit)
    return totals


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
    """Manual lines of the current Regulated Report (MANUAL_ROWS); a line counts only with a documented source."""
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
    """Internal lines as {line: {"base": .., "vat_amount": ..}} for the organization and period."""
    filters = frappe._dict(filters)
    if not filters.get("organization"):
        frappe.throw(_("Organization is required"))
    date_from, date_to = get_period(filters)
    check_organization(filters.organization, filters.get("periodicity") or "month", date_to)

    totals = _liabilities(filters.organization, date_from, date_to)
    credit = _credit(filters.organization, date_from, date_to)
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
    outside = _outside_scope(filters.organization, date_from, date_to)
    put("5", base=get("5", "base") + outside.get("5", 0.0))
    put(ABROAD_LINE, base=get(ABROAD_LINE, "base") + outside.get(ABROAD_LINE, 0.0))
    put("6.1", vat=get("6.1", "vat_amount"))
    put("6.7", vat=get("6.7", "vat_amount"))
    put("6.14", vat=get("6.14", "vat_amount"))
    for line in (EXPORT_ZERO, EXPORT_EXEMPT, OTHER_ZERO):
        put(line, base=get(line, "base"))
    compensating = 0.0
    for line in COMPENSATING_LINES.values():
        # the liabilities of line 4: the invoices «на себе» of the register (get) and the part of the credit without the right
        put(line + "A", base=credit.get(line + "A", 0.0) + get(line, "base"))
        put(line + "B", vat=credit.get(line + "B", 0.0) + get(line, "vat_amount"))
        compensating += credit.get(line + "B", 0.0)
    # the totals of the settlement with the budget are whole hryvnias, as the user's declarations filed from 1С
    # (base and VAT of a rate keep the kopecks); line 9 of the form adds the compensating liabilities of line 4: the register
    # (`totals` has the invoices «на себе» under F4.x) and the credit
    register = sum(v["vat_amount"] for v in totals.values())
    # art. 199.4: in the declaration of the last period of the year the credit taken by the share of the previous year is
    # recalculated by the actual share of the year; the difference is the correction of the liabilities (lines 4.x.1, Д5 table 2)
    annual = annual_recalculation(filters.organization, date_to.year)["totals"] if date_to.month == 12 else {}
    corrections = 0.0
    for percent, line in ANNUAL_LINES.items():
        entry = annual.get(percent, {"base": 0.0, "vat": 0.0})
        put(line + "A", base=entry["base"])
        put(line + "B", vat=entry["vat"])
        corrections += entry["vat"]
    liabilities = _uah(register + compensating + corrections)
    put("10.1", vat=liabilities)
    lines["10.1"]["exact"] = _money(register)  # VAT-1 compares the kopecks of the register with appendix D1

    for kind in ("domestic", "import"):
        for percent, line in CREDIT_FORM_LINES[kind].items():
            put(line + "A", base=credit.get(line + "A", 0.0))
            if percent:
                put(line + "B", vat=credit.get(line + "B", 0.0))
    put(CREDIT_ADJUSTMENT_LINE + "A", base=credit.get(CREDIT_ADJUSTMENT_LINE + "A", 0.0))
    put(CREDIT_ADJUSTMENT_LINE + "B", vat=credit.get(CREDIT_ADJUSTMENT_LINE + "B", 0.0))
    registered = _money(sum(v for k, v in credit.items() if k.endswith("B") and not k.startswith("F4.")))
    adjustment = manual.get("15", 0.0)
    total_credit = _money(registered + adjustment)
    put("13", vat=registered)
    put("15", vat=adjustment)
    put("16", vat=total_credit)

    # the negative value of the previous period joins the credit; what is left of it is carried further (1С: lines
    # 16, 17, 18 / 19, 21 of the form) instead of being lost when it is larger than the tax to pay
    previous = _uah(_previous_negative(filters))
    credit_all = _uah(total_credit + previous)
    payable = max(liabilities - credit_all, 0.0)
    negative = max(credit_all - liabilities, 0.0)
    put("19", vat=previous)
    put("16.1", vat=credit_all)
    put("17", vat=payable)
    put("18", vat=negative)
    put("20", vat=payable)
    # lines 19.1-21 of the form (art. 200.1, 200¹.3): only the part of the negative value within the sum of art. 200¹.3
    # on the day of filing (entered by hand from СЕА ПДВ) can go against the debt or be refunded; without that sum the
    # whole negative value is over it and is carried to the next period
    limit = manual.get(REGISTRATION_SUM)
    over = negative if limit is None else max(negative - _uah(max(limit, 0.0)), 0.0)
    within = _money(negative - over)
    debt = _uah(manual.get("F20.1", 0.0))
    refund_account = _uah(manual.get("21", 0.0))
    refund_other = _uah(manual.get("F20.2.2", 0.0))
    refund = refund_account + refund_other
    put(REGISTRATION_SUM, vat=limit)
    put("F19.1", vat=over)
    put("F20", vat=within)
    put("F20.1", vat=debt)
    put("F20.2", vat=refund)
    put("21", vat=refund_account)
    put("F20.2.2", vat=refund_other)
    put("F20.3", vat=max(_money(within - debt - refund), 0.0))
    put("22", vat=_money(over + lines["F20.3"]["vat_amount"]))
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
    "VAT-2": "The sum of appendix D1 by credit equals lines 10 and 14 of the form",
    "VAT-3": "No appendix row without a TIN",
    "VAT-4": "Lines 17 and 18 are not both non-zero",
    "VAT-5": "Turnovers of accounts 643 and 644 equal the registers for the period",
    "VAT-6": "Tax invoices of the period are registered by the deadline",
    "VAT-7": "The period does not overlap another return",
    "IDENTITY": "Line 17 - line 18 = line 10.1 - line 16.1",
    "QUARTER": "The sum of three months by the register equals the quarter result",
    "MANUAL": "Manual lines have a documented source",
    "VAT-10": "The sums against the debt and to refund do not exceed line 20 of the form",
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
    """VAT-1 (liabilities of D1 = 10.1), VAT-2 (credit of D1 = the credit lines of the form marked «Д1»: 10.1-10.3 and
    14; the import of line 11 is not in D1), VAT-3 (TIN of every appendix row)."""
    supply = _money(sum(flt(r.get("vat")) for r in rows
                        if r["appendix_code"] == "D1" and r.get("section") == "supply"))
    purchase = _money(sum(flt(r.get("vat")) for r in rows
                          if r["appendix_code"] == "D1" and r.get("section") == "purchase"))
    liabilities = lines["10.1"].get("exact", lines["10.1"]["vat_amount"])
    credit = _money(sum(lines[code]["vat_amount"] or 0.0 for code in D1_CREDIT_LINES))
    vat1 = [(_("Appendix D1 liabilities {0} differ from line 10.1 {1}").format(supply, liabilities), "10.1")] \
        if supply != liabilities else []
    vat2 = [(_("Appendix D1 credit {0} differs from lines 10 and 14 of the form {1}").format(purchase, credit), "13")] \
        if purchase != credit else []
    vat3 = []
    for row in rows:
        if row["appendix_code"] != "D1":  # Д5 has no counterparties
            continue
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


def _refund_check(lines):
    """VAT-10: lines 20.1 and 20.2 together are not more than line 20 (the negative value within the sum of art. 200¹.3
    on the day of filing)."""
    within = lines["F20"]["vat_amount"] or 0.0
    claimed = _money((lines["F20.1"]["vat_amount"] or 0.0) + (lines["F20.2"]["vat_amount"] or 0.0))
    problems = []
    if claimed > within:
        message = _("Lines 20.1 and 20.2 ({0}) exceed line 20 ({1}): enter the sum of art. 200¹.3 or reduce the refund")
        problems = [(message.format(claimed, within), "F20.2")]
    return [_check("VAT-10", problems)]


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
    """Audit of the manual lines (MANUAL_ROWS): every one must carry a documented source."""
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
    checks += _refund_check(lines)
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
    """Rows of D1: every liability and credit line of the period by counterparty; an adjustment is a row of D1 with
    `adjustment` 1 (tables 1.2 / 2.2 of J0200526).

    The same register lines as lines 10.1 / 10.x / 14 of `calculate`: an unregistered decrease by an adjustment and a
    credit without a registered tax invoice are left out, the import by a customs declaration (line 11) too, so
    VAT-1 / VAT-2 hold; the credit of a row is the whole VAT of the tax invoice (the part without the right is line 4).
    `non_payers` are the counterparties flagged as non-payers by the caller. One row per register line, signed amounts.
    Returns (rows of D1, rows of Д5 — `d5_rows`); each row
    has `appendix_code`, `line_no`, `source`, `source_type` and the data keys of `_appendix_rows` plus `counterparty`,
    `invoice_number`, `invoice_date`, `base`.
    """
    filters = frappe._dict(filters)
    date_from, date_to = get_period(filters)
    non_payers = set(non_payers or ())
    tins = {}
    d1 = []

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

    for row in credit_rows(filters.organization, date_from, date_to):
        if row.kind == IMPORT_KIND:
            continue  # line 11 of the form: the customs declarations are not in D1
        item = _appendix_row("purchase", row.counterparty, tins, non_payers, invoice_number=row.erpn_reg_number,
                             invoice_date=str(row.supplier_invoice_date or ""), base=_money(row.base),
                             vat=row.vat, adjustment=int(row.kind == ADJUSTMENT_KIND),
                             source=row.tax_document or row.name, source_type="VAT Credit")
        d1.append(item)

    for number, item in enumerate(d1, 1):
        item.update(appendix_code="D1", line_no=number)
    return d1, d5_rows(filters.organization, date_from, date_to)


def d5_rows(organization, date_from, date_to):
    """Rows of Д5 (J0215726, art. 199): `table` 1 row 1 — the share of the calendar year, calculated in the declaration of the last
    period of the year (199.2, 199.4: volumes, taxable, share); table 1 row 2 — the share of the first reporting period in which
    the operations are declared when the payer has no supplies of the previous year (199.3); `table` 2 — the correction of
    the VAT by the tax invoice with the credit «pro_rata» (199.4) with the base and the VAT by the rate."""
    rows = []
    year = date_to.year
    if date_to.month == 12:
        annual = annual_recalculation(organization, year)
        if annual["credits"]:
            volumes = annual["volumes"]
            rows.append({"table": 1, "row": 1, "total": _money(sum(volumes.values())), "taxable": _money(volumes["taxable"]),
                         "share": annual["share"] or 0.0, "source_type": "", "source": ""})
            for item in annual["rows"]:
                rows.append({"table": 2, "date": str(item["date"] or ""), "number": item["number"],
                             "percent": item["percent"], "base": item["base"], "vat": item["vat"],
                             "source_type": "VAT Credit" if item.get("source") else "", "source": item.get("source") or ""})
    if not pro_rata.share_of(pro_rata.year_volumes(organization, year - 1)):
        first = pro_rata.first_period(organization, year, date_to)
        if first and date_from.month <= first[0] <= date_to.month:
            volumes = first[1]
            rows.append({"table": 1, "row": 2, "total": _money(sum(volumes.values())), "taxable": _money(volumes["taxable"]),
                         "share": pro_rata.share_of(volumes) or 0.0, "source_type": "", "source": ""})
    for number, item in enumerate(rows, 1):
        item.update(appendix_code=D5_CODE, line_no=number)
    return rows


def build_appendices(filters, non_payers=()):
    """{"D1": rows} by the inclusion conditions of docs: D1 when it has rows.

    A row without a TIN (9-12 digits) and without the non-payer flag blocks the build."""
    d1, d5 = appendix_rows(filters, non_payers)
    for row in d1:
        if row["non_payer"] or TIN_PATTERN.match(row["tin"]):
            continue
        frappe.throw(_(MISSING_TIN_TEXT).format("D1", row["source"] or "#{}".format(row["line_no"])))
    return {code: rows for code, rows in (("D1", d1), (D5_CODE, d5)) if rows}
