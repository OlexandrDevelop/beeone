# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-079 report structure: Stock Balance Report (1C: «Відомість по запасах»).

Source of truth: docs/склад/звіт-залишки-запасів.md. Defines the parameters, their defaults and
behaviour (form handlers, FND-004), the grouping dimensions and the server checks. The measures
(columns, rows) are SKL-080, the variants, drill-down and layout are SKL-081.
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


def get_columns(filters=None):
    return []


def execute(filters=None):
    """Return the validated empty set; columns and rows are produced by SKL-080."""
    filters = validate_filters(filters)
    return get_columns(filters), []
