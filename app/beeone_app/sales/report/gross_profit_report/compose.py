"""PRD-181: grouping, totals and sorting of the Gross Profit Report.

Source: docs/продажі/звіт-валовий-прибуток.md (Групування, Колонки (показники)). The Sales Register rows are read here
(grouped by the dimensions and, for the month, by the day) and composed by `report_engine.compose`; the figures of
every row and group are derived from its (rounded) sums by `metrics` and never averaged.
"""

import calendar

import frappe
from frappe import _
from frappe.beeone import report_engine
from frappe.utils import flt, getdate

from beeone_app.sales.report.gross_profit_report import metrics

REGISTER = "Sales Register"
DEFAULT_GROUP_BY = ("department", "item")
COLUMNS_BY = ("month",)
FILTER_FIELDS = ("organization", "counterparty", "item", "department", "responsible", "business_line")
SUM_FIELDS = ("amount", "cost", "qty")
AMOUNT_PRECISION = 2
QTY_PRECISION = 3
PERCENT_PRECISION = 1
SORT_FIELD = "gross_profit"

# grouping dimension -> register field; `category` and `month` are derived from the item and the posting date
REGISTER_DIMENSIONS = {
    "organization": "organization",
    "counterparty": "counterparty",
    "item": "item",
    "responsible": "responsible",
    "business_line": "business_line",
    "department": "department",
    "sales_document": "sales_document",
}
DIMENSIONS = (*REGISTER_DIMENSIONS, "category", "month")
# dimension -> (DocType, title field) of the group label
LABEL_SOURCES = {
    "organization": "Organization",
    "counterparty": "Counterparty",
    "item": "Item",
    "category": "Item Category",
    "responsible": "Employee",
    "business_line": "Business Line",
    "department": "Business Unit",
}


def month_key(day) -> str:
    day = getdate(day)
    return f"{day.year}-{day.month:02d}"


def month_range(key):
    """First and last day of a month key `yyyy-mm`."""
    year, month = (int(part) for part in str(key).split("-"))
    return getdate(f"{year}-{month:02d}-01"), getdate(f"{year}-{month:02d}-{calendar.monthrange(year, month)[1]}")


def check_group_by(group_by) -> list:
    """The grouping levels as a list (default: department → item); an unknown dimension is an error."""
    levels = list(DEFAULT_GROUP_BY if group_by is None else group_by)
    unknown = [level for level in levels if level not in DIMENSIONS]
    if unknown:
        frappe.throw(_("{0} не є виміром групування звіту").format(", ".join(unknown)))
    return levels


def register_filters(filters, row_filters=None) -> dict:
    """`Sales Register` filters (a dict for `frappe.get_list` and the list view) of the report parameters and,
    when given, of the grouping values of a row."""
    result = {}
    for field in FILTER_FIELDS:
        if filters.get(field):
            result[field] = filters[field]
    if filters.get("only_costed"):
        result["cost"] = ["!=", 0]
    start, end = getdate(filters.get("date_from")), getdate(filters.get("date_to"))

    for field, value in (row_filters or {}).items():
        if field == "month":
            row_start, row_end = month_range(value)
            start, end = max(start, row_start), min(end, row_end)
        elif field == "category":
            items = frappe.get_all("Item", filters={"category": value}, pluck="name") if value else []
            current = result.get("item")
            if current:
                items = [i for i in items if i == current]
            result["item"] = ["in", items or ["\0"]]
        elif field in REGISTER_DIMENSIONS:
            result[field] = value if value not in (None, "") else ["is", "not set"]
    result["posting_date"] = ["between", [str(start), str(end)]]
    return result


def read_rows(filters, levels, columns_by=None) -> list:
    """Register rows summed by the register dimensions of `levels` (and by the day for the month)."""
    fields = [REGISTER_DIMENSIONS[level] for level in levels if level in REGISTER_DIMENSIONS]
    if "category" in levels and "item" not in fields:
        fields.append("item")
    by_month = "month" in levels or columns_by == "month"

    frappe.has_permission(REGISTER, "read", throw=True)
    # a query without GROUP BY would sort by the register's default posting_date, which PostgreSQL rejects with sums
    group_fields = [*fields, *(["posting_date"] if by_month else [])] or ["organization"]
    rows = frappe.get_list(
        REGISTER,
        filters=register_filters(filters),
        fields=[*group_fields, *[{"SUM": f, "as": f} for f in SUM_FIELDS]],
        group_by=", ".join(group_fields) or None,
        limit_page_length=0,
    )
    categories = {}
    if "category" in levels:
        names = {r.get("item") for r in rows if r.get("item")}
        if names:
            categories = dict(frappe.get_all("Item", filters={"name": ["in", list(names)]}, fields=["name", "category"], as_list=True))
    result = []
    for row in rows:
        item = {f: row.get(f) for f in fields}
        for field in SUM_FIELDS:
            item[field] = float(row.get(field) or 0)
        if "category" in levels:
            item["category"] = categories.get(row.get("item"))
        if by_month:
            item["month"] = month_key(row.get("posting_date"))
        result.append(item)
    return result


