"""Variants of the Script Report «Payroll Summary» (ZAR-094): grouping and columns of the four standard variants.

Source: docs/зарплата/звіт-зведення-нарахувань.md (Варіанти звіту). The settings of the variants are the constants
VARIANTS of payroll_summary.py; this module applies them to the filters and the result. User variants are saved by
the platform `report_variants` under the report name and never change VARIANTS.
"""

from decimal import Decimal

import frappe
from frappe import _

REPORT = "Payroll Summary"
TAX_METHODS = ("pit", "military_levy", "ssc")
# a kind name that does not exist: «taxes only» with no tax kind in the choice shows nothing, not everything
NO_KIND = "\u0000"


def settings():
    from beeone_app.payroll.report.payroll_summary import payroll_summary as report

    return report.VARIANTS


def get_variants():
    """Names of the standard variants, in the order of the docs."""
    return list(settings())


def get_variant(name):
    """Settings of a variant; the empty name is the default variant."""
    from beeone_app.payroll.report.payroll_summary.payroll_summary import DEFAULT_VARIANT

    name = name or DEFAULT_VARIANT
    if name not in settings():
        frappe.throw(_("Невідомий варіант звіту: {0}").format(name))
    return settings()[name]


def apply(filters):
    """Preset `filters` (a frappe._dict) by the chosen variant; returns the same dict.

    The variant sets the grouping (unless the user gave one), `compare_planned` and, for the taxes variant, narrows
    the kinds to the tax ones. The months are collapsed into one total when the variant has no month columns."""
    from beeone_app.payroll.report.payroll_summary.payroll_summary import DEFAULT_VARIANT

    filters["variant"] = filters.get("variant") or DEFAULT_VARIANT
    variant = get_variant(filters["variant"])
    if not filters.get("group_by"):
        filters["group_by"] = list(variant["group_by"])
    for name, value in variant.get("filters", {}).items():
        filters[name] = value
    if "months" not in variant["columns"]:
        filters["collapse_months"] = 1
    if variant.get("taxes_only"):
        kinds = frappe.get_all("Earning Deduction Kind", filters={"calc_method": ["in", TAX_METHODS]}, pluck="name")
        chosen = filters.get("earning_kind")
        kinds = [kind for kind in kinds if not chosen or kind in chosen]
        filters["earning_kind"] = kinds or [NO_KIND]
    return filters


def measure_of(fieldname, measures):
    """The measure a column belongs to: `accrued` or `accrued_2026_03` → `accrued`; None for a grouping column."""
    for name in measures:
        if fieldname == name or fieldname.startswith(name + "_20"):
            return name
    return None


def visible_columns(filters, columns):
    """The columns of the variant: the grouping columns and the measures it lists; the others are hidden."""
    from beeone_app.payroll.report.payroll_summary import payroll_summary_data as data

    wanted = [name for name in get_variant(filters.get("variant"))["columns"] if name != "months"]
    every = set(data.MONTHLY) | {"balance_close", "base_amount"}
    return [
        column
        for column in columns
        if (measure_of(column["fieldname"], every) is None) or (measure_of(column["fieldname"], wanted) is not None)
    ]


def base_amounts(filters, conditions, values):
    """Tax base (`base_amount` of the register) by kind and month: {(kind, month_key): Decimal}."""
    from beeone_app.payroll.report.payroll_summary import payroll_summary_data as data

    rows = frappe.db.sql(
        f"""select pr.earning_kind, pr.pay_period, sum(pr.base_amount) as base_amount
        from `tabPayroll Register` pr where {" and ".join(conditions)}
        group by pr.earning_kind, pr.pay_period""",
        values,
        as_dict=True,
    )
    result = {}
    for row in rows:
        key = (row.earning_kind, data.month_key(row.pay_period))
        result[key] = result.get(key, Decimal(0)) + data.dec(row.base_amount)
    return result


def add_base_amount(filters, columns, rows, conditions, values):
    """The taxes variant: the tax base after the figures of every month and in total (rows by kind only). The grand
    total stays empty: the bases of different taxes are not added up."""
    from beeone_app.payroll.report.payroll_summary import payroll_summary_data as data

    if data.group_by_of(filters) != ["earning_kind"]:
        return columns, rows
    bases = base_amounts(filters, conditions, values)
    months = [] if frappe.utils.cint(filters.get("collapse_months")) else data.months_of(filters)
    for column in [data.measure_column(f"base_amount_{data.month_suffix(m)}", f"{_('Tax Base')} {m[:7]}", "base_amount") for m in months]:
        columns.append(column)
    columns.append(data.measure_column("base_amount", _("Tax Base"), "base_amount"))
    for row in rows:
        kind = row.get("earning_kind")
        if row.get("is_total") or not kind:
            continue
        row["base_amount"] = sum((v for (k, _month), v in bases.items() if k == kind), Decimal(0))
        for month in months:
            row[f"base_amount_{data.month_suffix(month)}"] = bases.get((kind, month), Decimal(0))
    return columns, rows


def finish(filters, columns, rows, conditions, values):
    """Columns and rows of the report as the variant shows them."""
    columns = visible_columns(filters, columns)
    if get_variant(filters.get("variant")).get("taxes_only"):
        columns, rows = add_base_amount(filters, columns, rows, conditions, values)
    return columns, rows


def save_variant(title, settings_, user=None, is_default=False, is_shared=False):
    """Save a user variant via the platform `report_variants`; the standard variants are not touched."""
    from frappe.beeone import report_variants

    return report_variants.save_variant(REPORT, title, settings_, user=user, is_default=is_default, is_shared=is_shared)


def get_user_variant(title=None, name=None, user=None):
    from frappe.beeone import report_variants

    return report_variants.get_variant(REPORT, title=title, name=name, user=user)
