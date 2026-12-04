# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-084 report structure: Stock Reservations Report (1C: «Запаси і резерви»).

Source of truth: docs/склад/звіт-резерви.md. Defines the parameters, their defaults and
behaviour (form handlers, FND-004), the grouping and the server checks. The measures
X
"""

import frappe
from frappe import _
from frappe.beeone.registers.query import balance
from frappe.utils import flt, getdate, today

from beeone_app.core.forms import on_create

DOCTYPE = "Stock Reservations Report"
STORAGE_TYPES = ("warehouse", "retail_store")
CLOSED_STATE_GROUPS = ("completed", "canceled")

# Grouping (docs "Групування"): rows Item → Warehouse → Order by default; no columns.
GROUP_DIMENSIONS = (
    "warehouse", "item", "item_variant", "batch", "customer_order", "counterparty", "responsible", "registrar",
)
DEFAULT_GROUPING = ("item", "warehouse", "customer_order")
SORT_ORDER = ("item", "order_date")

PRECISION = 3
STOCK_REGISTER = "Stock"
ORDERS_REGISTER = "Customer Orders Register"
EXCESS_NOTE = "⚠ надлишковий резерв"
NO_ORDER = "Без замовлення"

# Report variants (docs "Варіанти звіту"): name → grouping, extra parameters.
VARIANTS = {
    "За замовленнями": {"grouping": ("customer_order", "item"), "only_shortage": 0},
    "За номенклатурою": {"grouping": ("item", "customer_order"), "only_shortage": 0},
    "Нестача резерву": {"grouping": ("item", "customer_order"), "only_shortage": 1},
}
DEFAULT_VARIANT = "За номенклатурою"

MESSAGE_VARIANT = "Невідомий варіант звіту"
MESSAGE_DISABLED = "Резервування запасів вимкнено"
MESSAGE_DATE_REQUIRED = "Вкажіть дату звіту"
MESSAGE_ORGANIZATION = "Організація недоступна"
MESSAGE_WAREHOUSE = "Структурна одиниця не є складом або роздрібним магазином"
MESSAGE_ORDER_CLOSED = "Замовлення покупця не в відкритому стані"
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


def reservation_enabled():
    from beeone_app.company.settings import is_enabled

    return is_enabled("use_reservation")


def get_default_filters():
    """Defaults: today, not only the shortage."""
    return {"date": today(), "only_shortage": 0}


@on_create(DOCTYPE)
def on_create_stock_reservations_report(doc):
    for key, value in get_default_filters().items():
        if _get(doc, key) in (None, ""):
            _set(doc, key, value)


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


@frappe.whitelist()
def get_open_orders(txt=""):
    """Choice for «Замовлення покупця»: only orders whose state is not in the groups «Завершене»/«Скасоване»."""
    if not reservation_enabled():
        frappe.throw(MESSAGE_DISABLED)
    closed = frappe.get_all("Customer Order State", filters={"state_group": ["in", CLOSED_STATE_GROUPS]}, pluck="name")
    filters = {"docstatus": ["<", 2]}
    if closed:
        filters["order_state"] = ["not in", closed]
    if txt:
        filters["name"] = ["like", f"%{txt}%"]
    return frappe.get_list("Customer Order", filters=filters, fields=["name as value"], limit_page_length=50)


def validate_grouping(grouping):
    """Each level is one of the available dimensions, no repeats."""
    levels = _as_list(grouping)
    if any(level not in GROUP_DIMENSIONS for level in levels) or len(set(levels)) != len(levels):
        frappe.throw(MESSAGE_GROUPING_DIMENSION)
    return levels or list(DEFAULT_GROUPING)


def validate_filters(filters):
    """Server check of the parameters (RLS by organizations and warehouses); returns them normalised."""
    if not reservation_enabled():
        frappe.throw(MESSAGE_DISABLED)
    filters = frappe._dict(filters or {})
    filters.date = filters.get("date") or today()
    filters.only_shortage = 1 if filters.get("only_shortage") else 0

    allowed = _user_permitted("Organization")
    if allowed is not None and filters.get("organization") and filters.organization not in allowed:
        frappe.throw(MESSAGE_ORGANIZATION)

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

    orders = _as_list(filters.get("customer_order"))
    if orders:
        closed = frappe.get_all("Customer Order State", filters={"state_group": ["in", CLOSED_STATE_GROUPS]}, pluck="name")
        states = dict(
            frappe.db.get_all("Customer Order", filters={"name": ["in", orders]}, fields=["name", "order_state"], as_list=True)
        )
        if any(states.get(name) in closed for name in orders):
            frappe.throw(MESSAGE_ORDER_CLOSED)

    if filters.get("item"):
        filters.item = expand_items(filters.item)
    filters.grouping = validate_grouping(filters.get("grouping"))
    return filters


def get_variants():
    """Variants of the report with their grouping and the forced `only_shortage`."""
    return [
        {"name": name, "grouping": list(v["grouping"]), "only_shortage": v["only_shortage"]}
        for name, v in VARIANTS.items()
    ]


def apply_variant(filters):
    """A chosen variant sets the grouping and, for «Нестача резерву», `only_shortage`; explicit grouping wins otherwise."""
    variant = filters.get("variant")
    if not variant:
        return filters
    if variant not in VARIANTS:
        frappe.throw(MESSAGE_VARIANT)
    spec = VARIANTS[variant]
    filters.grouping = list(spec["grouping"])
    if spec["only_shortage"]:
        filters.only_shortage = 1
    return filters


def get_columns(filters=None):
    def number(fieldname, label):
        return {"fieldname": fieldname, "label": _(label), "fieldtype": "Float", "precision": PRECISION, "width": 120}

    return [
        {"fieldname": "group", "label": _("Group"), "fieldtype": "Data", "width": 240},
        {"fieldname": "customer_order", "label": _("Customer Order"), "fieldtype": "Link", "options": "Customer Order", "width": 160},
        number("demand_qty", "Demand (unshipped)"),
        number("reserved_qty", "Reserved"),
        number("shortage_qty", "Reserve Shortage"),
        number("free_qty", "Free Balance"),
        {"fieldname": "shipment_date", "label": _("Shipment Date"), "fieldtype": "Date", "width": 110},
        {"fieldname": "note", "label": _("Note"), "fieldtype": "Data", "width": 170},
    ]


def _order_scope(filters):
    """Orders selected by the order, counterparty and responsible parameters; None when none of them is set."""
    if not (filters.get("customer_order") or filters.get("counterparty") or filters.get("responsible")):
        return None
    conditions = {"docstatus": ["<", 2]}
    if filters.get("customer_order"):
        conditions["name"] = ["in", _as_list(filters.customer_order)]
    if filters.get("counterparty"):
        conditions["counterparty"] = filters.counterparty
    if filters.get("responsible"):
        conditions["responsible"] = filters.responsible
    return frappe.get_all("Customer Order", filters=conditions, pluck="name")


def _order_info(names):
    if not names:
        return {}
    rows = frappe.get_all(
        "Customer Order",
        filters={"name": ["in", list(names)]},
        fields=["name", "counterparty", "responsible", "shipment_date", "posting_date", "reserve_warehouse", "order_state"],
        limit_page_length=0,
    )
    return {row.name: row for row in rows}


def _register_filters(filters, scope, extra=None):
    result = dict(extra or {})
    if filters.get("organization"):
        result["organization"] = filters.organization
    if filters.get("item"):
        result["item"] = list(filters.item)
    if scope is not None:
        result["customer_order"] = scope or ["__none__"]
    return result


def _stock_balance(filters):
    """Stock balance at the end of the date by (warehouse, item, variant, batch, customer order, production order)."""
    query = _register_filters(filters, None)
    if filters.get("warehouse"):
        query["warehouse"] = _as_list(filters.warehouse)
    rows = balance(
        STOCK_REGISTER,
        at=filters.date,
        filters=query,
        group_by=["warehouse", "item", "item_variant", "batch", "customer_order", "production_order"],
        resources=["qty"],
    )
    return [row for row in rows if flt(row.get("qty"), PRECISION)]


def _demand_balance(filters, scope):
    rows = balance(
        ORDERS_REGISTER,
        at=filters.date,
        filters=_register_filters(filters, scope),
        group_by=["customer_order", "item", "item_variant"],
        resources=["qty"],
    )
    return [row for row in rows if flt(row.get("qty"), PRECISION)]


def _by_registrar(register, filters, query, dims):
    """The movements up to the date summed by `dims` and their document («Документ-реєстратор», registrar_level): the
    documents that made the balance."""
    from beeone_app.administration.report import registrar_level

    out = {}
    for row in frappe.get_all(
        register, filters={**query, "posting_date": ["<=", getdate(filters.date)]},
        fields=[*dims, "registrar_type", "registrar", "posting_date", "posting_time", "qty"], limit_page_length=0,
    ):
        reg = f"{row.registrar_type}{registrar_level.SEP}{row.registrar}"
        key = (*(row.get(d) for d in dims), reg)
        acc = out.setdefault(key, frappe._dict({**{d: row.get(d) for d in dims}, "registrar": reg, "qty": 0.0,
                                                "_reg_date": str(row.posting_date), "_reg_time": str(row.posting_time or "")}))
        acc.qty += flt(row.qty)
        acc._reg_date, acc._reg_time = min((acc._reg_date, acc._reg_time), (str(row.posting_date), str(row.posting_time or "")))
    return [r for r in out.values() if flt(r.qty, PRECISION)]


def build_records(filters):
    """Leaf records (warehouse, item, variant, batch, order) with demand, reserved, free and the order data."""
    scope = _order_scope(filters)
    stock = _stock_balance(filters)
    demand = _demand_balance(filters, scope)
    by_registrar = "registrar" in (filters.get("grouping") or [])
    if by_registrar:
        # «Документ-реєстратор»: the reserves and the demand by the documents that made them; the free balance has no document
        query = _register_filters(filters, None, {"customer_order": ["is", "set"]})
        if filters.get("warehouse"):
            query["warehouse"] = _as_list(filters.warehouse)
        stock = [r for r in stock if not r.get("customer_order")] + _by_registrar(
            STOCK_REGISTER, filters, query, ["warehouse", "item", "item_variant", "batch", "customer_order", "production_order"])
        demand = _by_registrar(ORDERS_REGISTER, filters, _register_filters(filters, scope), ["customer_order", "item", "item_variant"])
    if scope is not None:
        stock = [r for r in stock if not r.get("customer_order") or r.customer_order in scope]
    orders = _order_info({r.get("customer_order") for r in stock if r.get("customer_order")} | {r.customer_order for r in demand})

    records = {}

    def record(warehouse, item, variant, batch, order, source=None):
        reg = (source or {}).get("registrar") or ""
        key = (warehouse, item, variant or None, batch or None, order or None, reg)
        if key not in records:
            info = orders.get(order) or {}
            records[key] = {
                "warehouse": warehouse,
                "item": item,
                "item_variant": variant or None,
                "batch": batch or None,
                "customer_order": order or None,
                "counterparty": info.get("counterparty"),
                "responsible": info.get("responsible"),
                "order_date": info.get("posting_date"),
                "shipment_date": info.get("shipment_date"),
                "demand_qty": 0.0,
                "reserved_qty": 0.0,
                "free_qty": 0.0,
                "registrar": reg,
                "_reg_date": (source or {}).get("_reg_date"),
                "_reg_time": (source or {}).get("_reg_time"),
            }
        return records[key]

    reserved_keys = {}
    for row in stock:
        qty = flt(row.get("qty"), PRECISION)
        if row.get("customer_order"):
            record(row.warehouse, row.item, row.item_variant, row.batch, row.customer_order, row)["reserved_qty"] += qty
            reserved_keys.setdefault((row.customer_order, row.item, row.item_variant or None), []).append(row.warehouse)
        elif not row.get("production_order"):
            record(row.warehouse, row.item, row.item_variant, row.batch, None)["free_qty"] += qty

    # the register of orders has no warehouse: the demand goes to the warehouse of the order's reserve,
    # else to the first warehouse where the position is reserved
    for row in demand:
        info = orders.get(row.customer_order) or {}
        warehouses = reserved_keys.get((row.customer_order, row.item, row.item_variant or None)) or []
        warehouse = info.get("reserve_warehouse") or (warehouses[0] if warehouses else None)
        if warehouses and warehouse not in warehouses:
            warehouse = warehouses[0]
        if filters.get("warehouse") and warehouse not in _as_list(filters.warehouse):
            continue
        record(warehouse, row.item, row.item_variant, None, row.customer_order, row)["demand_qty"] += flt(row.qty, PRECISION)

    if scope is not None:
        items = {key[1] for key, rec in records.items() if rec["customer_order"]}
        for key in [k for k, rec in records.items() if not rec["customer_order"] and rec["item"] not in items]:
            del records[key]

    result = list(records.values())
    for rec in result:
        rec["shortage_qty"] = max(0.0, flt(rec["demand_qty"] - rec["reserved_qty"], PRECISION))
    return result


def _sort_key(dimension):
    def key(rec):
        if dimension == "registrar":
            from beeone_app.administration.report import registrar_level

            return registrar_level.moment([rec])
        if dimension == "customer_order":
            return (rec.get("order_date") is None, str(rec.get("order_date") or ""), rec.get("customer_order") or "")
        return (rec.get(dimension) is None, str(rec.get(dimension) or ""))

    return key


def _summarise(recs):
    dates = [r["shipment_date"] for r in recs if r.get("shipment_date")]
    row = {
        "demand_qty": flt(sum(r["demand_qty"] for r in recs), PRECISION),
        "reserved_qty": flt(sum(r["reserved_qty"] for r in recs), PRECISION),
        "shortage_qty": flt(sum(r["shortage_qty"] for r in recs), PRECISION),
        "free_qty": flt(sum(r["free_qty"] for r in recs), PRECISION),
        "shipment_date": min(dates) if dates else None,
    }
    row["tone"], row["note"] = _tone(row)
    return row


def _tone(row):
    """Shortage is red; a reserve above the demand is yellow with the mark."""
    if flt(row["shortage_qty"], PRECISION) > 0:
        return "tone-danger", None
    if flt(row["reserved_qty"], PRECISION) > flt(row["demand_qty"], PRECISION):
        return "tone-warning", _(EXCESS_NOTE)
    return None, None


TITLE_SOURCES = {"item": ("Item", "item_name"), "warehouse": ("Business Unit", "title")}


def _titles():
    """{dimension: {name: title}} of this request, filled by `prefetch_titles` (one query a DocType)."""
    if not hasattr(frappe.local, "_stock_reservation_titles"):
        frappe.local._stock_reservation_titles = {k: {} for k in TITLE_SOURCES}
    return frappe.local._stock_reservation_titles


def prefetch_titles(records):
    """The titles of all the items and warehouses of the records at once, not a query per group."""
    titles = _titles()
    if any(r.get("registrar") for r in records):
        from beeone_app.administration.report import registrar_level

        found = registrar_level.titles({r.get("registrar") or "" for r in records})
        found[""] = _("Без документа")
        titles.setdefault("registrar", {}).update(found)
    for dimension, (doctype, field) in TITLE_SOURCES.items():
        names = list({r.get(dimension) for r in records if r.get(dimension)} - set(titles[dimension]))
        if names:
            titles[dimension].update(
                dict(frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", field], as_list=True))
            )


def _label(dimension, value):
    if dimension == "registrar":
        return _titles().get("registrar", {}).get(value or "", value) or _("Без документа")
    if value is None:
        return _(NO_ORDER) if dimension == "customer_order" else "—"
    if dimension in TITLE_SOURCES:
        titles = _titles()[dimension]
        if value not in titles:
            doctype, field = TITLE_SOURCES[dimension]
            titles[value] = frappe.db.get_value(doctype, value, field)
        return titles[value] or value
    return value


def build_rows(filters, records):
    """The tree of groups by `filters.grouping`: group rows carry the sums, the deepest level is the result row."""
    levels = list(filters.grouping)
    rows = []
    prefetch_titles(records)

    def walk(recs, depth, path):
        dimension = levels[depth]
        groups = {}
        for rec in sorted(recs, key=_sort_key(dimension)):
            groups.setdefault(rec.get(dimension), []).append(rec)
        for value, members in groups.items():
            row = _summarise(members)
            row.update(
                {
                    "group": _label(dimension, value),
                    "indent": depth,
                    "has_value": 1,
                    "customer_order": value if dimension == "customer_order" else None,
                }
            )
            current = {**path, dimension: value}
            if dimension == "registrar":
                from beeone_app.administration.report import registrar_level

                row["bo_document"] = registrar_level.document(value, row["group"])
            # drill-down parameters of the row
            row.update({f"drill_{k}": v for k, v in current.items() if v and k != "registrar"})
            row["drill_date"] = str(getdate(filters.date))
            if filters.get("organization"):
                row["drill_organization"] = filters.organization
            rows.append(row)
            if depth + 1 < len(levels):
                walk(members, depth + 1, current)

    if records:
        walk(records, 0, {})
    return rows


def _only_shortage(records):
    return [r for r in records if flt(r["shortage_qty"], PRECISION) > 0]


def self_check(filters):
    """Violations of the report against the registers (docs "Перевірка правильності"); an empty list is a pass."""
    filters = validate_filters(filters) if not isinstance(filters, frappe._dict) or "grouping" not in filters else filters
    scope = _order_scope(filters)
    stock = _stock_balance(filters)
    reserved_rows = [r for r in stock if r.get("customer_order") and (scope is None or r.customer_order in scope)]
    records = build_records(filters)
    violations = []

    register_total = flt(sum(flt(r.qty) for r in reserved_rows), PRECISION)
    report_total = flt(sum(r["reserved_qty"] for r in records), PRECISION)
    if register_total != report_total:
        violations.append(
            _("Σ зарезервовано ({0}) не дорівнює залишку регістру «Запаси» з замовленням ({1})").format(report_total, register_total)
        )

    orders = _order_info({r["customer_order"] for r in records if r["customer_order"]})
    closed = set(frappe.get_all("Customer Order State", filters={"state_group": ["in", CLOSED_STATE_GROUPS]}, pluck="name"))
    per_order = {}
    for rec in records:
        if rec["customer_order"]:
            totals = per_order.setdefault(rec["customer_order"], [0.0, 0.0])
            totals[0] += rec["demand_qty"]
            totals[1] += rec["reserved_qty"]
    for order, (demand, reserved) in per_order.items():
        if (orders.get(order) or {}).get("order_state") in closed:
            if flt(reserved, PRECISION):
                violations.append(_("Замовлення {0} завершене або скасоване, але резерв {1} ≠ 0").format(order, reserved))
        elif flt(reserved, PRECISION) > flt(demand, PRECISION):
            violations.append(_("Замовлення {0}: надлишковий резерв ({1} > {2})").format(order, reserved, demand))
    return violations


@frappe.whitelist()
def get_variant_list():
    return get_variants()


@frappe.whitelist()
def get_reservation_movements(customer_order, item=None, warehouse=None, item_variant=None, date=None, organization=None):
    """Drill-down of «Зарезервовано»: the register rows of the reserve with their registrar documents."""
    if not reservation_enabled():
        frappe.throw(MESSAGE_DISABLED)
    filters = {"customer_order": customer_order}
    for key, value in (("item", item), ("warehouse", warehouse), ("item_variant", item_variant), ("organization", organization)):
        if value:
            filters[key] = value
    if date:
        filters["posting_date"] = ["<=", getdate(date)]
    return frappe.get_list(
        STOCK_REGISTER,
        filters=filters,
        fields=["registrar_type", "registrar", "posting_date", "warehouse", "item", "item_variant", "qty"],
        order_by="posting_date asc, posting_time asc",
        limit_page_length=0,
    )


REPORT = "Stock Reservations Report"
DIMENSION_LABELS = {
    "warehouse": "Warehouse",
    "item": "Item",
    "item_variant": "Item Variant",
    "batch": "Batch",
    "customer_order": "Customer Order",
    "counterparty": "Counterparty",
    "responsible": "Responsible",
    "registrar": "Документ-реєстратор",
}


def get_report_structure(filters=None):
    """The tab «Структура» (beeone report_variants): the grouping dimensions (default Item → Warehouse → Order) and
    the resources demand / reserved and shortage / free balance."""
    from beeone_app.administration.report import report_structure

    return report_structure.build(
        dimensions=[(k, DIMENSION_LABELS[k]) for k in GROUP_DIMENSIONS],
        default=list(DEFAULT_GROUPING),
        resources=[
            ("reserve", "Demand (unshipped)", ("demand_qty", "Demand (unshipped)"), ("reserved_qty", "Reserved")),
            ("balance", "Reserve Shortage", ("shortage_qty", "Reserve Shortage"), ("free_qty", "Free Balance")),
        ],
    )


def execute(filters=None):
    """Columns and rows of the chosen variant; the self-check violations go to the message of the report. The levels
    of the tab «Структура» replace the grouping of the variant unless the filters give a grouping."""
    from beeone_app.administration.report import report_structure

    given = bool(_as_list((filters or {}).get("grouping")))
    filters = validate_filters(filters)
    filters = apply_variant(filters)
    structure = get_report_structure(filters)
    user_settings = report_structure.settings(REPORT)
    levels = report_structure.chosen_levels(structure, user_settings)
    if levels and not given:
        filters.grouping = levels
    records = build_records(filters)
    violations = self_check(filters)
    if filters.only_shortage:
        records = _only_shortage(records)
    rows = build_rows(filters, records)
    message = "<br>".join(violations) if violations else None
    columns, rows = report_structure.stack(get_columns(filters), rows, structure, user_settings)
    return columns, rows, message
