# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""PRD-185: behavior of the parameters of the page «Робоче місце менеджера».

Source of truth: docs/продажі/робоче-місце-менеджера.md (Параметри (відбори сторінки)).
The server applies the restrictions on every request of the list; the client value of a fixed parameter is ignored.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

SEE_OTHERS_RIGHT = "Бачити чужі продажі"  # right "Бачити чужі замовлення" of the docs; role of the profiles doc
ADMIN_ROLES = ("Адміністратор", "Керівник")
DEFAULT_STATE_GROUPS = ["open", "in_progress"]
STATE_GROUPS = ("open", "in_progress", "completed", "canceled")
PERIOD_ERROR = "Кінець періоду раніше за початок"
STATE = "Customer Order State"


def _as_list(value) -> list:
    if not value:
        return []
    if isinstance(value, str):
        return frappe.parse_json(value) if value.strip().startswith("[") else [value]
    return [v for v in value if v]


def current_employee(user=None):
    """Employee linked to the user; empty when there is no link."""
    user = user or frappe.session.user
    return frappe.db.get_value("Employee", {"user": user, "deletion_mark": 0}, "name") or None


def can_see_others(user=None) -> bool:
    user = user or frappe.session.user
    if user == "Administrator":
        return True
    return bool(({SEE_OTHERS_RIGHT, *ADMIN_ROLES}) & set(frappe.get_roles(user)))


def default_filters(user=None) -> dict:
    """Initial parameters of the page: own orders, from the month start to today, open and in progress."""
    today = getdate(nowdate())
    return {
        "responsible": current_employee(user),
        "date_from": today.replace(day=1),
        "date_to": today,
        "order_state": [],
        "state_group": list(DEFAULT_STATE_GROUPS),
        "counterparty": None,
        "operation_kind": None,
        "only_problem": 0,
    }


def _employee_title(employee) -> str:
    try:
        return frappe.get_doc("Employee", employee)._short_name()
    except Exception:
        return employee


def _check_responsible(employee) -> None:
    from beeone_app.counterparties.doctype.counterparty.counterparty_form import is_dismissed

    if is_dismissed(employee):
        frappe.throw(_("Співробітник „{0}“ звільнений").format(_employee_title(employee)))


def _check_states(states) -> None:
    for state in states:
        if frappe.db.get_value(STATE, state, "deletion_mark"):
            frappe.throw(_("Елемент „{0}“ позначено на видалення").format(state))


def _check_counterparty(counterparty, user) -> None:
    from beeone_app.counterparties.access import is_counterparty_visible

    if not is_counterparty_visible(counterparty, user):
        frappe.throw(_("Контрагент „{0}“ недоступний").format(counterparty))


def normalize(filters, user=None) -> dict:
    """Checked and completed parameters as a new dict; `filters` is not changed."""
    from beeone_app.company.settings import is_enabled

    user = user or frappe.session.user
    result = dict(frappe._dict(filters or {}))
    defaults = default_filters(user)

    if not result.get("date_from"):
        result["date_from"] = defaults["date_from"]
    if not result.get("date_to"):
        result["date_to"] = defaults["date_to"]
    result["date_from"], result["date_to"] = getdate(result["date_from"]), getdate(result["date_to"])
    if result["date_from"] > result["date_to"]:
        frappe.throw(_(PERIOD_ERROR))

    if not can_see_others(user):
        result["responsible"] = defaults["responsible"]
    elif result.get("responsible"):
        _check_responsible(result["responsible"])
    else:
        result["responsible"] = None

    groups = _as_list(result.get("state_group"))
    states = _as_list(result.get("order_state"))
    if groups:
        for group in groups:
            if group not in STATE_GROUPS:
                frappe.throw(_("Невідома група стану „{0}“").format(group))
        result["state_group"], result["order_state"] = groups, []
    elif states:
        _check_states(states)
        result["state_group"], result["order_state"] = [], states
    else:
        result["state_group"], result["order_state"] = list(DEFAULT_STATE_GROUPS), []

    if result.get("counterparty"):
        _check_counterparty(result["counterparty"], user)
    else:
        result["counterparty"] = None

    if result.get("operation_kind") == "work_order" and not is_enabled("use_work_orders"):
        frappe.throw(_("Вид операції „Замовлення-наряд“ недоступний: функціональну опцію не ввімкнено"))
    result["operation_kind"] = result.get("operation_kind") or None

    result["only_problem"] = 1 if result.get("only_problem") not in (0, "0", False, None, "") else 0
    return result
