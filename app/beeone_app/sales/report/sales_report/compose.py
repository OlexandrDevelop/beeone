"""PRD-171: grouping, figures, totals and sorting of the Sales Report.

Source: docs/продажі/звіт-продажі.md (Групування, Колонки (показники)). The Sales Register rows are read here
(grouped by the dimensions and, for the period groupings, by the day) and composed by `report_engine.compose`.
Derived figures (`margin_percent`, `avg_price`, `share_percent`) are always computed from the sums of the row or
group, never averaged.
"""

import frappe
from frappe import _
from frappe.beeone import report_engine
from frappe.utils import flt, getdate

REGISTER = "Sales Register"
MAX_LEVELS = 3
LEVELS_ERROR = "Допустимо не більше 3 рівнів групування"
DEFAULT_GROUP_BY = ("item", "item_variant")
AMOUNT_PRECISION = 2
QTY_PRECISION = 3
PERCENT_PRECISION = 1
SUM_FIELDS = ("qty", "amount", "vat_amount", "discount_amount", "cost")
MONEY_FIELDS = ("amount", "vat_amount", "discount_amount", "cost")
COLUMNS_BY = ("month",)

# grouping dimension -> register field; the period groupings and the item group are derived from other fields
REGISTER_DIMENSIONS = {
    "counterparty": "counterparty",
    "contract": "contract",
    "item": "item",
    "item_variant": "item_variant",
    "batch": "batch",
    "warehouse": "warehouse",
    "department": "department",
    "responsible": "responsible",
    "business_line": "business_line",
    "sales_document": "sales_document",
    "customer_order": "customer_order",
}
PERIOD_DIMENSIONS = ("month", "quarter", "year", "day")
DIMENSIONS = (*REGISTER_DIMENSIONS, "item_group", *PERIOD_DIMENSIONS)


def _num(value) -> float:
    return float(value or 0)


def _ratio(numerator, divisor, factor=1):
    divisor = _num(divisor)
    if not divisor:
        return None
    return _num(numerator) * factor / divisor


def period_key(day, kind) -> str:
    day = getdate(day)
    if kind == "month":
        return f"{day.year}-{day.month:02d}"
    if kind == "quarter":
        return f"{day.year}-Q{(day.month - 1) // 3 + 1}"
    if kind == "year":
        return str(day.year)
    return day.isoformat()


def check_group_by(group_by) -> list:
    """The grouping levels as a list; more than 3 levels or an unknown dimension is an error."""
    levels = list(DEFAULT_GROUP_BY if group_by is None else group_by)
    if len(levels) > MAX_LEVELS:
        frappe.throw(_(LEVELS_ERROR))
    unknown = [level for level in levels if level not in DIMENSIONS]
    if unknown:
        frappe.throw(_("{0} не є виміром групування звіту").format(", ".join(unknown)))
    return levels


DISPLAY_UOM_REPORT = "Для звітів"


def report_unit_label(item):
    """The name of «Одиниця для звітів» of the item (the base unit when it is empty)."""
    from beeone_app.products.platform import report_units

    return report_units([item]).get(item, (1.0, None))[1]


def _display_factors(filters):
    """(quantity divisor, money factor): the display unit coefficient and the rate on the end of the period."""
    coefficient = flt(filters.get("display_unit_coefficient")) or 1
    money = 1.0
    currency = filters.get("display_currency")
    if currency:
        from beeone_app.company import currency_rates

        rate = currency_rates.require_rate(currency, filters.get("date_to"))
        money = rate["multiplicity"] / rate["rate"]
    return coefficient, money


def read_rows(register_filter, levels, columns_by=None, by_item=False) -> list:
    """Register rows summed by the register dimensions of `levels` (and by the day for the period groupings)."""
    from beeone_app.sales import sales_register_queries as queries

    fields = [REGISTER_DIMENSIONS[level] for level in levels if level in REGISTER_DIMENSIONS]
    if ("item_group" in levels or by_item) and "item" not in fields:
        fields.append("item")
    periods = {level for level in levels if level in PERIOD_DIMENSIONS} | ({columns_by} if columns_by else set())

    frappe.has_permission(REGISTER, "read", throw=True)
    condition = [
        *queries._dimension_filters(register_filter.get("dimensions")),
        *queries._period_filters(register_filter.get("date_from"), register_filter.get("date_to")),
        *[[REGISTER, *c] for c in register_filter.get("conditions") or []],
    ]
    group_fields = [*fields, *(["posting_date"] if periods else [])]
    rows = frappe.get_list(
        REGISTER,
        filters=condition,
        fields=[*group_fields, *[{"SUM": f, "as": f} for f in SUM_FIELDS]],
        group_by=", ".join(group_fields) or None,
        limit_page_length=0,
    )
    see_cost = queries._can_see_cost()
    parents = {}
    if "item_group" in levels:
        names = {r.get("item") for r in rows if r.get("item")}
        parents = dict(frappe.get_all("Item", filters={"name": ["in", list(names)]}, fields=["name", "parent_item"], as_list=True)) if names else {}
    result = []
    for row in rows:
        item = {f: row.get(f) for f in fields}
        for field in SUM_FIELDS:
            item[field] = _num(row.get(field))
        if not see_cost:
            item["cost"] = None
        if "item_group" in levels:
            item["item_group"] = parents.get(row.get("item"))
        if periods:
            for kind in periods:
                item[kind] = period_key(row.get("posting_date"), kind)
        result.append(item)
    return result


