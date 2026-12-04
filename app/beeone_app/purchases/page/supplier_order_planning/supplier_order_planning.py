# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

ALLOWED_ROLES = {"Administrator", "Закупівельник", "Керівник"}

# Parameters in the order of docs/закупівлі/формування-замовлень.md.
PARAMETERS = [
    {"fieldname": "organization", "label": "Організація", "fieldtype": "Link", "options": "Organization", "reqd": 1},
    {"fieldname": "warehouse", "label": "Склад", "fieldtype": "Link", "options": "Business Unit", "reqd": 0},
    {"fieldname": "date_to", "label": "Горизонт планування", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "demand_sources", "label": "Джерела потреби", "fieldtype": "MultiCheck", "reqd": 1},
    {"fieldname": "consider_expected", "label": "Враховувати очікувані надходження", "fieldtype": "Check", "reqd": 0},
    {"fieldname": "item", "label": "Номенклатура / група", "fieldtype": "Table MultiSelect", "options": "Item", "reqd": 0},
    {"fieldname": "default_supplier", "label": "Постачальник за замовчуванням", "fieldtype": "Link", "options": "Counterparty", "reqd": 0},
]

# Demand sources: (label, option that enables it; None = always available).
DEMAND_SOURCES = [
    {"value": "customer_orders", "label": "Замовлення покупців", "option": None, "default": 1},
    {"value": "production_orders", "label": "Замовлення на виробництво", "option": "use_production", "default": 0},
    {"value": "work_orders", "label": "Замовлення-наряди (матеріали)", "option": "use_work_orders", "default": 0},
    {"value": "min_stock", "label": "Мінімальний запас", "option": None, "default": 1},
]

# Result table in the order of the docs; `editable` as in the docs.
RESULT_COLUMNS = [
    {"fieldname": "selected", "label": "Створити", "fieldtype": "Check", "editable": 1},
    {"fieldname": "item", "label": "Номенклатура", "fieldtype": "Link", "options": "Item", "editable": 0},
    {"fieldname": "item_variant", "label": "Характеристика", "fieldtype": "Link", "options": "Item Variant", "editable": 0},
    {"fieldname": "demand_qty", "label": "Потреба", "fieldtype": "Float", "precision": 3, "editable": 0},
    {"fieldname": "free_qty", "label": "Вільний залишок", "fieldtype": "Float", "precision": 3, "editable": 0},
    {"fieldname": "expected_qty", "label": "Очікується", "fieldtype": "Float", "precision": 3, "editable": 0},
    {"fieldname": "order_qty", "label": "До замовлення", "fieldtype": "Float", "precision": 3, "editable": 1},
    {"fieldname": "uom", "label": "Одиниця виміру", "fieldtype": "Link", "options": "UOM", "editable": 1},
    {"fieldname": "counterparty", "label": "Постачальник", "fieldtype": "Link", "options": "Counterparty", "editable": 1},
    {"fieldname": "price", "label": "Ціна", "fieldtype": "Currency", "precision": 2, "editable": 1},
    {"fieldname": "receipt_date", "label": "Дата отримання", "fieldtype": "Date", "editable": 1},
]

BUTTONS = [{"action": "calculate", "label": "Розрахувати"}, {"action": "create_orders", "label": "Створити замовлення"}]


@frappe.whitelist()
def get_layout() -> dict:
    """Return the static structure of the page; reads and writes nothing."""
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)
    return {
        "parameters": [dict(p) for p in PARAMETERS],
        "demand_sources": [dict(s) for s in DEMAND_SOURCES],
        "columns": [dict(c) for c in RESULT_COLUMNS],
        "buttons": [dict(b) for b in BUTTONS],
    }


# ---------------------------------------------------------------- calculation and creation of the orders

PURCHASE_METHOD = "purchase"


def _check_access():
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)


