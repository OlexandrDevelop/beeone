# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-086 report structure: Serial Number History (1C:УНФ: history in the serial number card).

Source of truth: docs/склад/звіт-історія-серійного-номера.md. Defines the parameters, their defaults and
behaviour (form handlers, FND-004), the grouping and the server checks. The measures
(columns, rows) and the variants are SKL-087.
"""

import frappe
from frappe.utils import getdate, today

from hivefirm.core.forms import on_create

DOCTYPE = "Serial Number History"
STORAGE_TYPES = ("warehouse", "retail_store")

# Grouping (docs "Групування"): rows Serial Number → Operation (by time ascending); no columns.
GROUP_DIMENSIONS = ("serial_number", "registrar", "warehouse", "state", "month")
DEFAULT_GROUPING = ("serial_number", "operation")
SORT_ORDER = ("moment",)

MESSAGE_SERIAL_OR_ITEM = "Вкажіть серійний номер або номенклатуру"
MESSAGE_PERIOD = "Кінець періоду раніше за початок"
MESSAGE_MISMATCH = "Серійний номер „{0}“ не належить номенклатурі „{1}“"
MESSAGE_ORGANIZATION = "Організація недоступна"
MESSAGE_WAREHOUSE = "Структурна одиниця не є складом або роздрібним магазином"
MESSAGE_GROUPING_DIMENSION = "Групування: недоступний вимір"


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        setattr(doc, key, value)


def get_default_filters():
    """Defaults: the period ends today; it starts at the beginning of the records (empty)."""
    return {"date_to": today()}


@on_create(DOCTYPE)
def on_create_serial_number_history(doc):
    for key, value in get_default_filters().items():
        if _get(doc, key) in (None, ""):
            _set(doc, key, value)


def item_of_serial_number(serial_number):
    """Behaviour: choosing a serial number fills in its item."""
    return frappe.db.get_value("Serial Number", serial_number, "item") if serial_number else None


def serial_number_after_item_change(serial_number, item):
    """Behaviour: changing the item clears the serial number when it belongs to another item."""
    if serial_number and item_of_serial_number(serial_number) != item:
        return None
    return serial_number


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
    """Each level is one of the available dimensions (or the operation), no repeats."""
    if isinstance(grouping, str):
        grouping = [part.strip() for part in grouping.split(",") if part.strip()]
    levels = list(grouping or [])
    allowed = GROUP_DIMENSIONS + ("operation",)
    if any(level not in allowed for level in levels) or len(set(levels)) != len(levels):
        frappe.throw(MESSAGE_GROUPING_DIMENSION)
    return levels or list(DEFAULT_GROUPING)


def validate_filters(filters):
    """Server check of the parameters (RLS by organizations and warehouses); returns them normalised."""
    filters = frappe._dict(filters or {})
    filters.date_to = filters.get("date_to") or today()

    if not filters.get("serial_number") and not filters.get("item"):
        frappe.throw(MESSAGE_SERIAL_OR_ITEM)

    if filters.get("date_from") and getdate(filters.date_to) < getdate(filters.date_from):
        frappe.throw(MESSAGE_PERIOD)

    if filters.get("serial_number"):
        owner = item_of_serial_number(filters.serial_number)
        if filters.get("item") and owner != filters.item:
            frappe.throw(MESSAGE_MISMATCH.format(filters.serial_number, filters.item))
        filters.item = owner

    allowed = _user_permitted("Organization")
    if allowed is not None and filters.get("organization") and filters.organization not in allowed:
        frappe.throw(MESSAGE_ORGANIZATION)

    if filters.get("warehouse"):
        allowed = _user_permitted("Business Unit")
        if allowed is not None and filters.warehouse not in allowed:
            frappe.throw(MESSAGE_WAREHOUSE)
        if frappe.db.get_value("Business Unit", filters.warehouse, "unit_type") not in STORAGE_TYPES:
            frappe.throw(MESSAGE_WAREHOUSE)

    filters.grouping = validate_grouping(filters.get("grouping"))
    return filters


def get_columns(filters=None):
    return []


def execute(filters=None):
    """Return the validated empty set; columns and rows are produced by SKL-087."""
    filters = validate_filters(filters)
    return get_columns(filters), []
