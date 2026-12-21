# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""SKL-079 report structure: Stock Balance Report (1C: «Відомість по запасах»).

Source of truth: docs/склад/звіт-залишки-запасів.md. Defines the parameters, their defaults and
behaviour (form handlers, FND-004), the grouping dimensions and the server checks. The measures
(columns, rows, SKL-080 below), the variants, drill-down and layout are SKL-081.
"""

import frappe
from frappe.utils import getdate, today

from frappe.beeone import report_tones
from frappe.beeone import report_variants

from beeone_app.administration.report import registrar_level
from beeone_app.core.forms import on_change, on_create

DOCTYPE = "Stock Balance Report"
REPORT = "Stock Balance Report"
COST_RIGHT = "Бачити собівартість"
STORAGE_TYPES = ("warehouse", "retail_store")
DISPLAY_UOM_BASE = "Базова"
DISPLAY_UOM_STORAGE = "Для звітів"
DISPLAY_UOM_VALUES = (DISPLAY_UOM_BASE, DISPLAY_UOM_STORAGE)

# Grouping dimensions (docs "Групування"): up to 3 levels, the order is the user's.
GROUP_DIMENSIONS = ("organization", "warehouse", "category", "item", "item_variant", "batch", "registrar")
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
    from beeone_app.company.settings import is_enabled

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
# The balances are labelled with their date (docs "Колонки"): the opening one at the start of date_from, the closing
# one at the end of date_to.
DATED_LABELS = {
    "opening_qty": ("Balance on {0}", "date_from"),
    "closing_qty": ("Balance on {0}", "date_to"),
    "opening_cost": ("Cost on {0}", "date_from"),
    "closing_cost": ("Cost on {0}", "date_to"),
}
DIMENSION_LABELS = {
    "organization": "Organization",
    "warehouse": "Warehouse",
    "category": "Item Category",
    "item": "Item",
    "item_variant": "Item Variant",
    "batch": "Batch",
    "registrar": "Документ-реєстратор",
}
# Resources of the layout «one under another» (docs "Структура"): the quantity and the cost of a measure.
RESOURCES = (
    ("opening", "opening_qty", "opening_cost"),
    ("receipt", "receipt_qty", "receipt_cost"),
    ("expense", "expense_qty", "expense_cost"),
    ("closing", "closing_qty", "closing_cost"),
)


def measure_label(fieldname, filters=None):
    """The label of a measure column; a balance carries its date («Залишок на 01.11.2026»)."""
    filters = frappe._dict(filters or {})
    if fieldname in DATED_LABELS:
        text, key = DATED_LABELS[fieldname]
        if filters.get(key):
            return frappe._(text).format(getdate(filters.get(key)).strftime("%d.%m.%Y"))
    # «Expense» has other translations in other modules (finance «Витрати»): the stock one is «Витрата»
    return frappe._(MEASURE_LABELS[fieldname], context="inventory" if fieldname == "expense_qty" else None)


def get_report_structure(filters=None):
    """The tab «Структура» (beeone report_variants): the grouping dimensions and the resources quantity / cost."""
    return {
        "dimensions": [{"key": k, "label": frappe._(DIMENSION_LABELS[k])} for k in GROUP_DIMENSIONS],
        "default": list(DEFAULT_GROUPING),
        "max_levels": MAX_GROUP_LEVELS,
        "resources": [
            {
                "key": key,
                "label": measure_label(qty, filters),
                "parts": [{"key": qty, "label": frappe._("Quantity")}, {"key": cost, "label": frappe._("Cost")}],
            }
            for key, qty, cost in RESOURCES
        ],
    }


def get_columns(filters=None):
    filters = frappe._dict(filters or {})
    show_cost = filters.get("show_cost", 1)
    show_reserve = filters.get("show_reserve", 1)

    def column(fieldname):
        is_cost = fieldname.endswith("_cost")
        return {
            "fieldname": fieldname,
            "label": measure_label(fieldname, filters),
            "fieldtype": "Currency" if is_cost else "Float",
            "precision": COST_PRECISION if is_cost else QTY_PRECISION,
            "width": 130,
        }

    names = list(QTY_MEASURES)
    if show_reserve:
        names += RESERVE_MEASURES
    if show_cost:
        names += (*COST_MEASURES, "avg_cost")
    if filters.get("measures"):
        names = [n for n in names if n in filters.measures]
    head = [{"fieldname": "group", "label": "Group", "fieldtype": "Data", "width": 260}]
    if filters.get("display_uom") == DISPLAY_UOM_STORAGE:
        # T-3061: the quantities are in «Одиниця для звітів» of the item, the unit stands next to them (rows of an item)
        head.append({"fieldname": "uom", "label": "Unit", "fieldtype": "Data", "width": 100})
    return head + [column(n) for n in names]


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
        """Sum of the stored (signed) `field` of the movements of `direction` in the period or before it; the
        sum of an expense is negative."""
        return (
            "coalesce(sum(case when s.`direction` = %(" + direction + ")s and "
            + ("s.`posting_date` >= %(date_from)s" if period else "s.`posting_date` < %(date_from)s")
            + f" then s.`{field}` else 0 end), 0)"
        )

    values["receipt"], values["expense"] = "receipt", "expense"
    # «Документ-реєстратор» among the levels: the movements of the period by their documents (registrar_level)
    by_registrar = "registrar" in (filters.get("grouping") or [])
    registrar_select = f", {registrar_level.select_sql()}" if by_registrar else ""
    registrar_group = f", {registrar_level.group_sql()}" if by_registrar else ""
    reserved = "(coalesce(s.`customer_order`, '') != '' or coalesce(s.`production_order`, '') != '')"
    sql = f"""
        select s.`organization`, s.`warehouse`, s.`item`, s.`item_variant`, s.`batch`, i.`category` as category,
            i.`item_name` as item_name,
            {part("qty", "receipt", False)} + {part("qty", "expense", False)} as opening_qty,
            {part("qty", "receipt", True)} as receipt_qty,
            -{part("qty", "expense", True)} as expense_qty,
            {part("amount", "receipt", False)} + {part("amount", "expense", False)} as opening_cost,
            {part("amount", "receipt", True)} as receipt_cost,
            -{part("amount", "expense", True)} as expense_cost,
            coalesce(sum(case when {reserved} then (s.`qty`) else 0 end), 0) as reserve_qty{registrar_select}
        from `tabStock` s left join `tabItem` i on i.`name` = s.`item`
        where {where}
        group by s.`organization`, s.`warehouse`, s.`item`, s.`item_variant`, s.`batch`, i.`category`, i.`item_name`{registrar_group}
    """
    return frappe.db.sql(sql, values, as_dict=True)


def _report_factors(items):
    """Base units in «Одиниця для звітів» of the item (T-3061); 1 when the field is empty."""
    from beeone_app.products.platform import report_units

    return {item: factor for item, (factor, _label) in report_units(items).items()}


def _finish(row):
    """Derived measures; they are recomputed from the sums at every level (the average is never summed)."""
    row["closing_qty"] = row["opening_qty"] + row["receipt_qty"] - row["expense_qty"]
    row["free_qty"] = row["closing_qty"] - row["reserve_qty"]
    row["closing_cost"] = row["opening_cost"] + row["receipt_cost"] - row["expense_cost"]
    row["avg_cost"] = row["closing_cost"] / row["closing_qty"] if row["closing_qty"] else 0
    return row


def _finish_avg(row):
    row["free_qty"] = row["closing_qty"] - row["reserve_qty"]
    row["avg_cost"] = row["closing_cost"] / row["closing_qty"] if row["closing_qty"] else 0
    return row


def _details(filters):
    rows = [dict(r) for r in _query(filters)]
    factors = _report_factors({r["item"] for r in rows}) if filters.display_uom == DISPLAY_UOM_STORAGE else {}
    rate = 1.0
    if filters.get("display_currency"):
        from beeone_app.company import currency_rates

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
    """Nested rows: a group row carries the sums of its children, the leaf level is the last grouping level.
    A row keeps the dimensions of its path (`path`) for the drill-down."""
    out = []

    def add(rows, depth, path):
        if depth == len(levels):
            return
        dimension = levels[depth]
        buckets = {}
        for row in rows:
            buckets.setdefault(row.get(dimension) or "", []).append(row)
        if dimension == registrar_level.KEY:
            ordered = sorted(buckets, key=lambda v: registrar_level.moment(buckets[v]))
        else:
            ordered = sorted(buckets, key=lambda v: (_label(dimension, v, names) or "").lower())
        siblings = []
        for value in ordered:
            members = buckets[value]
            node = {name: sum(m[name] for m in members) for name in BASE_MEASURES}
            _finish(node)
            node["group"] = _label(dimension, value, names) or frappe._("Not specified")
            node["indent"] = depth
            node["path"] = {**path, dimension: value} if value else dict(path)
            node["dimension"] = dimension
            if dimension == registrar_level.KEY:
                node["group"] = names.get((dimension, value)) or node["group"]
                node["bo_document"] = registrar_level.document(value, node["group"])
                siblings.append(node)
            out.append(node)
            add(members, depth + 1, node["path"])
        # the balances of the documents run, as in 1C: the opening of a document is the closing of the one before
        registrar_level.run_balances(siblings, (("opening_qty", "receipt_qty", "expense_qty", "closing_qty"),
                                                ("opening_cost", "receipt_cost", "expense_cost", "closing_cost")), _finish_avg)

    add(details, 0, {})
    return out


def _display_names(details, levels):
    names = {}
    if registrar_level.KEY in levels:
        found = registrar_level.titles({r.get(registrar_level.KEY) or "" for r in details})
        names.update({(registrar_level.KEY, k): v for k, v in found.items()})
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
    if filters.get("negative_only"):
        details = [r for r in details if r["closing_qty"] < 0]
    levels = list(filters.grouping)
    names = _display_names(details, levels)
    item_names = {r["item"]: r.get("item_name") for r in details}
    for row in details:
        row["_sort"] = item_names.get(row["item"]) or row["item"]
    details.sort(key=lambda r: (r["_sort"] or "").lower())
    data = _build_tree(details, levels, names)
    if filters.display_uom == DISPLAY_UOM_STORAGE:
        from beeone_app.products.platform import report_units

        units = report_units({r["item"] for r in details})
        for row in data:
            if row.get("dimension") == "item" and row["path"].get("item") in units:
                row["uom"] = units[row["path"]["item"]][1]
    depth = report_tones.depth(row["indent"] for row in data)
    for row in data:
        for name in (*QTY_MEASURES, *RESERVE_MEASURES):
            row[name] = round(row[name], QTY_PRECISION)
        for name in (*COST_MEASURES, "avg_cost"):
            row[name] = round(row[name], COST_PRECISION)
        _decorate(row, filters, depth)
        if not filters.show_reserve:
            for name in RESERVE_MEASURES:
                row.pop(name)
        if not filters.show_cost:
            for name in (*COST_MEASURES, "avg_cost"):
                row.pop(name)
    return data


def apply_structure(filters, settings):
    """The tab «Структура» of the user's variant: the chosen levels replace the grouping of the report variant
    (a grouping given in the filters stays)."""
    if not filters.get("_grouping_given") and settings["groupings"]:
        filters.grouping = report_variants.resolve_groupings(get_report_structure(filters), settings)
    return filters


def execute(filters=None):
    """Columns and rows of the chosen variant; the header and the self-check violations go to the message."""
    filters = frappe._dict(filters or {})
    given = bool(filters.get("grouping"))
    filters = apply_variant(validate_filters(filters))
    filters._grouping_given = given
    # a platform without the tab «Структура» (beeone before T-2533) builds the report as before
    current = getattr(report_variants, "current_settings", None)
    settings = current(REPORT) if current else {"groupings": [], "resource_layout": "stacked", "hidden_resources": []}
    filters = apply_structure(filters, settings)
    message = _report_message(filters)
    # the control relations of the docs («Перевірка правильності») run on demand (filter self_check, or site config
    # beeone_report_self_check), not on every opening of the report by every user
    violations = self_check(filters) if (filters.get("self_check") or frappe.conf.get("beeone_report_self_check")) else []
    if violations:
        message += "<br>" + "<br>".join(violations)
    columns, data = get_columns(filters), get_data(filters)
    columns, data = report_variants.apply_structure(columns, data, get_report_structure(filters), settings)
    if settings["resource_layout"] == "stacked":
        for row in data:
            targets = row.get("drill_targets") or {}
            for key, qty, _cost in RESOURCES:
                if qty in targets:
                    targets[key] = targets[qty]
    return columns, data, message


# ---- SKL-081: variants, drill-down, layout, self-check ----

NEGATIVE_TONE = "negative"
NO_COST_MARK = "⚠ без вартості"
REGISTRAR_RESERVATIONS_REPORT = "Stock Reservations Report"
REGISTRAR_WAREHOUSE_REPORT = "Warehouse Stock Report"
CHECK_TOLERANCE = 0.0005

# Report variants (docs "Варіанти звіту"): grouping, the measures shown (None = by the parameters) and the forced
# parameters. «Залишки на дату» has no turnovers, «Вартість запасів» only the closing sums, the diagnostics
# «Від'ємні залишки» keeps the rows with closing_qty < 0.
VARIANTS = {
    "Залишки на дату": {"grouping": ("warehouse", "item"), "on_date": 1,
                         "measures": ("closing_qty", "reserve_qty", "free_qty", "closing_cost", "avg_cost")},
    "Відомість за період": {"grouping": ("warehouse", "item", "item_variant"), "measures": None},
    "Вартість запасів": {"grouping": ("category", "item"), "needs_cost": 1,
                          "measures": ("closing_qty", "closing_cost", "avg_cost")},
    "Від'ємні залишки": {"grouping": ("warehouse", "item"), "negative_only": 1, "measures": None},
    "Залишки з резервом": {"grouping": ("item", "warehouse"), "needs_reserve": 1, "measures": None},
}
DEFAULT_VARIANT = "Відомість за період"

MESSAGE_VARIANT = "Невідомий варіант звіту"
MESSAGE_VARIANT_COST = "Варіант потребує права «Бачити собівартість»"
MESSAGE_VARIANT_RESERVE = "Варіант потребує опції «Резервування запасів»"
MESSAGE_SELF_FORMULA = "{0}: кінцевий залишок ({1}) не дорівнює початковий + прихід − видаток ({2})"
MESSAGE_SELF_WAREHOUSE = "Склад {0}: Σ кінцевих залишків ({1}) не дорівнює залишку регістру «Запаси» ({2})"
MESSAGE_SELF_RESERVE = "Σ резерву ({0}) не дорівнює Σ залишків регістру із замовленням ({1})"


def get_variants():
    return [
        {"name": name, "grouping": list(v["grouping"]), "on_date": v.get("on_date", 0),
         "measures": list(v["measures"]) if v["measures"] else None}
        for name, v in VARIANTS.items()
    ]


@frappe.whitelist()
def get_variant_list():
    return get_variants()


def apply_variant(filters):
    """A chosen variant sets the grouping, the measures and the period; an unavailable one is refused."""
    variant = filters.get("variant")
    if not variant:
        return filters
    if variant not in VARIANTS:
        frappe.throw(MESSAGE_VARIANT)
    spec = VARIANTS[variant]
    if spec.get("needs_cost") and not filters.show_cost:
        frappe.throw(MESSAGE_VARIANT_COST)
    if spec.get("needs_reserve"):
        if not reservation_enabled():
            frappe.throw(MESSAGE_VARIANT_RESERVE)
        filters.show_reserve = 1
    if spec.get("on_date"):
        filters.date_from = filters.date_to
    filters.grouping = list(spec["grouping"])
    filters.measures = list(spec["measures"]) if spec["measures"] else None
    filters.negative_only = 1 if spec.get("negative_only") else 0
    return filters


def _decorate(row, filters, depth):
    """Layout and drill-down metadata of a row: tones, the mark «⚠ без вартості», the drill targets."""
    row["tones"] = {n: NEGATIVE_TONE for n in (*QTY_MEASURES, *RESERVE_MEASURES, *COST_MEASURES, "avg_cost") if row[n] < 0}
    row["tones"]["_level"] = report_tones.step(row["indent"], depth)
    row["bold"] = 1 if row["indent"] == 0 else 0
    if filters.show_cost and row["closing_qty"] and not row["closing_cost"]:
        row["cost_mark"] = frappe._(NO_COST_MARK)
    path = row.pop("path")
    dimension = row.pop("dimension")
    row.update({f"drill_{k}": v for k, v in path.items() if v and k != registrar_level.KEY})
    row["drill_date_from"], row["drill_date_to"] = str(getdate(filters.date_from)), str(getdate(filters.date_to))
    if filters.get("organization") and "organization" not in path:
        row["drill_organization"] = ",".join(_as_list(filters.organization))
    if filters.get("warehouse") and "warehouse" not in path:
        row["drill_warehouse"] = ",".join(_as_list(filters.warehouse))
    row["drill_targets"] = {
        "receipt_qty": {"method": "get_registrars", "kind": "receipt"},
        "expense_qty": {"method": "get_registrars", "kind": "expense"},
        "reserve_qty": {"report": REGISTRAR_RESERVATIONS_REPORT},
    }
    if dimension == "warehouse":
        row["drill_targets"]["closing_qty"] = {"report": REGISTRAR_WAREHOUSE_REPORT}


def _report_message(filters):
    """Header of the report: the period, the warehouses and the other selections."""
    frm, to = getdate(filters.date_from), getdate(filters.date_to)
    parts = [frappe._("Period") + f": {frm.strftime('%d.%m.%Y')} — {to.strftime('%d.%m.%Y')}"]
    if filters.get("variant"):
        parts.append(frappe._("Report Variant") + f": {filters.variant}")
    for key, label, doctype in (("organization", "Organization", "Organization"), ("warehouse", "Warehouse", "Business Unit"),
                                ("item", "Item", "Item")):
        if filters.get(key):
            from frappe.desk.search import get_link_title

            names = [get_link_title(doctype, n) or n for n in _as_list(filters.get(key))]
            parts.append(frappe._(label) + ": " + ", ".join(names))
    for key, label in (("category", "Item Category"), ("item_variant", "Item Variant"), ("batch", "Batch")):
        if filters.get(key):
            parts.append(frappe._(label) + f": {filters.get(key)}")
    return "; ".join(parts)


# ---- drill-down (docs "Розшифровка") ----

@frappe.whitelist()
def get_registrars(kind, date_from, date_to, warehouse=None, item=None, item_variant=None, batch=None,
                   organization=None, category=None):
    """Drill-down of «Прихід»/«Видаток»: the registrar documents of the period filtered by the position."""
    if kind not in ("receipt", "expense"):
        frappe.throw(frappe._(MESSAGE_VARIANT))
    filters = {"direction": kind, "posting_date": ["between", [getdate(date_from), getdate(date_to)]]}
    for key, value in (("warehouse", warehouse), ("item", item), ("organization", organization)):
        selected = _as_list(value)
        if selected:
            filters[key] = ["in", selected]
    for key, value in (("item_variant", item_variant), ("batch", batch)):
        if value:
            filters[key] = value
    if category:
        filters["item"] = ["in", frappe.get_all("Item", filters={"category": category}, pluck="name")]
    return frappe.get_list(
        REGISTER,
        filters=filters,
        fields=["registrar_type", "registrar", "posting_date", "warehouse", "item", "item_variant", "batch", "qty", "amount"],
        order_by="posting_date asc, posting_time asc",
        limit_page_length=0,
    )


# ---- self-check (docs "Перевірка правильності") ----

def _register_sums(filters, extra, group):
    values = {}
    where = _condition(filters, values)
    sql = f"""select {group} as `key`, coalesce(sum(s.`qty`), 0) as qty
        from `tabStock` s left join `tabItem` i on i.`name` = s.`item` where {where}{extra} group by {group}"""
    return frappe.db.sql(sql, values, as_dict=True)


def self_check(filters):
    """Violations of the report against the register; an empty list is a pass.
    (The cost against the management register after the month close is a task of the finance.)"""
    filters = frappe._dict(filters or {})
    if "grouping" not in filters:
        filters = validate_filters(filters)
    base = frappe._dict({**filters, "grouping": ["warehouse", "item"], "only_nonzero": 0, "display_uom": DISPLAY_UOM_BASE,
                         "display_currency": None, "show_cost": 1 if has_cost_right() else 0,
                         "show_reserve": 1, "negative_only": 0, "measures": None})
    base.date_from = filters.date_from
    data = get_data(base)
    violations = []

    # closing = opening + receipt - expense on every level
    for row in data:
        expected = round(row["opening_qty"] + row["receipt_qty"] - row["expense_qty"], QTY_PRECISION)
        if abs(expected - row["closing_qty"]) > CHECK_TOLERANCE:
            violations.append(frappe._(MESSAGE_SELF_FORMULA).format(row["group"], row["closing_qty"], expected))

    # Σ closing by the warehouses = the balance of the register at date_to
    shown = {}
    for row in data:
        if row["indent"] == 0:
            shown[row["group"]] = row["closing_qty"]
    register = _register_sums(base, "", "s.`warehouse`")
    titles = _display_names([{"warehouse": r["key"]} for r in register], ["warehouse"])
    for row in register:
        name = titles.get(("warehouse", row["key"]), row["key"])
        value = round(float(row["qty"]), QTY_PRECISION)
        if abs(shown.get(name, 0.0) - value) > CHECK_TOLERANCE:
            violations.append(frappe._(MESSAGE_SELF_WAREHOUSE).format(name, shown.get(name, 0.0), value))

    # Σ reserve = Σ register balances tied to an order
    reserved = "(coalesce(s.`customer_order`, '') != '' or coalesce(s.`production_order`, '') != '')"
    in_register = sum(float(r["qty"]) for r in _register_sums(base, f" and {reserved}", "1"))
    in_report = sum(row["reserve_qty"] for row in data if row["indent"] == 0)
    if abs(round(in_register, QTY_PRECISION) - round(in_report, QTY_PRECISION)) > CHECK_TOLERANCE:
        violations.append(frappe._(MESSAGE_SELF_RESERVE).format(round(in_report, QTY_PRECISION), round(in_register, QTY_PRECISION)))
    return violations