def _params(params) -> dict:
    params = frappe.parse_json(params) if isinstance(params, str) else dict(params or {})
    if not params.get("organization"):
        frappe.throw("Не заповнено поле „Організація“", frappe.MandatoryError)
    today = frappe.utils.getdate(frappe.utils.today())
    if not params.get("date_to"):
        params["date_to"] = frappe.utils.add_days(today, 7)
    if frappe.utils.getdate(params["date_to"]) < today:
        frappe.throw("Горизонт планування раніше за сьогодні")
    sources = params.get("demand_sources")
    if sources is None:
        sources = [s["value"] for s in DEMAND_SOURCES if s["default"]]
    if isinstance(sources, str):
        sources = [x for x in sources.split(",") if x]
    if not sources:
        frappe.throw("Оберіть джерело потреби")
    params["demand_sources"] = list(sources)
    items = params.get("item") or []
    params["item"] = [items] if isinstance(items, str) and items else list(items or [])
    return params


def _sum(sql, values) -> float:
    return float(frappe.db.sql(sql, values)[0][0] or 0)


def _item_rows(params):
    filters = {"item_type": "stock", "replenishment_method": PURCHASE_METHOD}
    if params["item"]:
        filters["name"] = ["in", params["item"]]
    return frappe.get_all("Item", filters=filters, fields=["name", "item_name", "stock_uom", "min_stock", "order_multiple", "vat_rate"], order_by="name asc")


def _demand(item, params) -> float:
    demand = 0.0
    if "customer_orders" in params["demand_sources"]:
        demand += _sum(
            'SELECT coalesce(sum("qty"), 0) FROM "tabCustomer Orders Register" WHERE "organization" = %s AND "item" = %s '
            'AND ("shipment_date" IS NULL OR "shipment_date" <= %s)',
            (params["organization"], item.name, params["date_to"]),
        )
    if "min_stock" in params["demand_sources"]:
        demand += float(item.min_stock or 0)
    return demand


def _free(item, params) -> float:
    """Stock minus the reserve for customer orders (the rows of the register with an order are the reserve)."""
    sql = 'SELECT coalesce(sum("qty"), 0) FROM "tabStock" WHERE "organization" = %s AND "item" = %s AND "customer_order" IS NULL'
    values = [params["organization"], item.name]
    if params.get("warehouse"):
        sql += ' AND "warehouse" = %s'
        values.append(params["warehouse"])
    return _sum(sql, values)


def _expected(item, params) -> float:
    return _sum(
        'SELECT coalesce(sum("qty"), 0) FROM "tabSupplier Orders Register" WHERE "organization" = %s AND "item" = %s '
        'AND ("expected_date" IS NULL OR "expected_date" <= %s)',
        (params["organization"], item.name, params["date_to"]),
    )


def _round_up(qty: float, multiple) -> float:
    import math

    multiple = float(multiple or 0)
    return float(math.ceil(qty / multiple) * multiple) if multiple > 0 and qty > 0 else qty


def _price(item, params, supplier, uom):
    if not supplier:
        return 0.0
    from beeone_app.purchases import form_common as common
    from beeone_app.purchases import pricing

    contract = common.main_contract(params["organization"], supplier)
    doc = {"organization": params["organization"], "counterparty": supplier, "contract": contract, "posting_date": frappe.utils.today()}
    probe = frappe._dict(doc)
    if contract:
        common.fill_from_contract(probe)
    try:
        price, _warning = pricing.price_for_row(probe, {"item": item.name, "conversion_factor": 1, "vat_rate": item.vat_rate})
    except Exception:
        return 0.0
    return float(price or 0)


def _default_unit(user_field, setting, unit_types):
    """The unit of the user, else the one of the settings, else the first ordinary unit of the types."""
    from beeone_app.company.settings import _first_unit, get_setting

    return (
        frappe.db.get_value("User Default", {"user": frappe.session.user}, user_field)
        or get_setting(setting)
        or _first_unit(list(unit_types))
    )


@frappe.whitelist()
def get_defaults() -> dict:
    """«Організація» of the page: the main organization of the user, else the one of the settings
    (docs/закупівлі/формування-замовлень.md, «Організація › Заповнення»)."""
    _check_access()
    from beeone_app.company.settings import get_setting

    return {
        "organization": frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
        or get_setting("default_organization")
    }