def _measures():
    return [
        {"field": "amount", "key": "revenue", "precision": AMOUNT_PRECISION},
        {"field": "cost", "precision": AMOUNT_PRECISION},
        {"field": "qty", "precision": QTY_PRECISION},
    ]


def _label(level):
    doctype = LABEL_SOURCES.get(level)
    if not doctype:
        return None
    from beeone_app.administration.report.report_structure import link_title

    # the title the DocType shows in links (counterparty_name, item_name ...), not a field "title" it may not have
    return lambda key: link_title(doctype, key) if key else ""


def _groupings(levels):
    return [{"field": level, "label": _label(level), "order": "none"} for level in levels]


def _compose_rows(rows, levels):
    nodes = report_engine.compose(rows, _groupings(levels), _measures(), detail=False)
    total = next(n for n in nodes if n["kind"] == "total")
    return [n for n in nodes if n["kind"] == "group"], total


def _derive(values, total_profit) -> dict:
    """The figures of a node from its rounded sums; `gross_profit = revenue − cost` holds on every level."""
    figures = metrics.derive(values["revenue"], values["cost"], values["qty"])
    figures["gross_profit"] = flt(figures["revenue"] - figures["cost"], AMOUNT_PRECISION)
    for field, precision in (("margin_percent", PERCENT_PRECISION), ("markup_percent", PERCENT_PRECISION), ("profit_per_unit", AMOUNT_PRECISION)):
        if figures[field] is not None:
            figures[field] = flt(figures[field], precision)
    share = metrics._ratio(figures["gross_profit"], total_profit, 100)
    figures["profit_share"] = None if share is None else flt(share, PERCENT_PRECISION)
    return figures


def _sort(nodes):
    """Siblings by `gross_profit` descending at every level (stable); children follow their parent."""
    children = {}
    for node in nodes:
        children.setdefault(node["parent"], []).append(node)
    out = []

    def walk(parent):
        for node in sorted(children.get(parent, []), key=lambda n: -(n["values"]["gross_profit"] or 0)):
            out.append(node)
            walk(node["id"])

    walk(None)
    return out


def _display_factor(filters) -> float:
    currency = filters.get("display_currency")
    if not currency:
        return 1.0
    from beeone_app.company import currency_rates

    rate = currency_rates.require_rate(currency, filters.get("date_to"))
    return rate["multiplicity"] / rate["rate"]


def normalize(filters) -> frappe._dict:
    filters = frappe._dict(filters or {})
    if not (filters.get("date_from") and filters.get("date_to")):
        frappe.throw(_("Вкажіть початок і кінець періоду"))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_("Кінець періоду раніше за початок"))
    return filters


def compose(filters, group_by=None, columns_by=None) -> dict:
    """The report tree: `{"rows": [...], "total": {...}}`.

    `group_by` are the grouping levels (default department → item), `columns_by` None or "month" (the figures of
    every month are added to every row as `months[<yyyy-mm>]`, the list of the months is `months`). A row is
    `{"id", "parent", "level", "label", "values", "drill"}`; the `values` hold the eight figures of the report.
    """
    from beeone_app.sales.report.gross_profit_report import gross_profit_report

    gross_profit_report.check_access()
    filters = normalize(filters)
    levels = check_group_by(group_by)
    if columns_by and columns_by not in COLUMNS_BY:
        frappe.throw(_("Поперечне групування допускає лише місяць"))

    factor = _display_factor(filters)
    rows = read_rows(filters, levels, columns_by)
    for row in rows:
        row["amount"] = row["amount"] * factor
        row["cost"] = row["cost"] * factor
    groups, total = _compose_rows(rows, levels)
    total_profit = flt(total["values"]["revenue"] - total["values"]["cost"], AMOUNT_PRECISION)

    result = _sort([{**node, "values": _derive(node["values"], total_profit)} for node in groups])
    out = {"rows": result, "total": _derive(total["values"], total_profit)}
    if columns_by:
        months = sorted({r["month"] for r in rows})
        by_id = {}
        for month in months:
            month_rows = [r for r in rows if r["month"] == month]
            month_groups, month_total = _compose_rows(month_rows, levels)
            month_profit = flt(month_total["values"]["revenue"] - month_total["values"]["cost"], AMOUNT_PRECISION)
            for node in month_groups:
                by_id.setdefault(node["id"], {})[month] = _derive(node["values"], month_profit)
            by_id.setdefault("total", {})[month] = _derive(month_total["values"], month_profit)
        for row in result:
            row["months"] = by_id.get(row["id"], {})
        out["months"] = months
        out["total_months"] = by_id.get("total", {})
    return out
