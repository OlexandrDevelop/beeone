"""PRD-013 report structure: Sales Report (1C: Отчет «Продажи»).

Defines the filter and column contract only; the aggregation over the
Sales Register (parameter behavior, grouping, variants, drill-down) belongs
to the behavior tasks (PRD-170..173).
"""

from copy import deepcopy

FILTERS = [{'fieldname': 'date_from', 'label': 'Period From', 'fieldtype': 'Date', 'reqd': 1},
 {'fieldname': 'date_to', 'label': 'Period To', 'fieldtype': 'Date', 'reqd': 1, 'default': 'Today'},
 {'fieldname': 'organization',
  'label': 'Organization',
  'fieldtype': 'MultiSelectList',
  'options': 'Organization'},
 {'fieldname': 'counterparty',
  'label': 'Customer',
  'fieldtype': 'MultiSelectList',
  'options': 'Counterparty'},
 {'fieldname': 'counterparty_group',
  'label': 'Customer Group',
  'fieldtype': 'Link',
  'options': 'Counterparty'},
 {'fieldname': 'item', 'label': 'Item', 'fieldtype': 'MultiSelectList', 'options': 'Item'},
 {'fieldname': 'category',
  'label': 'Item Category',
  'fieldtype': 'Link',
  'options': 'Item Category'},
 {'fieldname': 'warehouse',
  'label': 'Warehouse',
  'fieldtype': 'MultiSelectList',
  'options': 'Business Unit'},
 {'fieldname': 'department',
  'label': 'Department',
  'fieldtype': 'Link',
  'options': 'Business Unit'},
 {'fieldname': 'responsible', 'label': 'Responsible', 'fieldtype': 'Link', 'options': 'Employee'},
 {'fieldname': 'business_line',
  'label': 'Business Line',
  'fieldtype': 'Link',
  'options': 'Business Line'},
 {'fieldname': 'customer_order',
  'label': 'Customer Order',
  'fieldtype': 'Link',
  'options': 'Customer Order'},
 {'fieldname': 'discount_card',
  'label': 'Discount Card',
  'fieldtype': 'Link',
  'options': 'Discount Card'},
 {'fieldname': 'display_currency',
  'label': 'Display Currency',
  'fieldtype': 'Link',
  'options': 'Currency'},
 {'fieldname': 'display_uom',
  'label': 'Display Unit',
  'fieldtype': 'Select',
  'options': 'Базова\nДля звітів',
  'default': 'Базова'},
 {'fieldname': 'show_vat', 'label': 'Show VAT', 'fieldtype': 'Check', 'default': '1'},
 {'fieldname': 'show_profit',
  'label': 'Show Cost and Profit',
  'fieldtype': 'Check',
  'default': '1'},
 {'fieldname': 'include_returns', 'label': 'Include Returns', 'fieldtype': 'Check', 'default': '1'}]

COLUMNS = [{'fieldname': 'qty', 'label': 'Quantity', 'fieldtype': 'Float', 'width': 110, 'precision': 3},
 {'fieldname': 'amount',
  'label': 'Amount Excl VAT',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'vat_amount',
  'label': 'VAT Amount',
  'fieldtype': 'Currency',
  'width': 120,
  'precision': 2},
 {'fieldname': 'amount_with_vat',
  'label': 'Amount Incl VAT',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'discount_amount',
  'label': 'Discount',
  'fieldtype': 'Currency',
  'width': 120,
  'precision': 2},
 {'fieldname': 'cost', 'label': 'Cost', 'fieldtype': 'Currency', 'width': 130, 'precision': 2},
 {'fieldname': 'gross_profit',
  'label': 'Gross Profit',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'margin_percent',
  'label': 'Margin, %',
  'fieldtype': 'Percent',
  'width': 110,
  'precision': 1},
 {'fieldname': 'avg_price',
  'label': 'Average Price',
  'fieldtype': 'Currency',
  'width': 120,
  'precision': 2},
 {'fieldname': 'share_percent',
  'label': 'Share, %',
  'fieldtype': 'Percent',
  'width': 100,
  'precision': 1}]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


REPORT = "Sales Report"
DIMENSION_LABELS = {
    "counterparty": "Customer",
    "contract": "Contract",
    "item": "Item",
    "item_variant": "Item Variant",
    "batch": "Batch",
    "warehouse": "Warehouse",
    "department": "Department",
    "responsible": "Responsible",
    "business_line": "Business Line",
    "sales_document": "Sales Document",
    "customer_order": "Customer Order",
    "item_group": "Item Group",
    "month": "Month",
    "quarter": "Quarter",
    "year": "Year",
    "day": "Day",
}


def get_report_structure(filters=None):
    """The tab «Структура» (beeone report_variants): the grouping dimensions of the Sales Register (default Item →
    Item Variant, at most 3 levels) and the resources quantity / amount, VAT / amount with VAT, cost / gross
    profit."""
    from beeone_app.administration.report import report_structure
    from beeone_app.sales.report.sales_report import compose as report_compose

    return report_structure.build(
        dimensions=[(k, DIMENSION_LABELS[k]) for k in report_compose.DIMENSIONS],
        default=list(report_compose.DEFAULT_GROUP_BY),
        max_levels=report_compose.MAX_LEVELS,
        resources=[
            ("qty_amount", "Quantity", ("qty", "Quantity"), ("amount", "Amount Excl VAT")),
            ("vat", "VAT Amount", ("vat_amount", "VAT Amount"), ("amount_with_vat", "Amount Incl VAT")),
            ("profit", "Cost", ("cost", "Cost"), ("gross_profit", "Gross Profit")),
        ],
    )


