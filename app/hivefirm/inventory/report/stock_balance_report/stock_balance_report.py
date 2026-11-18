# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-079 report structure: Stock Balance Report (1C: «Відомість по запасах»).

Source of truth: docs/склад/звіт-залишки-запасів.md. Defines the parameters, their defaults and
behaviour (form handlers, FND-004), the grouping dimensions and the server checks. The measures
(columns, rows, SKL-080 below), the variants, drill-down and layout are SKL-081.
"""

import frappe
from frappe.utils import getdate, today

from hivefirm.core.forms import on_change, on_create

DOCTYPE = "Stock Balance Report"
COST_RIGHT = "Бачити собівартість"
STORAGE_TYPES = ("warehouse", "retail_store")
DISPLAY_UOM_BASE = "Базова"
DISPLAY_UOM_STORAGE = "Одиниця зберігання номенклатури"
DISPLAY_UOM_VALUES = (DISPLAY_UOM_BASE, DISPLAY_UOM_STORAGE)

# Grouping dimensions (docs "Групування"): up to 3 levels, the order is the user's.
GROUP_DIMENSIONS = ("organization", "warehouse", "category", "item", "item_variant", "batch")
DEFAULT_GROUPING = ("warehouse", "item", "item_variant")
MAX_GROUP_LEVELS = 3

MESSAGE_PERIOD_REQUIRED = "Вкажіть період звіту"
MESSAGE_PERIOD_ORDER = "Кінець періоду раніше за початок"
MESSAGE_ORGANIZATION = "Організація недоступна"
MESSAGE_WAREHOUSE = "Структурна одиниця не є складом або роздрібним магазином"
MESSAGE_VARIANT_BATCH = "Характеристика і партія доступні, лише якщо вибрано одну номенклатуру"
MESSAGE_DISPLAY_UOM = "Невірне значення «Одиниця показу»"
MESSAGE_GROUPING_LEVELS = "Групування: не більше 3 рівнів"
MESSAGE_GROUPING_DIMENSION = "Групування: недоступний вимір"


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        setattr(doc, key, value)


def _as_list(value):
    if not value:
        return []
    if isinstance(value, str):
        return [part for part in (p.strip() for p in value.replace("\n", ",").split(",")) if part]
    return list(value)


def get_default_filters():
    """Defaults: the current month to date, all flags on, base unit; the currency is the accounting one."""
    current = getdate(today())
    return {
        "date_from": current.replace(day=1),
        "date_to": current,
        "only_nonzero": 1,
        "show_cost": 1,
        "show_reserve": 1,
        "display_uom": DISPLAY_UOM_BASE,
    }


@on_create(DOCTYPE)
def on_create_stock_balance_report(doc):
    for key, value in get_default_filters().items():
        if not _get(doc, key):
            _set(doc, key, value)


@on_change(DOCTYPE, "date_from")
def on_change_date_from(doc, row=None):
    """A start later than the end moves the end to the start."""
    start, end = _get(doc, "date_from"), _get(doc, "date_to")
    if start and end and getdate(start) > getdate(end):
        _set(doc, "date_to", start)


@on_change(DOCTYPE, "date_to")
def on_change_date_to(doc, row=None):
    """The end of the period changes nothing else."""


@on_change(DOCTYPE, "warehouse")
def on_change_warehouse(doc, row=None):
    """A change of the warehouse does not change the item."""


@on_change(DOCTYPE, "item")
def on_change_item(doc, row=None):
    """The variant and the batch make sense for a single item only: they are cleared otherwise."""
    if len(expand_items(_get(doc, "item"))) != 1 and len(_as_list(_get(doc, "item"))) != 1:
        _set(doc, "item_variant", None)
        _set(doc, "batch", None)


def expand_items(items):
    """Item groups expand to their elements (the whole subtree); elements stay as they are."""
    result = []
    for name in _as_list(items):
        if frappe.db.get_value("Item", name, "is_group"):
            lft, rgt = frappe.db.get_value("Item", name, ["lft", "rgt"])
            result.extend(
                frappe.get_all("Item", filters={"lft": [">", lft], "rgt": ["<", rgt], "is_group": 0}, pluck="name")
            )
        else:
            result.append(name)
    return list(dict.fromkeys(result))


def has_cost_right(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or COST_RIGHT in frappe.get_roles(user)


def reservation_enabled():
    from hivefirm.company.settings import is_enabled

    return is_enabled("use_reservation")


def _user_permitted(doctype):
    """Names of the doctype the session user is restricted to (User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get(doctype)
    if not entries:
        return None
    return [entry.get("doc") for entry in entries]


def validate_grouping(grouping):
    """Up to 3 levels, each one of the available dimensions, no repeats."""
    levels = _as_list(grouping)
    if len(levels) > MAX_GROUP_LEVELS:
        frappe.throw(MESSAGE_GROUPING_LEVELS)
    if any(level not in GROUP_DIMENSIONS for level in levels) or len(set(levels)) != len(levels):
        frappe.throw(MESSAGE_GROUPING_DIMENSION)
    return levels or list(DEFAULT_GROUPING)


def validate_filters(filters):
    """Server check of the parameters; returns them with the effective show_cost / show_reserve."""
    filters = frappe._dict(filters or {})
    if not filters.get("date_from") or not filters.get("date_to"):
        frappe.throw(MESSAGE_PERIOD_REQUIRED)
    if getdate(filters.date_to) < getdate(filters.date_from):
        frappe.throw(MESSAGE_PERIOD_ORDER)

    for key, doctype, message in (("organization", "Organization", MESSAGE_ORGANIZATION),):
        allowed = _user_permitted(doctype)
        if allowed is not None and any(name not in allowed for name in _as_list(filters.get(key))):
            frappe.throw(message)

    warehouses = _as_list(filters.get("warehouse"))
    if warehouses:
        allowed = _user_permitted("Business Unit")
        if allowed is not None and any(name not in allowed for name in warehouses):
            frappe.throw(MESSAGE_WAREHOUSE)
        types = dict(
            frappe.db.get_all("Business Unit", filters={"name": ["in", warehouses]}, fields=["name", "unit_type"], as_list=True)
        )
        if any(types.get(name) not in STORAGE_TYPES for name in warehouses):
            frappe.throw(MESSAGE_WAREHOUSE)

    if filters.get("item"):
        filters.item = expand_items(filters.item)
    if (filters.get("item_variant") or filters.get("batch")) and len(filters.get("item") or []) != 1:
        frappe.throw(MESSAGE_VARIANT_BATCH)

    filters.display_uom = filters.get("display_uom") or DISPLAY_UOM_BASE
    if filters.display_uom not in DISPLAY_UOM_VALUES:
        frappe.throw(MESSAGE_DISPLAY_UOM)

    # Without the right the cost columns are silently dropped; without the option no reserve columns.
    filters.show_cost = 1 if filters.get("show_cost", 1) and has_cost_right() else 0
    filters.show_reserve = 1 if filters.get("show_reserve", 1) and reservation_enabled() else 0
    filters.grouping = validate_grouping(filters.get("grouping"))
    return filters


QTY_PRECISION = 3
COST_PRECISION = 2
REGISTER = "Stock"
QTY_MEASURES = ("opening_qty", "receipt_qty", "expense_qty", "closing_qty")
RESERVE_MEASURES = ("reserve_qty", "free_qty")
COST_MEASURES = ("opening_cost", "receipt_cost", "expense_cost", "closing_cost")
# The summable base measures; closing, free and the average are derived from them at every level.
BASE_MEASURES = ("opening_qty", "receipt_qty", "expense_qty", "reserve_qty", "opening_cost", "receipt_cost", "expense_cost")
MEASURE_LABELS = {
    "opening_qty": "Opening Balance",
    "receipt_qty": "Receipt",
    "expense_qty": "Expense",
    "closing_qty": "Closing Balance",
    "reserve_qty": "Reserved",
    "free_qty": "Free Balance",
    "opening_cost": "Opening Cost",
    "receipt_cost": "Receipt Cost",
    "expense_cost": "Expense Cost",
    "closing_cost": "Closing Cost",
    "avg_cost": "Average Cost",
}


def get_columns(filters=None):
    filters = frappe._dict(filters or {})
    show_cost = filters.get("show_cost", 1)
    show_reserve = filters.get("show_reserve", 1)

    def column(fieldname):
        is_cost = fieldname.endswith("_cost")
        return {
            "fieldname": fieldname,
            "label": MEASURE_LABELS[fieldname],
            "fieldtype": "Currency" if is_cost else "Float",
            "precision": COST_PRECISION if is_cost else QTY_PRECISION,
            "width": 130,
        }

    names = list(QTY_MEASURES)
    if show_reserve:
        names += RESERVE_MEASURES
    if show_cost:
        names += (*COST_MEASURES, "avg_cost")
    return [{"fieldname": "group", "label": "Group", "fieldtype": "Data", "width": 260}] + [column(n) for n in names]


def _condition(filters, values):
    """WHERE of the single register query: period end, filters and the row rights of the user."""
    from frappe.beeone.registers.rights import query_conditions

    conditions = ["s.`posting_date` <= %(date_to)s"]
    values["date_to"] = getdate(filters.date_to)
    values["date_from"] = getdate(filters.date_from)
    for key in ("organization", "warehouse", "item"):
        selected = _as_list(filters.get(key))
        if selected:
            values[key] = tuple(selected)
            conditions.append(f"s.`{key}` in %({key})s")
    for key in ("item_variant", "batch"):
        if filters.get(key):
            values[key] = filters.get(key)
            conditions.append(f"s.`{key}` = %({key})s")
    if filters.get("category"):
        values["category"] = filters.category
        conditions.append("i.`category` = %(category)s")
    rights = query_conditions(REGISTER)
    if rights:
        conditions.append(rights.replace("`tabStock`.", "s."))
    return " and ".join(conditions)


def _query(filters):
    """One pass over the register: the opening balance is everything before date_from (start of the day),
    the turnovers are sums over the period, the reserve is the balance of rows tied to an order."""
    values = {}
    where = _condition(filters, values)

    def part(field, direction, period):
        return (
            "coalesce(sum(case when s.`direction` = %(" + direction + ")s and "
            + ("s.`posting_date` >= %(date_from)s" if period else "s.`posting_date` < %(date_from)s")
            + f" then s.`{field}` else 0 end), 0)"
        )

    values["receipt"], values["expense"] = "receipt", "expense"
    reserved = "(coalesce(s.`customer_order`, '') != '' or coalesce(s.`production_order`, '') != '')"
    sql = f"""
        select s.`organization`, s.`warehouse`, s.`item`, s.`item_variant`, s.`batch`, i.`category` as category,
            i.`item_name` as item_name,
            {part("qty", "receipt", False)} - {part("qty", "expense", False)} as opening_qty,
            {part("qty", "receipt", True)} as receipt_qty,
            {part("qty", "expense", True)} as expense_qty,
            {part("amount", "receipt", False)} - {part("amount", "expense", False)} as opening_cost,
            {part("amount", "receipt", True)} as receipt_cost,
            {part("amount", "expense", True)} as expense_cost,
            coalesce(sum(case when {reserved} then (case when s.`direction` = 'receipt' then s.`qty` else -s.`qty` end) else 0 end), 0) as reserve_qty
        from `tabStock` s left join `tabItem` i on i.`name` = s.`item`
        where {where}
        group by s.`organization`, s.`warehouse`, s.`item`, s.`item_variant`, s.`batch`, i.`category`, i.`item_name`
    """
    return frappe.db.sql(sql, values, as_dict=True)


def _storage_factors(items):
    """Base units in one storage unit of the item (its first enabled «Одиниця виміру»); 1 when it has none."""
    if not items:
        return {}
    factors = {}
    for row in frappe.get_all(
        "Item UOM",
        filters={"item": ["in", list(items)], "disabled": 0},
        fields=["item", "conversion_factor"],
        order_by="creation asc, name asc",
    ):
        if row.item not in factors and row.conversion_factor:
            factors[row.item] = float(row.conversion_factor)
    return factors


def _finish(row):
    """Derived measures; they are recomputed from the sums at every level (the average is never summed)."""
    row["closing_qty"] = row["opening_qty"] + row["receipt_qty"] - row["expense_qty"]
    row["free_qty"] = row["closing_qty"] - row["reserve_qty"]
    row["closing_cost"] = row["opening_cost"] + row["receipt_cost"] - row["expense_cost"]
    row["avg_cost"] = row["closing_cost"] / row["closing_qty"] if row["closing_qty"] else 0
    return row


def _details(filters):
    rows = [dict(r) for r in _query(filters)]
    factors = _storage_factors({r["item"] for r in rows}) if filters.display_uom == DISPLAY_UOM_STORAGE else {}
    rate = 1.0
    if filters.get("display_currency"):
        from hivefirm.company import currency_rates

        found = currency_rates.require_rate(filters.display_currency, filters.date_to)
        rate = found["multiplicity"] / found["rate"]
    result = []
    for row in rows:
        for name in BASE_MEASURES:
            row[name] = float(row[name] or 0)
        if filters.get("only_nonzero") and not any(row[name] for name in BASE_MEASURES if name != "reserve_qty"):
            continue
        factor = factors.get(row["item"], 1.0)
        for name in BASE_MEASURES:
            if name.endswith("_qty"):
                row[name] /= factor
            else:
                row[name] *= rate
        result.append(_finish(row))
    return result


def _label(dimension, value, names):
    return names.get((dimension, value), value) if value else ""


def _build_tree(details, levels, names):
    """Nested rows: a group row carries the sums of its children, the leaf level is the last grouping level."""
    out = []

    def add(rows, depth):
        if depth == len(levels):
            return
        dimension = levels[depth]
        buckets = {}
        for row in rows:
            buckets.setdefault(row.get(dimension) or "", []).append(row)
        ordered = sorted(buckets, key=lambda v: (_label(dimension, v, names) or "").lower())
        for value in ordered:
            members = buckets[value]
            node = {name: sum(m[name] for m in members) for name in BASE_MEASURES}
            _finish(node)
            node["group"] = _label(dimension, value, names) or frappe._("Not specified")
            node["indent"] = depth
            out.append(node)
            add(members, depth + 1)

    add(details, 0)
    return out


def _display_names(details, levels):
    names = {}
    for dimension, doctype in (("item", "Item"), ("warehouse", "Business Unit"), ("organization", "Organization"), ("category", "Item Category")):
        if dimension not in levels:
            continue
        values = {r[dimension] for r in details if r.get(dimension)}
        if not values:
            continue
        title = frappe.get_meta(doctype).title_field or "name"
        for row in frappe.get_all(doctype, filters={"name": ["in", list(values)]}, fields=["name", title]):
            names[(dimension, row.name)] = row.get(title) or row.name
    return names


def get_data(filters):
    details = _details(filters)
    levels = list(filters.grouping)
    names = _display_names(details, levels)
    item_names = {r["item"]: r.get("item_name") for r in details}
    for row in details:
        row["_sort"] = item_names.get(row["item"]) or row["item"]
    details.sort(key=lambda r: (r["_sort"] or "").lower())
    data = _build_tree(details, levels, names)
    for row in data:
        for name in (*QTY_MEASURES, *RESERVE_MEASURES):
            row[name] = round(row[name], QTY_PRECISION)
        for name in (*COST_MEASURES, "avg_cost"):
            row[name] = round(row[name], COST_PRECISION)
        if not filters.show_reserve:
            for name in RESERVE_MEASURES:
                row.pop(name)
        if not filters.show_cost:
            for name in (*COST_MEASURES, "avg_cost"):
                row.pop(name)
    return data


def execute(filters=None):
    """Columns and the grouped rows of the register «Запаси» (SKL-080); the parameters are checked first."""
    filters = validate_filters(filters)
    return get_columns(filters), get_data(filters)
