# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order: state machine, choice of the state and commands (PRD-033); the state locks no field (T-2778).

Source of truth: docs/продажі/замовлення-покупця.md (sections «Статуси», «Поведінка полів › Стан замовлення»,
«Замовлення-наряд › Додаткові стани»). The moves are described by groups of the state
(`Customer Order State.state_group`); the machine itself is in `beeone_app.sales.platform.STATUS_MACHINES`.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.sales.platform import STATUS_MACHINES

DOCTYPE = "Customer Order"
STATE = "Customer Order State"
FIELD = "order_state"


def _machine() -> dict:
    return STATUS_MACHINES[DOCTYPE]["transitions"]


def _group(state):
    return frappe.db.get_value(STATE, state, "state_group") if state else None


def _title(state):
    return frappe.db.get_value(STATE, state, "title") or state


def _roles_allowed(rule, roles) -> bool:
    needed = set(rule.get("roles") or ())
    return not needed or bool(needed & set(roles or ()))


def transition_allowed(from_state, to_state, roles) -> bool:
    """May a user with `roles` move an order from the state `from_state` to `to_state` (names of Customer Order State)."""
    source, target = _group(from_state), _group(to_state)
    if not target:
        return False
    if source == target:
        return True
    rule = _machine().get((source, target))
    return rule is not None and _roles_allowed(rule, roles)


def allowed_groups(group, roles) -> list:
    """The own group of a state and the groups the roles may move to from it."""
    groups = [group]
    for (source, target), rule in _machine().items():
        if source == group and _roles_allowed(rule, roles):
            groups.append(target)
    return groups


def _stored_state(doc):
    if doc.get("name"):
        stored = frappe.db.get_value(DOCTYPE, doc.get("name"), FIELD)
        if stored:
            return stored
    return doc.get(FIELD)


@choice(DOCTYPE, FIELD, message='Стан „{значення}“ недоступний для вибору')
def order_state_choice(doc, row=None):
    group = _group(_stored_state(doc))
    filters = {}
    if group:
        filters["state_group"] = ["in", allowed_groups(group, frappe.get_roles())]
    if doc.get("operation_kind") != "work_order":
        filters["for_work_orders"] = 0
    return filters


def fill_state(doc):
    """The state is not in the form (T-2778): an order without it gets the state of a new order."""
    if doc.get(FIELD):
        return
    from beeone_app.company.settings import get_setting

    try:
        state = get_setting("new_customer_order_state")
    except Exception:
        state = None
    doc.set(FIELD, state or frappe.db.get_value(
        STATE, {"state_group": "open", "deletion_mark": 0}, "name", order_by="sort_order asc, creation asc"
    ))


def check_state(doc):
    """Validate a change of the state (T-2778: the state is not shown in the forms and locks no field or row).

    A posted order is edited and goods are added by «Підбір» whatever its state; the state is changed only by the
    commands of the state machine.
    """
    before = doc.get_doc_before_save() if not doc.is_new() else None
    if before is None:
        return
    # замовлення з 1С (перенесення й обмін): 1С — головна для своїх документів
    if frappe.flags.get("in_migration_utp"):
        return
    old, new = before.get(FIELD), doc.get(FIELD)
    if old != new and new and old and not transition_allowed(old, new, frappe.get_roles()):
        frappe.throw(f"Перехід зі стану „{_title(old)}“ у „{_title(new)}“ недоступний")


def run_command(order_name, command):
    """Run a command of the state machine: the order goes to the first state (by `sort_order`) of the target group."""
    order = frappe.get_doc(DOCTYPE, order_name)
    source = _group(order.get(FIELD))
    roles = frappe.get_roles()
    for (frm, target), rule in _machine().items():
        if frm == source and rule.get("command") == command:
            if not _roles_allowed(rule, roles):
                frappe.throw(f"Команда „{command}“ недоступна для вашої ролі", frappe.PermissionError)
            state = frappe.db.get_value(
                STATE, {"state_group": target, "deletion_mark": 0}, "name", order_by="sort_order asc, creation asc"
            )
            if not state:
                frappe.throw(f"Немає стану групи „{target}“")
            order.set(FIELD, state)
            order.save()
            return order
    frappe.throw(f"Команда „{command}“ недоступна у стані „{_title(order.get(FIELD))}“")
