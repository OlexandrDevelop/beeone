"""Dated price list with dynamic types, variants, VAT, currencies and stock."""

from copy import deepcopy

import frappe

FILTERS = [{'fieldname': 'on_date', 'label': 'Date', 'fieldtype': 'Date', 'reqd': 1, 'default': 'Today'}, {'fieldname': 'price_types', 'label': 'Price Types', 'fieldtype': 'MultiSelectList', 'options': 'Price Type', 'reqd': 1}, {'fieldname': 'item_group', 'label': 'Item Group', 'fieldtype': 'Link', 'options': 'Item'}, {'fieldname': 'category', 'label': 'Category', 'fieldtype': 'Link', 'options': 'Item Category'}, {'fieldname': 'item_kind', 'label': 'Item Type', 'fieldtype': 'Select', 'options': '\nstock\nservice\nwork\noperation\nbundle'}, {'fieldname': 'only_with_price', 'label': 'Only With Price', 'fieldtype': 'Check', 'default': 1}, {'fieldname': 'only_in_stock', 'label': 'Only In Stock', 'fieldtype': 'Check', 'default': 0}, {'fieldname': 'warehouse', 'label': 'Warehouse', 'fieldtype': 'Link', 'options': 'Business Unit'}, {'fieldname': 'show_stock', 'label': 'Show Stock', 'fieldtype': 'Check', 'default': 0}, {'fieldname': 'show_images', 'label': 'Show Images', 'fieldtype': 'Check', 'default': 0}, {'fieldname': 'show_variants', 'label': 'Show Variants', 'fieldtype': 'Check', 'default': 1}, {'fieldname': 'report_currency', 'label': 'Report Currency', 'fieldtype': 'Link', 'options': 'Currency'}, {'fieldname': 'with_vat', 'label': 'Price With VAT', 'fieldtype': 'Select', 'options': '\nas_in_price_type\nwith_vat\nwithout_vat', 'default': 'as_in_price_type'}]

COLUMNS = [{'fieldname': 'item_code', 'label': 'Item Code', 'fieldtype': 'Data', 'width': 120}, {'fieldname': 'item_title', 'label': 'Item', 'fieldtype': 'Data', 'width': 250}, {'fieldname': 'sku', 'label': 'SKU', 'fieldtype': 'Data', 'width': 120}, {'fieldname': 'uom', 'label': 'UOM', 'fieldtype': 'Link', 'width': 90, 'options': 'UOM'}, {'fieldname': 'stock', 'label': 'Stock', 'fieldtype': 'Float', 'width': 110}]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


REPORT = "Price List"
DETAIL = "item"
# the price columns price_1 .. price_n of the chosen price types; the resource takes the ones shown
MAX_PRICE_PARTS = 20


def get_report_structure(filters=None):
    """The tab «Структура»: the levels are the item group, the category, the item type and the unit; the item (the
    default: the price list without groups) is the row itself. Resource: the prices of the chosen price types one
    under another (the labels are the titles of the types)."""
    import frappe

    from beeone_app.administration.report import report_structure

    return report_structure.build(
        dimensions=[
            ("item_group", "Item Group"), ("category", "Category"), ("item_type", "Item Type"), ("uom", "UOM"),
            (DETAIL, "Item"),
        ],
        default=[DETAIL],
        resources=[{
            "key": "prices",
            "label": frappe._("Prices"),
            "parts": [{"key": f"price_{i}", "label": None} for i in range(1, MAX_PRICE_PARTS + 1)],
        }],
    )


@frappe.whitelist()
def default_price_types():
    """The price types the report opens with (docs/ціноутворення/прайс-лист.md «Види цін»): the sale price type of
    the user, else the main sale price type of the settings, else the first sale price type that is not disabled."""
    from beeone_app.company.settings import get_setting

    readable = set(frappe.get_list("Price Type", filters={"disabled": 0}, pluck="name", limit_page_length=0))
    for name in (
        frappe.db.get_value("User Default", {"user": frappe.session.user}, "sale_price_type"),
        get_setting("default_sales_price_type"),
    ):
        if name and name in readable:
            return [name]
    first = frappe.get_list("Price Type", filters={"disabled": 0, "for_sale": 1}, pluck="name", order_by="title asc", limit=1)
    return first