def _level_doctypes(levels):
    """{level: DocType} of the levels that are links of the Sales Register (item → Item, warehouse → Business Unit;
    the item group is the parent Item): the text of a group row is the title of the record, not its name."""
    import frappe

    from beeone_app.sales.report.sales_report import compose as report_compose

    meta = frappe.get_meta(report_compose.REGISTER)
    out = {}
    for level in levels:
        if level == "item_group":
            out[level] = "Item"
            continue
        df = meta.get_field(report_compose.REGISTER_DIMENSIONS.get(level) or "")
        if df and df.fieldtype == "Link" and df.options:
            out[level] = df.options
    return out


def _document_labels(rows, levels):
    """{"sales_document": {name: «Видаткова накладна БМ… від 04.11.2026»}} of the document groups (beeone presentation, as in
    1С), the kind of every document read from the register in one query."""
    import frappe
    from frappe.beeone.presentation import document_titles

    from beeone_app.sales.report.sales_report import compose as report_compose

    if "sales_document" not in levels:
        return {}
    at = levels.index("sales_document")
    names = list({row["label"] for row in rows if row["level"] == at and row["label"]})
    if not names:
        return {}
    kinds = dict(frappe.get_all(
        report_compose.REGISTER, filters={"sales_document": ["in", names]},
        fields=["sales_document", "sales_document_type"], distinct=True, as_list=True,
    ))
    titles = document_titles((kinds.get(n), n) for n in names)
    return {"sales_document": {n: titles.get((kinds.get(n), n), n) for n in names}}


def _data_row(row, label, level, fields, depth, kind):
    """A report row: the figures plus the service keys of the drill-down (`drill`) and the formatting (`tones`,
    `cost_marker`: the «⚠» mark and the hint of an uncalculated cost)."""
    from beeone_app.sales.report.sales_report import drilldown

    return {
        "group": label,
        "indent": level,
        "kind": kind,
        "drill": row.get("drill"),
        "tones": drilldown.tones(row, depth),
        "cost_marker": drilldown.uncosted_marker(row),
        **{f: row["values"].get(f) for f in fields},
    }


def execute(filters=None):
    """The report columns and the grouped rows (PRD-171 `compose`).

    The parameters are expected to be normalized (PRD-170 `filters.normalize`); an explicitly wrong period
    that bypassed the normalization is an error.
    """
    import frappe
    from frappe.beeone import report_tones
    from frappe.utils import getdate

    from beeone_app.sales.report.sales_report import compose as report_compose
    from beeone_app.sales.report.sales_report import filters as report_filters

    filters = frappe._dict(filters or {})
    if filters.get("date_from") and filters.get("date_to") and getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(frappe._(report_filters.PERIOD_ERROR))
    if filters.get("date_from") and filters.get("date_to"):
        report_filters.check_unit_types(filters)
    columns = report_filters.visible_columns(filters, get_columns())
    in_report_units = filters.get("display_uom") == report_compose.DISPLAY_UOM_REPORT
    if in_report_units:
        # T-3061: the quantity is in «Одиниця для звітів» of the item; the unit stands next to it (rows of an item)
        at = next((i for i, c in enumerate(columns) if c["fieldname"] == "qty"), -1) + 1
        columns = [*columns[:at], {"fieldname": "uom", "label": "Unit", "fieldtype": "Data", "width": 100}, *columns[at:]]
    if not (filters.get("date_from") and filters.get("date_to")):
        return columns, []

    from beeone_app.administration.report import report_structure

    structure = get_report_structure(filters)
    user_settings = report_structure.settings(REPORT)
    group_by = filters.get("group_by")
    if not group_by:
        # without a grouping in the filters the levels of the tab «Структура» (None: the default of the report)
        group_by = report_structure.chosen_levels(structure, user_settings) or group_by
    composed = report_compose.compose(filters, group_by, filters.get("columns_by"))
    fields = [c["fieldname"] for c in columns if c["fieldname"] != "uom"]
    depth = report_tones.depth(row["level"] for row in composed["rows"])
    levels = report_compose.check_group_by(group_by)
    label = report_structure.labeller(doctypes=_level_doctypes(levels), labels=_document_labels(composed["rows"], levels))
    data = []
    for row in composed["rows"]:
        key = levels[row["level"]] if row["level"] < len(levels) else None
        text = label(key, row["label"]) if key else row["label"]
        data.append(_data_row(row, text, row["level"], fields, depth, "group"))
        if in_report_units and key == "item":
            data[-1]["uom"] = report_compose.report_unit_label(row["label"])
    total = {"values": composed["total"], "drill": None, "level": 0}
    data.append(_data_row(total, frappe._("Total"), 0, fields, depth, "total"))
    group_column = {"fieldname": "group", "label": "Group", "fieldtype": "Data", "width": 260}
    return report_structure.stack([group_column, *columns], data, structure, user_settings)
