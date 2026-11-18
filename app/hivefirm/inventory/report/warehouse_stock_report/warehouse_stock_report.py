# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-082 report structure: Warehouse Stock Report (1C: «Запаси на складах»).

Source of truth: docs/склад/звіт-запаси-на-складах.md. Defines the parameters, their defaults and
behaviour (form handlers, FND-004), the grouping dimensions and the server checks. The measures
(columns, rows) and the variants are SKL-083. The report shows quantities only, no cost.
"""

import frappe
from frappe.utils import getdate, today

from hivefirm.core.forms import on_change, on_create

DOCTYPE = "Warehouse Stock Report"
STORAGE_TYPES = ("warehouse", "retail_store")
DISPLAY_UOM_BASE = "Базова"
DISPLAY_UOM_STORAGE = "Одиниця зберігання"
DISPLAY_UOM_VALUES = (DISPLAY_UOM_BASE, DISPLAY_UOM_STORAGE)

# Grouping dimensions (docs "Групування"): the order is the user's.
GROUP_DIMENSIONS = ("organization", "warehouse", "bin", "category", "item", "item_variant", "batch")
DEFAULT_GROUPING = ("warehouse", "bin", "item", "item_variant", "batch")
SORT_ORDER = ("warehouse", "bin", "item")

MESSAGE_DATE_REQUIRED = "Вкажіть дату звіту"
MESSAGE_WAREHOUSE = "Структурна одиниця не є складом або роздрібним магазином"
MESSAGE_BATCH = "Партія доступна, лише якщо вибрано одну номенклатуру"
MESSAGE_DISPLAY_UOM = "Невірне значення «Одиниця показу»"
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


def _option(name):
    from hivefirm.company.settings import is_enabled

    return is_enabled(name)


def storage_bins_enabled():
    return _option("use_storage_bins")


def order_scheme_enabled():
    return _option("use_order_scheme")


def get_default_filters():
    """Defaults: today, only non-zero rows, base unit; the bins are shown when the option is on."""
    return {
        "date": getdate(today()),
        "show_bins": 1 if storage_bins_enabled() else 0,
        "show_pending": 0,
        "only_nonzero": 1,
        "display_uom": DISPLAY_UOM_BASE,
    }


@on_create(DOCTYPE)
def on_create_warehouse_stock_report(doc):
    for key, value in get_default_filters().items():
        if _get(doc, key) in (None, ""):
            _set(doc, key, value)


def bins_of_warehouses(bins, warehouses):
    """The bins that belong to the selected warehouses; with no warehouse selected all stay."""
    bins, warehouses = _as_list(bins), _as_list(warehouses)
    if not bins or not warehouses:
        return bins
    owned = set(
        frappe.get_all("Storage Bin", filters={"name": ["in", bins], "warehouse": ["in", warehouses]}, pluck="name")
    )
    return [name for name in bins if name in owned]


@on_change(DOCTYPE, "warehouse")
def on_change_warehouse(doc, row=None):
    """A bin that does not belong to the selected warehouses is cleared."""
    bins = _as_list(_get(doc, "bin"))
    if bins:
        kept = bins_of_warehouses(bins, _get(doc, "warehouse"))
        if kept != bins:
            _set(doc, "bin", kept)


@on_change(DOCTYPE, "item")
def on_change_item(doc, row=None):
    """The batch belongs to a single item: it is cleared otherwise."""
    if len(_as_list(_get(doc, "item"))) != 1:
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
    """Each level is one of the available dimensions, no repeats; the default order when empty."""
    levels = _as_list(grouping)
    if any(level not in GROUP_DIMENSIONS for level in levels) or len(set(levels)) != len(levels):
        frappe.throw(MESSAGE_GROUPING_DIMENSION)
    return levels or list(DEFAULT_GROUPING)


def validate_filters(filters):
    """Server check of the parameters; returns them with the effective show_bins / show_pending."""
    filters = frappe._dict(filters or {})
    if not filters.get("date"):
        frappe.throw(MESSAGE_DATE_REQUIRED)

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
    elif _user_permitted("Business Unit") is not None:
        # RLS: with no warehouse chosen the report covers the permitted ones only.
        filters.warehouse = _user_permitted("Business Unit")
        warehouses = filters.warehouse

    # The server ignores the bins of other warehouses.
    if filters.get("bin"):
        filters.bin = bins_of_warehouses(filters.bin, warehouses)

    if filters.get("item"):
        filters.item = expand_items(filters.item)
    if filters.get("batch") and len(filters.get("item") or []) != 1:
        frappe.throw(MESSAGE_BATCH)

    filters.display_uom = filters.get("display_uom") or DISPLAY_UOM_BASE
    if filters.display_uom not in DISPLAY_UOM_VALUES:
        frappe.throw(MESSAGE_DISPLAY_UOM)

    # Without the options the bins are not shown (sums by warehouse) and no pending columns.
    show_bins = filters.get("show_bins")
    filters.show_bins = 1 if (storage_bins_enabled() and (1 if show_bins is None else show_bins)) else 0
    filters.show_pending = 1 if filters.get("show_pending") and order_scheme_enabled() else 0
    if not filters.show_bins:
        filters.bin = []
    filters.only_nonzero = 1 if filters.get("only_nonzero", 1) else 0
    filters.grouping = validate_grouping(filters.get("grouping"))
    return filters


def get_columns(filters=None):
    return []


def execute(filters=None):
    """Return the validated empty set; columns and rows are produced by SKL-083."""
    filters = validate_filters(filters)
    return get_columns(filters), []
