# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""PRD-187: commands over the selected order of the page «Робоче місце менеджера».

Source of truth: docs/продажі/робоче-місце-менеджера.md (Команди, Права).
The commands create documents through the same functions as «Введення на підставі» of the order and insert them, so
`validate` of the target document runs and nothing is bypassed. The right to create the target DocType is checked first:
without it the command is not offered and a call raises `PermissionError`.
"""

from __future__ import annotations

from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import flt

ORDER = "Customer Order"
BASIS = "beeone_app.sales.doctype.customer_order.customer_order_basis."
BASIS_OTHER = "beeone_app.sales.doctype.customer_order.customer_order_basis_other."
PAYMENT_METHODS = {
    "Cash Receipt": "make_cash_receipt",
    "Bank Receipt": "make_bank_receipt",
    "Card Payment": "make_card_payment",
}
# command -> (label, target DocType, module of the maker, maker); "create_order" and "open" have no maker
COMMANDS = {
    "create_order": ("Створити замовлення", ORDER, None, None),
    "invoice": ("Виставити рахунок", "Sales Invoice for Payment", BASIS, "make_sales_invoice"),
    "ship": ("Відвантажити", "Sales Shipment", BASIS, "make_sales_shipment"),
    "perform_works": ("Виконати роботи", "Service Act", BASIS, "make_service_act"),
    "pay": ("Прийняти оплату", "Cash Receipt", BASIS_OTHER, "make_cash_receipt"),
    "order_from_supplier": ("Замовити в постачальника", "Supplier Order", BASIS_OTHER, "make_supplier_order"),
    "change_state": ("Змінити стан", ORDER, None, None),
    "open": ("Відкрити", ORDER, None, None),
}


def _doc(order):
    return frappe.get_doc(ORDER, order)


def _state_group(order) -> str | None:
    from beeone_app.sales.doctype.customer_order import customer_order_orders_movements as movements

    return movements.state_group(order)


def _metrics(order) -> dict:
    from beeone_app.sales.report.customer_orders_analysis import metrics

    # the indicators take the name of the order (or a row with `name`), not a document
    return metrics.metrics(order.name)


def _has_services(order) -> bool:
    if order.operation_kind == "work_order":
        return True
    # the services of an order of sale are in «Послуги» (T-2755); «Товари» are read too, as before
    return any(
        row.get("item") and frappe.db.get_value("Item", row.item, "item_type") == "service"
        for row in (order.get("inventory") or []) + (order.get("services") or [])
    )


def _has_shortage(order) -> bool:
    """Is there a stock row without enough free balance on the reserve warehouse (the same rule as the supplier order)."""
    from beeone_app.inventory import stock_queries
    from beeone_app.sales.doctype.customer_order import customer_order_orders_movements as movements

    free: dict = {}
    for row in order.get("inventory") or []:
        if not row.get("item") or frappe.db.get_value("Item", row.item, "item_type") != "stock":
            continue
        key = (row.item, row.get("item_variant") or "")
        if key not in free:
            balance = stock_queries.free_balance(
                order.organization, order.get("reserve_warehouse"), row.item, row.get("item_variant") or ""
            )[0]
            free[key] = Decimal(str(balance))
        need = movements._base_qty(row)
        if need > max(free[key], Decimal(0)):
            return True
        free[key] -= need
    return False


def _can_create(doctype) -> bool:
    return bool(frappe.has_permission(doctype, "create"))


def _condition(command, order) -> bool:
    """Availability condition of the docs for the order (`order` is None for «Створити замовлення»)."""
    if command in ("create_order", "open"):
        return True
    if command == "invoice":
        return _state_group(order) != "canceled"
    if command == "ship":
        return flt(_metrics(order)["unshipped_qty"]) > 0
    if command == "perform_works":
        return _has_services(order)
    if command == "pay":
        return flt(_metrics(order)["unpaid_amount"]) > 0
    if command == "order_from_supplier":
        return _has_shortage(order)
    if command == "change_state":
        # the state of the order is not shown (T-2778): no command to change it
        return False
    return False


def _next_states(order) -> list:
    """States the roles of the user may move the order to (a state of the same group is not a transition)."""
    from beeone_app.sales.doctype.customer_order import customer_order_status as status

    group = _state_group(order)
    groups = [g for g in status.allowed_groups(group, frappe.get_roles()) if g != group]
    if not groups:
        return []
    filters = {"state_group": ["in", groups], "deletion_mark": 0}
    if order.operation_kind != "work_order":
        filters["for_work_orders"] = 0
    return frappe.get_all("Customer Order State", filters=filters, pluck="name", order_by="sort_order asc, creation asc")


@frappe.whitelist()
def available_commands(order=None) -> list[str]:
    """Commands available for the order: the condition of the docs and the right to create the target document."""
    doc = _doc(order) if order else None
    if doc:
        doc.check_permission("read")
    result = []
    for command, (_label, target, _module, _maker) in COMMANDS.items():
        if doc is None and command != "create_order":
            continue
        if command not in ("open", "change_state") and not _can_create(target):
            continue
        if _condition(command, doc):
            result.append(command)
    return result


@frappe.whitelist()
def available_states(order) -> list[str]:
    """States the user may move the order to."""
    doc = _doc(order)
    doc.check_permission("read")
    return _next_states(doc)


@frappe.whitelist()
def command_labels() -> dict:
    return {command: _(values[0]) for command, values in COMMANDS.items()}


@frappe.whitelist()
def set_state(order, state) -> dict:
    """Move the order to `state` along an allowed transition of the state machine."""
    from beeone_app.sales.doctype.customer_order import customer_order_status as status
    from beeone_app.sales.platform import STATUS_MACHINES

    doc = _doc(order)
    doc.check_permission("write")
    old = doc.order_state
    if state != old and not status.transition_allowed(old, state, frappe.get_roles()):
        source, target = status._group(old), status._group(state)
        if (source, target) in STATUS_MACHINES[ORDER]["transitions"]:
            frappe.throw(_("Перехід недоступний для вашої ролі"), frappe.PermissionError)
        frappe.throw(_("Перехід зі стану „{0}“ у „{1}“ недоступний").format(status._title(old), status._title(state)))
    doc.order_state = state
    doc.save()
    return {"name": doc.name, "order_state": doc.order_state}


def _create_order(counterparty=None) -> dict:
    if not _can_create(ORDER):
        frappe.throw(_("Недостатньо прав для створення замовлення"), frappe.PermissionError)
    return {"doctype": ORDER, "defaults": {"counterparty": counterparty} if counterparty else {}}


@frappe.whitelist()
def run_command(order=None, command=None, **kw) -> dict:
    """Run `command` over the order; the created document is inserted (draft) after the validation of its DocType."""
    if command not in COMMANDS:
        frappe.throw(_("Невідома команда „{0}“").format(command))
    if command == "create_order":
        return _create_order(kw.get("counterparty"))
    doc = _doc(order)
    doc.check_permission("read")
    if command == "open":
        return {"route": ["Form", ORDER, doc.name]}
    if command == "change_state":
        return set_state(order, kw.get("state"))

    _label, target, _module, maker = COMMANDS[command]
    if command == "pay":
        target = kw.get("payment_doctype") or target
        if target not in PAYMENT_METHODS:
            frappe.throw(_("Невідомий вид оплати „{0}“").format(target))
        maker = PAYMENT_METHODS[target]
    if not _can_create(target):
        frappe.throw(_("Недостатньо прав для створення документа „{0}“").format(_(target)), frappe.PermissionError)
    if not _condition(command, doc):
        frappe.throw(_("Команда „{0}“ недоступна для замовлення „{1}“").format(_(_label), doc.name))

    module = BASIS_OTHER if command in ("pay", "order_from_supplier") else BASIS
    created = frappe.get_attr(module + maker)(doc.name)
    created.insert()
    return {"doctype": created.doctype, "name": created.name, "route": ["Form", created.doctype, created.name]}