def execute(filters=None):
    """Dated price slices with variants, dynamic types, VAT and currency conversion.

    Read each register once; avoid a database query per item/price-type cell.
    """
    import json
    from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
    import frappe
    from frappe.utils import cint, getdate, flt
    from beeone_app.sales.doctype.customer_order.pricing import _currency_rate, ROUNDING_STEPS

    filters = frappe._dict(filters or {})
    selected = filters.price_types or []
    if isinstance(selected, str):
        try:
            selected = json.loads(selected)
        except ValueError:
            selected = [p.strip() for p in selected.split(",") if p.strip()]
    if not isinstance(selected, list):
        selected = [selected]
    types = {r.name: r for r in frappe.get_list("Price Type", fields=["name", "title", "currency",
        "amount_includes_vat", "is_dynamic", "base_source", "base_price_type", "markup_percent", "rounding_method", "round_up"],
        limit_page_length=0)}
    # docs/ціноутворення/прайс-лист.md «Види цін»: the form fills the main sale price type; the run without one is refused
    if not selected:
        selected = default_price_types()
    if not selected:
        frappe.throw("Виберіть хоч один вид цін")
    if cint(filters.only_in_stock) and not filters.warehouse:
        frappe.throw("Вкажіть склад")
    selected = list(dict.fromkeys(selected))
    missing = next((p for p in selected if p not in types), None)
    if missing:
        frappe.throw(f"Вид цін „{missing}“ не знайдено")
    day = getdate(filters.on_date or frappe.utils.nowdate())
    end = f"{day} 23:59:59.999999"
    item_filters = {"is_group": 0, "disabled": 0}
    for key, field in (("item_group", "parent_item"), ("category", "category"), ("item_kind", "item_type")):
        if filters.get(key):
            item_filters[field] = filters[key]
    items = frappe.get_list("Item", filters=item_filters, fields=["name", "item_code", "item_name",
        "stock_uom", "sku", "vat_rate", "image", "parent_item", "category", "item_type"], order_by="item_name",
        limit_page_length=0)
    prices = frappe.get_list("Item Price", filters={"period": ["<=", end]},
        fields=["item", "item_variant", "price_type", "price", "conversion_factor"],
        order_by="period desc, creation desc, name desc", limit_page_length=0)
    latest = {}
    variants = {}
    for row in prices:
        variant = row.item_variant or ""
        latest.setdefault((row.item, variant, row.price_type), row)
        if variant:
            variants.setdefault(row.item, set()).add(variant)
    rates = {r.name: Decimal(str(r.rate or 0)) for r in
             frappe.get_list("VAT Rate", fields=["name", "rate"], limit_page_length=0)}
    exchange = {}
    def currency_value(currency):
        if currency not in exchange:
            rate, multiple = _currency_rate(currency, day)
            exchange[currency] = rate / multiple
        return exchange[currency]
    cache = {}
    from beeone_app.pricing import engine

    # the price types counted from the last purchase price (1С «ТТВ»): the purchases of all the items in one query
    purchases = engine.last_purchase([i.name for i in items], day) \
        if any(types[k].is_dynamic and types[k].base_source == "last_purchase" for k in selected) else {}
    def price(item, variant, kind, vat, chain=()):
        key = (item, variant, kind)
        if key in cache:
            return cache[key]
        if kind in chain or kind not in types:
            frappe.throw(frappe._("Invalid price type dependency"))
        settings = types[kind]
        if settings.is_dynamic and settings.base_source == "last_purchase":
            found = purchases.get(item)
            value = None
            if found:
                base = engine.with_vat(found[0], found[1], settings.amount_includes_vat, vat)
                value = engine.round_price(base * (1 + engine.markup(kind, item, settings.markup_percent) / 100), settings)
        elif settings.is_dynamic and settings.base_price_type:
            base_type = settings.base_price_type
            value = price(item, variant, base_type, vat, (*chain, kind))
            if value is not None:
                if bool(types[base_type].amount_includes_vat) != bool(settings.amount_includes_vat):
                    factor = 1 + vat / 100
                    value = value / factor if types[base_type].amount_includes_vat else value * factor
                if types[base_type].currency != settings.currency:
                    value *= currency_value(types[base_type].currency) / currency_value(settings.currency)
                value *= 1 + engine.markup(kind, item, settings.markup_percent) / 100
                step = ROUNDING_STEPS.get(settings.rounding_method or "step_0_01", Decimal("0.01"))
                value = (value / step).quantize(Decimal(1), rounding=ROUND_CEILING if settings.round_up else ROUND_HALF_UP) * step
        else:
            found = latest.get(key) or latest.get((item, "", kind))
            value = Decimal(str(found.price)) / Decimal(str(found.conversion_factor or 1)) if found else None
        cache[key] = value
        return value
    stock = {}
    need_stock = cint(filters.show_stock) or cint(filters.only_in_stock) or filters.warehouse
    if need_stock:
        stock_filters = {"posting_date": ["<=", day]}
        if filters.warehouse:
            stock_filters["warehouse"] = filters.warehouse
        for row in frappe.get_list("Stock", filters=stock_filters,
            fields=["item", "item_variant", "direction", "qty"], limit_page_length=0):
            key = (row.item, row.item_variant or "")
            stock[key] = stock.get(key, 0) + flt(row.qty) * (-1 if row.direction == "expense" else 1)
    columns = [c for c in get_columns() if c["fieldname"] != "stock" or need_stock]
    if cint(filters.show_variants):
        columns.append(dict(fieldname="item_variant", label=frappe._("Item Variant"), fieldtype="Link", options="Item Variant"))
    if cint(filters.show_images):
        columns.append(dict(fieldname="image", label=frappe._("Image"), fieldtype="Image"))
    for i, kind in enumerate(selected, 1):
        columns.append(dict(fieldname=f"price_{i}", label=types[kind].title or kind, fieldtype="Currency", precision=2))
    rows = []
    for item in items:
        choices = sorted(variants.get(item.name) or {""}) if cint(filters.get("show_variants", 1)) else [""]
        for variant in choices:
            quantity = stock.get((item.name, variant), 0) if variant else sum(v for (name, _), v in stock.items() if name == item.name)
            if cint(filters.only_in_stock) and quantity <= 0:
                continue
            row = dict(item=item.name, item_code=item.item_code, item_title=item.item_name, sku=item.sku,
                       uom=item.stock_uom, item_variant=variant or None, stock=flt(quantity, 6), image=item.image,
                       item_group=item.parent_item, category=item.category, item_type=item.item_type)
            found_price = False
            vat = rates.get(item.vat_rate, Decimal(0))
            for i, kind in enumerate(selected, 1):
                value = price(item.name, variant, kind, vat)
                if value is not None:
                    found_price = True
                    target_currency = filters.report_currency or types[kind].currency
                    if target_currency != types[kind].currency:
                        value *= currency_value(types[kind].currency) / currency_value(target_currency)
                    presentation = filters.with_vat or "as_in_price_type"
                    if presentation != "as_in_price_type" and bool(types[kind].amount_includes_vat) != (presentation == "with_vat"):
                        factor = 1 + vat / 100
                        value = value / factor if types[kind].amount_includes_vat else value * factor
                row[f"price_{i}"] = float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if value is not None else None
            if found_price or not cint(filters.get("only_with_price", 1)):
                rows.append(row)
    from beeone_app.administration.report import report_structure

    return report_structure.apply_list(
        REPORT, get_report_structure(filters), columns, rows, ("stock",), detail=DETAIL,
        label=report_structure.labeller(doctypes={"item_group": "Item", "category": "Item Category"}),
        value=lambda row, key: " ".join(v for v in (row.get("item_title"), row.get("item_variant")) if v)
        if key == DETAIL else row.get(key),
        precision={"stock": 6},
    )
