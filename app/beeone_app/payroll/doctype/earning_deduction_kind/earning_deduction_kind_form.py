# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Form behavior of Earning Deduction Kind (ZAR-031): defaults, class/method dependencies, copy."""

from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Earning Deduction Kind"
DEFAULT_METHOD = {"accrual": "fixed", "deduction": "fixed", "employer_contribution": "ssc"}
TAX_METHODS = ("pit", "military_levy", "ssc")


def default_calc_order(earning_class, calc_method):
    """10 for accruals, 80 for PIT/military levy, 90 for other deductions, 100 for SSC."""
    if earning_class == "employer_contribution":
        return 100
    if earning_class == "deduction":
        return 80 if calc_method in ("pit", "military_levy") else 90
    return 10


@on_create(DOCTYPE)
def fill_new_kind(doc):
    doc.earning_class = "accrual"
    doc.calc_method = "fixed"
    doc.calc_order = 10
    doc.is_taxable = 1
    doc.in_ssc_base = 1


@on_copy(DOCTYPE)
def copy_kind(doc, source):
    doc.name = None
    doc.code = None
    doc.deletion_mark = 0
    doc.is_predefined = 0
    doc.title = f"{source.get('title') or ''} (копія)"


@on_change(DOCTYPE, "earning_class")
def change_class(doc, row=None):
    earning_class = doc.earning_class
    doc.calc_method = DEFAULT_METHOD.get(earning_class, "fixed")
    doc.calc_order = default_calc_order(earning_class, doc.calc_method)
    taxable = 1 if earning_class == "accrual" else 0
    doc.is_taxable = taxable
    doc.in_ssc_base = taxable
    doc.min_wage_excluded = 0
    doc.average_excluded = 0
    doc.bonus_period = None
    doc.tax = None
    if earning_class == "deduction":
        doc.income_expense_item = None
    else:
        doc.payee = None


@on_change(DOCTYPE, "calc_method")
def change_method(doc, row=None):
    doc.calc_order = default_calc_order(doc.earning_class, doc.calc_method)
    if doc.calc_method not in TAX_METHODS:
        doc.tax = None
    if doc.calc_method in TAX_METHODS:
        doc.payee = None
