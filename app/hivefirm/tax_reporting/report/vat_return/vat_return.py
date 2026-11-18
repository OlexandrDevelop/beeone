"""ZVT-010 VAT Return report structure.

Skeleton of the `vat_return` view of Regulated Report per
docs/звітність/декларація-пдв.md. Line values, control ratios (VAT-1..VAT-7),
official XML and submission belong to other tasks, so the section templates
carry no figures. Line numbers are internal; the mapping to the official form
and the form code/XSD version come from the XML schema registry
(docs/звітність/xml-формати.md), never from this module.
"""

from copy import deepcopy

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
