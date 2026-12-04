# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

# Structure of docs/продажі/робоче-місце-менеджера.md; the page keeps no data of its own.
ALLOWED_ROLES = {"Administrator", "Адміністратор", "Керівник", "Менеджер з продажу"}
STATE_GROUPS = ["open", "in_progress", "completed", "canceled"]
OPERATION_KINDS = ["sale", "work_order"]

# Parameters of the page in the order of the docs.
FILTER_DEFINITIONS = [
    {"fieldname": "responsible", "label": "Відповідальний", "fieldtype": "Link", "options": "Employee"},
    {"fieldname": "date_from", "label": "Період з", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "date_to", "label": "Період по", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "order_state", "label": "Стан", "fieldtype": "Link", "options": "Customer Order State"},
    {"fieldname": "state_group", "label": "Група стану", "fieldtype": "Select", "options": "\n".join(STATE_GROUPS)},
    {"fieldname": "counterparty", "label": "Контрагент", "fieldtype": "Link", "options": "Counterparty"},
    {"fieldname": "operation_kind", "label": "Вид операції", "fieldtype": "Select", "options": "\n".join(OPERATION_KINDS)},
    {"fieldname": "only_problem", "label": "Лише проблемні", "fieldtype": "Check"},
]


def _check_access() -> None:
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)


def get_filter_definitions() -> list[dict]:
    """Return the declared page parameters."""
    return [dict(f) for f in FILTER_DEFINITIONS]


@frappe.whitelist()
def get_filters() -> list[dict]:
    _check_access()
    return get_filter_definitions()


@frappe.whitelist()
def get_workplace(filters=None) -> dict:
    """Return the orders of the manager with the totals (PRD-186).

    The parameters are normalized on every request: the restrictions are applied by the server.
    """
    _check_access()
    from beeone_app.sales.page.sales_manager_workplace.filters import normalize

    filters = normalize(frappe.parse_json(filters) if isinstance(filters, str) else filters)
    from beeone_app.sales.page.sales_manager_workplace.orders import get_orders

    from beeone_app.company.settings import get_setting

    return {"filters": filters, "currency": get_setting("accounting_currency"), **get_orders(filters)}


@frappe.whitelist()
def get_order_panel(name: str) -> dict:
    """Panel of the selected order: stock rows with the reserve and the derived documents."""
    _check_access()
    from beeone_app.sales.page.sales_manager_workplace.orders import get_panel

    return get_panel(name)
