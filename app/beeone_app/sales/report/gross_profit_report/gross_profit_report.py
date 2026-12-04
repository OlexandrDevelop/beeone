"""Script Report «Gross Profit Report» (PRD-015): skeleton with parameters, columns and rights; figures PRD-180, grouping and variants PRD-181."""

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, getdate, nowdate

from beeone_app.company import currency_rates
from beeone_app.sales.report.gross_profit_report import metrics

COST_RIGHT = "Бачити собівартість"
REPORT_ROLES = ("Керівник", "Бухгалтер", "Адміністратор")

AMOUNT_PRECISION = 2
QTY_PRECISION = 3
PERCENT_PRECISION = 1


def default_dates(today=None):
    """date_from = first day of the month, date_to = today."""
    today = getdate(today or nowdate())
    return str(get_first_day(today)), str(today)


def get_columns():
    def money(fieldname, label):
        return {"fieldname": fieldname, "label": label, "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140}

    def percent(fieldname, label):
        return {"fieldname": fieldname, "label": label, "fieldtype": "Percent", "precision": PERCENT_PRECISION, "width": 110}

    return [
        {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Business Unit", "width": 160},
        {"fieldname": "item", "label": "Item", "fieldtype": "Link", "options": "Item", "width": 200},
        money("revenue", "Revenue (Excl. VAT)"),
        money("cost", "Cost"),
        money("gross_profit", "Gross Profit"),
        percent("margin_percent", "Margin, %"),
        percent("markup_percent", "Markup, %"),
        {"fieldname": "qty", "label": "Quantity", "fieldtype": "Float", "precision": QTY_PRECISION, "width": 110},
        money("profit_per_unit", "Profit Per Unit"),
        percent("profit_share", "Profit Share, %"),
    ]


def check_access():
    """The report opens only with the right «Бачити собівартість» (and one of the report roles)."""
    roles = set(frappe.get_roles())
    if "Administrator" in roles:
        return
    if COST_RIGHT not in roles or not roles.intersection(REPORT_ROLES):
        frappe.throw(_("Недостатньо прав для перегляду собівартості"), frappe.PermissionError)


def validate_filters(filters):
    if not filters.get("date_from"):
        filters.date_from = frappe.utils.get_first_day(frappe.utils.today())
    if not filters.get("date_to"):
        filters.date_to = frappe.utils.today()
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_("Кінець періоду раніше за початок"))


REGISTER = "Sales Register"
FILTER_FIELDS = ("organization", "counterparty", "item", "department", "responsible", "business_line")
DEFAULT_GROUP_BY = ("department", "item")


def get_data(filters):
    """Register rows (by department and item, as the default grouping) with the PRD-180 figures."""
    condition = [
        [REGISTER, "posting_date", ">=", getdate(filters.date_from)],
        [REGISTER, "posting_date", "<=", getdate(filters.date_to)],
    ]
    for field in FILTER_FIELDS:
        if filters.get(field):
            condition.append([REGISTER, field, "=", filters[field]])
    if filters.get("only_costed"):
        condition.append([REGISTER, "cost", "!=", 0])

    register_rows = frappe.get_list(
        REGISTER,
        filters=condition,
        fields=[*DEFAULT_GROUP_BY, {"SUM": "amount", "as": "amount"}, {"SUM": "cost", "as": "cost"}, {"SUM": "qty", "as": "qty"}],
        group_by=", ".join(DEFAULT_GROUP_BY),
        limit_page_length=0,
    )
    rows = []
    for register_row in register_rows:
        row = metrics.build_row(register_row)
        row.update({field: register_row.get(field) for field in DEFAULT_GROUP_BY})
        rows.append(row)
    metrics.add_profit_share(rows)
    rows.sort(key=lambda r: r["gross_profit"], reverse=True)

    currency = filters.get("display_currency")
    if currency:
        # rate on the end of the period; the register is kept in the accounting currency
        rate = currency_rates.require_rate(currency, filters.date_to)
        metrics.convert(rows, rate["multiplicity"] / rate["rate"])
    return rows


REPORT = "Gross Profit Report"
DIMENSION_LABELS = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "item": "Item",
    "responsible": "Responsible",
    "business_line": "Business Line",
    "department": "Department",
    "sales_document": "Sales Document",
    "category": "Item Category",
    "month": "Month",
}
MEASURES = ("revenue", "cost", "gross_profit", "margin_percent", "markup_percent", "qty", "profit_per_unit",
            "profit_share")


def get_report_structure(filters=None):
    """The tab «Структура» (beeone report_variants): the grouping dimensions of the register (default Department →
    Item, the rows of the report as before) and the resources revenue / cost / gross profit and margin / markup."""
    from beeone_app.administration.report import report_structure
    from beeone_app.sales.report.gross_profit_report import compose as report_compose

    return report_structure.build(
        dimensions=[(k, DIMENSION_LABELS[k]) for k in report_compose.DIMENSIONS],
        default=list(DEFAULT_GROUP_BY),
        resources=[
            ("amounts", "Revenue (Excl. VAT)", ("revenue", "Revenue (Excl. VAT)"), ("cost", "Cost"),
             ("gross_profit", "Gross Profit")),
            ("percents", "Margin, %", ("margin_percent", "Margin, %"), ("markup_percent", "Markup, %")),
        ],
    )


def get_grouped_data(filters, levels):
    """The tree of groups by the levels of the tab «Структура» with the PRD-180 figures of every group (siblings by
    the gross profit descending) and the total row."""
    from beeone_app.sales.report.gross_profit_report import compose as report_compose

    factor = report_compose._display_factor(filters)
    rows = report_compose.read_rows(filters, levels)
    for row in rows:
        row["amount"] = row["amount"] * factor
        row["cost"] = row["cost"] * factor
    groups, total = report_compose._compose_rows(rows, levels)
    total_profit = flt(total["values"]["revenue"] - total["values"]["cost"], AMOUNT_PRECISION)
    nodes = report_compose._sort([{**node, "values": report_compose._derive(node["values"], total_profit)} for node in groups])
    data = [
        {"group": node["label"], "indent": node["level"], "is_group": 1 if node["level"] < len(levels) - 1 else 0,
         # the dimension values of the group (beeone report_variants.row_dimension)
         "bo_dims": dict((node.get("drill") or {}).get("filters") or {}),
         **{f: node["values"].get(f) for f in MEASURES}}
        for node in nodes
    ]
    if data:
        totals = report_compose._derive(total["values"], total_profit)
        data.append({"group": _("Total"), "indent": 0, "is_group": 1, "bold": 1, **{f: totals.get(f) for f in MEASURES}})
    return data


def execute(filters=None):
    from beeone_app.administration.report import report_structure

    filters = frappe._dict(filters or {})
    check_access()
    validate_filters(filters)
    structure = get_report_structure(filters)
    user_settings = report_structure.settings(REPORT)
    levels = report_structure.chosen_levels(structure, user_settings)
    if levels:
        # the levels of the user: a tree with a group column instead of the department and item columns
        columns = [{"fieldname": "group", "label": _("Group"), "fieldtype": "Data", "width": 260},
                   *[c for c in get_columns() if c["fieldname"] not in DEFAULT_GROUP_BY]]
        return report_structure.stack(columns, get_grouped_data(filters, levels), structure, user_settings)
    return report_structure.stack(get_columns(), get_data(filters), structure, user_settings)
