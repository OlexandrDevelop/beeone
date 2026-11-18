# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-084 report structure: Stock Reservations Report (1C: «Запаси і резерви»).

Source of truth: docs/склад/звіт-резерви.md. Defines the parameters, their defaults and
behaviour (form handlers, FND-004), the grouping and the server checks. The measures
(columns, rows) and the variants are SKL-085.
"""

import frappe
from frappe.utils import today

from hivefirm.core.forms import on_create

DOCTYPE = "Stock Reservations Report"
STORAGE_TYPES = ("warehouse", "retail_store")
CLOSED_STATE_GROUPS = ("completed", "canceled")

# Grouping (docs "Групування"): rows Item → Warehouse → Order by default; no columns.
GROUP_DIMENSIONS = (
    "warehouse", "item", "item_variant", "batch", "customer_order", "counterparty", "responsible",
)
DEFAULT_GROUPING = ("item", "warehouse", "customer_order")
SORT_ORDER = ("item", "order_date")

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
    from hivefirm.company.settings import is_enabled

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


def get_columns(filters=None):
    return []


def execute(filters=None):
    """Return the validated empty set; columns and rows are produced by SKL-085."""
    filters = validate_filters(filters)
    return get_columns(filters), []