@frappe.whitelist()
def calculate(params) -> list[dict]:
    """The table of the calculation (docs/закупівлі/формування-замовлень.md, «Алгоритм»): the rows with a quantity to order."""
    _check_access()
    params = _params(params)
    consider_expected = params.get("consider_expected", 1) not in (0, "0", False)
    rows = []
    for item in _item_rows(params):
        demand = _demand(item, params)
        free = _free(item, params)
        expected = _expected(item, params) if consider_expected else 0.0
        order_qty = _round_up(max(0.0, demand - free - expected), item.order_multiple)
        if order_qty <= 0:
            continue
        supplier = params.get("default_supplier") or None
        rows.append(
            {
                "selected": 1,
                "item": item.name,
                "item_name": item.item_name,
                "item_variant": None,
                "demand_qty": demand,
                "free_qty": free,
                "expected_qty": expected,
                "order_qty": order_qty,
                "uom": item.stock_uom,
                "counterparty": supplier,
                "price": _price(item, params, supplier, item.stock_uom),
                "receipt_date": frappe.utils.today(),
            }
        )
    return rows


@frappe.whitelist()
def create_orders(params, rows) -> dict:
    """The command «Створити замовлення»: one draft Supplier Order per supplier with the selected rows."""
    _check_access()
    from beeone_app.company.settings import WAREHOUSE_TYPES
    from beeone_app.purchases import form_common as common
    from beeone_app.purchases import pricing

    params = _params(params)
    rows = frappe.parse_json(rows) if isinstance(rows, str) else rows
    by_supplier: dict[str, list[dict]] = {}
    messages = []
    for row in rows or []:
        if not row.get("selected") or float(row.get("order_qty") or 0) <= 0:
            continue
        if not row.get("counterparty"):
            messages.append(f"Для „{row.get('item_name') or row.get('item')}“ не вказано постачальника")
            continue
        by_supplier.setdefault(row["counterparty"], []).append(row)
    created = []
    for supplier, supplier_rows in by_supplier.items():
        contract = common.main_contract(params["organization"], supplier)
        if not contract:
            messages.append(f"Для постачальника „{supplier}“ немає договору „З постачальником“")
            continue
        # a failed order of one supplier rolls back only itself: the orders created for the others stay
        frappe.db.savepoint("supplier_order_planning")
        try:
            doc = frappe.new_doc("Supplier Order")
            doc.organization = params["organization"]
            doc.counterparty = supplier
            doc.contract = contract
            doc.posting_date = frappe.utils.today()
            doc.posting_time = frappe.utils.nowtime()
            doc.receipt_date = max(str(r.get("receipt_date") or doc.posting_date)[:10] for r in supplier_rows)
            doc.receipt_warehouse = params.get("warehouse") or _default_unit("warehouse", "default_warehouse", WAREHOUSE_TYPES)
            doc.department = _default_unit("department", "default_department", ["department"])
            doc.order_state = common.setting("new_supplier_order_state")
            doc.responsible = frappe.db.get_value("Employee", {"user": frappe.session.user, "deletion_mark": 0}, "name")
            common.fill_from_contract(doc)
            for row in supplier_rows:
                item = frappe.db.get_value("Item", row["item"], ["vat_rate"], as_dict=True)
                new = doc.append(
                    "inventory",
                    {
                        "item": row["item"],
                        "item_variant": row.get("item_variant") or None,
                        "uom_doctype": "UOM",
                        "uom": row.get("uom") or frappe.db.get_value("Item", row["item"], "stock_uom"),
                        "conversion_factor": 1,
                        "qty": float(row["order_qty"]),
                        "price": float(row.get("price") or 0),
                        "vat_rate": item.vat_rate,
                        "row_receipt_date": row.get("receipt_date") or doc.receipt_date,
                    },
                )
                pricing.recalc_row(doc, new)
            pricing.recalc_totals(doc)
            doc.insert()
            created.append(doc.name)
        except Exception as error:
            frappe.db.rollback(save_point="supplier_order_planning")
            messages.append(f"Замовлення постачальнику „{supplier}“ не створено: {error}")
    return {"created": created, "messages": messages}