def _scale(rows, qty_divisor, money_factor, item_factors=None):
    """The register keeps the base unit: with `item_factors` the quantity of a row is divided by the factor of its item."""
    for row in rows:
        row["qty"] = _num(row["qty"]) / qty_divisor / ((item_factors or {}).get(row.get("item")) or 1)
        for field in MONEY_FIELDS:
            if row.get(field) is not None:
                row[field] = _num(row[field]) * money_factor
    return rows


def _measures():
    return [
        {"field": "qty", "precision": QTY_PRECISION},
        *[{"field": f, "precision": AMOUNT_PRECISION} for f in MONEY_FIELDS],
    ]


def _derive(values, total_amount) -> dict:
    """The figures derived from the (rounded) sums of a node."""
    amount, vat, cost, qty = (_num(values.get(f)) for f in ("amount", "vat_amount", "cost", "qty"))
    no_cost = values.get("cost") is None
    profit = None if no_cost else flt(amount - cost, AMOUNT_PRECISION)
    ratios = {
        "amount_with_vat": flt(amount + vat, AMOUNT_PRECISION),
        "gross_profit": profit,
        "margin_percent": None if no_cost else _ratio(profit, amount, 100),
        "avg_price": _ratio(amount, qty),
        "share_percent": _ratio(amount, total_amount, 100),
    }
    for field, precision in (("margin_percent", PERCENT_PRECISION), ("avg_price", AMOUNT_PRECISION), ("share_percent", PERCENT_PRECISION)):
        if ratios[field] is not None:
            ratios[field] = flt(ratios[field], precision)
    return {**values, **ratios}


def _sort(nodes):
    """Siblings by `amount` descending at every level (stable); children follow their parent."""
    children = {}
    for node in nodes:
        children.setdefault(node["parent"], []).append(node)
    out = []

    def walk(parent):
        for node in sorted(children.get(parent, []), key=lambda n: -_num(n["values"].get("amount"))):
            out.append(node)
            walk(node["id"])

    walk(None)
    return out


def _compose_rows(rows, levels):
    nodes = report_engine.compose(rows, list(levels), _measures(), detail=False)
    total = next(n for n in nodes if n["kind"] == "total")
    groups = [n for n in nodes if n["kind"] == "group"]
    return groups, total


def compose(filters, group_by=None, columns_by=None) -> dict:
    """The report tree: `{"rows": [...], "total": {...}}`.

    `filters` are the report parameters (normalized by PRD-170 here), `group_by` the grouping levels (default
    item → item variant, at most 3), `columns_by` None or "month" (the figures of every month are added to every
    row as `months[<yyyy-mm>]`, the list of the months is `months`). A row is `{"id", "parent", "level", "label",
    "values", "drill"}`; the `values` hold the ten figures of the report.
    """
    from beeone_app.sales.report.sales_report import filters as report_filters

    levels = check_group_by(group_by)
    if columns_by and columns_by not in COLUMNS_BY:
        frappe.throw(_("Поперечне групування допускає лише місяць"))
    filters = frappe._dict(report_filters.normalize(filters))
    register_filter = report_filters.to_register_filter(filters)
    qty_divisor, money_factor = _display_factors(filters)

    in_report_units = filters.get("display_uom") == DISPLAY_UOM_REPORT
    rows = read_rows(register_filter, levels, columns_by, by_item=in_report_units)
    item_factors = None
    if in_report_units:
        from beeone_app.products.platform import report_units

        item_factors = {item: factor for item, (factor, _label) in report_units({r.get("item") for r in rows if r.get("item")}).items()}
    rows = _scale(rows, qty_divisor, money_factor, item_factors)
    groups, total = _compose_rows(rows, levels)
    total_amount = total["values"]["amount"]

    result = []
    for node in _sort(groups):
        result.append({**node, "values": _derive(node["values"], total_amount)})
    total_row = {**total, "values": _derive(total["values"], total_amount)}

    out = {"rows": result, "total": total_row["values"]}
    if columns_by:
        months = sorted({r["month"] for r in rows})
        by_id = {}
        for month in months:
            month_rows = [r for r in rows if r["month"] == month]
            month_groups, month_total = _compose_rows(month_rows, levels)
            for node in month_groups:
                by_id.setdefault(node["id"], {})[month] = _derive(node["values"], month_total["values"]["amount"])
            by_id.setdefault("total", {})[month] = _derive(month_total["values"], month_total["values"]["amount"])
        for row in result:
            row["months"] = by_id.get(row["id"], {})
        out["months"] = months
        out["total_months"] = by_id.get("total", {})
    return out
