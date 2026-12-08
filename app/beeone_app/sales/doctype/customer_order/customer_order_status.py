# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order: state machine, choice of the state, field locks and commands (PRD-033).

Source of truth: docs/продажі/замовлення-покупця.md (sections «Статуси», «Поведінка полів › Стан замовлення»,
«Замовлення-наряд › Додаткові стани»). The moves are described by groups of the state
(`Customer Order State.state_group`); the machine itself is in `beeone_app.sales.platform.STATUS_MACHINES`.
"""

import frappe
from frappe.utils import cstr, flt

from beeone_app.core.choice import choice
from beeone_app.sales.platform import STATUS_MACHINES

DOCTYPE = "Customer Order"
STATE = "Customer Order State"
FIELD = "order_state"
NUMERIC = ("Float", "Currency", "Int", "Percent", "Check")

# fields of the rows calculated from the others: they never count as an edit by themselves
DERIVED = {"amount", "total", "vat_amount", "discount_amount", "idx", "name"}
SKIP_TYPES = ("Section Break", "Column Break", "Tab Break", "HTML", "Button", "Heading", "Table", "Table MultiSelect")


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


def _same(field, a, b) -> bool:
    if field.fieldtype in NUMERIC:
        return flt(a) == flt(b)
    return cstr(a) == cstr(b)


def _row_changes(meta, before, after, ignore=()) -> bool:
    for field in meta.fields:
        if field.fieldtype in SKIP_TYPES or field.fieldname in DERIVED or field.fieldname in ignore:
            continue
        if not _same(field, before.get(field.fieldname), after.get(field.fieldname)):
            return True
    return False


def _table_changed(doc, before, table, ignore=()) -> bool:
    """True when rows were added, removed or changed (derived fields and `ignore` columns not counted)."""
    old = {row.name: row for row in before.get(table) or []}
    rows = doc.get(table) or []
    if len(rows) != len(old) or any(row.get("name") not in old for row in rows):
        return True
    meta = frappe.get_meta(frappe.get_meta(DOCTYPE).get_field(table).options)
    return any(_row_changes(meta, old[row.name], row, ignore) for row in rows)


def _header_changed(doc, before) -> bool:
    meta = frappe.get_meta(DOCTYPE)
    for field in meta.fields:
        if field.fieldtype in SKIP_TYPES or field.fieldname in (FIELD, "comment"):
            continue
        if not _same(field, before.get(field.fieldname), doc.get(field.fieldname)):
            return True
    return any(_table_changed(doc, before, f.fieldname) for f in meta.fields if f.fieldtype == "Table")


def check_state(doc):
    """Validate a change of the state and lock fields by the group of the state stored in the database."""
    before = doc.get_doc_before_save() if not doc.is_new() else None
    if before is None:
        return
    # замовлення з 1С (перенесення й обмін): 1С — головна для своїх документів, її стани не обмежують зміни рядків
    if frappe.flags.get("in_migration_utp"):
        return
    old, new = before.get(FIELD), doc.get(FIELD)
    if old != new and new and old and not transition_allowed(old, new, frappe.get_roles()):
        frappe.throw(f"Перехід зі стану „{_title(old)}“ у „{_title(new)}“ недоступний")
    group = _group(old)
    if group in ("completed", "canceled"):
        if _header_changed(doc, before):
            frappe.throw(f"У стані „{_title(old)}“ можна змінювати лише стан і коментар")
    elif group == "in_progress":
        if doc.get("operation_kind") == "work_order":
            if _table_changed(doc, before, "works", ignore=("qty",)):
                frappe.throw(f"У стані „{_title(old)}“ у списку „Роботи і послуги“ можна змінювати лише кількість")
        elif _table_changed(doc, before, "inventory") or _table_changed(doc, before, "services"):
            frappe.throw(f"У стані „{_title(old)}“ рядки змінювати не можна")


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
