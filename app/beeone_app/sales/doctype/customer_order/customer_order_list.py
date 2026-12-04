# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""PRD-039: Customer Order list data (docs/продажі/замовлення-покупця.md, «Форми», «Права (RLS)»).

The rows come from one `get_list` call (it applies the roles and the User Permissions: organizations, counterparty
access groups); «% оплати» and «% відвантаження» are calculated by two aggregate queries for all rows at once.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from beeone_app.sales.page.sales_manager_workplace.filters import can_see_others

DOCTYPE = "Customer Order"
STATE = "Customer Order State"
SALES_MANAGER_ROLE = "Менеджер з продажу"
PAYMENT_DOCUMENTS = ("Cash Receipt", "Bank Receipt", "Card Payment")
COLUMNS = (
    ("name", "Номер"),
    ("posting_date", "Дата"),
    ("counterparty", "Контрагент"),
    ("order_state", "Стан"),
    ("document_amount", "Сума"),
    ("currency", "Валюта"),
    ("paid_percent", "% оплати"),
    ("shipped_percent", "% відвантаження"),
    ("responsible", "Відповідальний"),
    ("comment", "Коментар"),
)
ORDER_BY = "posting_date desc, posting_time desc, creation desc"
DEFAULT_COLOR = "#7c7c7c"


def columns():
    return [{"fieldname": fieldname, "label": _(label)} for fieldname, label in COLUMNS]


def _percent(part, whole) -> float:
    if not flt(whole):
        return 0.0
    return round(min(max(flt(part) / flt(whole) * 100, 0.0), 100.0), 2)


def shipped_percents(orders) -> dict:
    """{order: %}: (ordered − register balance) / ordered; an order of the group «Завершене» is 100 %.

    The register keeps the order income (receipt, registrar = the order) and the shipments and the closing expense as
    negative quantities in base units, so one grouped query gives both the ordered quantity and the balance.
    """
    if not orders:
        return {}
    rows = frappe.db.sql(
        """select customer_order,
            coalesce(sum(case when registrar = customer_order and direction = 'receipt' then qty else 0 end), 0),
            coalesce(sum(qty), 0)
        from `tabCustomer Orders Register` where customer_order in %(orders)s group by customer_order""",
        {"orders": tuple(orders)},
    )
    return {order: (ordered, balance) for order, ordered, balance in rows}


def paid_amounts(orders) -> dict:
    """{order: paid amount in the order currency}: customer payments in the settlements register by the order."""
    if not orders:
        return {}
    rows = frappe.db.sql(
        """select customer_order, coalesce(sum(amount_currency), 0) from `tabCustomer Settlements`
        where customer_order in %(orders)s and direction = 'receipt'
            and settlement_document_type in %(documents)s
        group by customer_order""",
        {"orders": tuple(orders), "documents": PAYMENT_DOCUMENTS},
    )
    return dict(rows)


def state_colors() -> dict:
    return {row.name: row.color for row in frappe.get_all(STATE, fields=["name", "color"])}


def state_titles() -> dict:
    """State name (the 1C code for imported records) -> human title shown in the list."""
    return {row.name: row.title for row in frappe.get_all(STATE, fields=["name", "title"])}


def can_see_all(user=None) -> bool:
    """The sales manager sees only own orders, unless they have the right «Бачити чужі продажі»."""
    user = user or frappe.session.user
    if SALES_MANAGER_ROLE not in frappe.get_roles(user):
        return True
    return can_see_others(user)


def build_filters(counterparty=None, order_state=None, responsible=None, only_mine=0, extra=None, user=None):
    user = user or frappe.session.user
    filters = dict(extra) if isinstance(extra, dict) else {}
    for fieldname, value in (
        ("counterparty", counterparty),
        ("order_state", order_state),
        ("responsible", responsible),
    ):
        if value:
            filters[fieldname] = value
    if cint(only_mine) or not can_see_all(user):
        filters["owner"] = user
    return filters


@frappe.whitelist()
def get_list_data(filters=None, counterparty=None, order_state=None, responsible=None, only_mine=0, limit=None):
    """Rows of the list, newest first, with the colour of the state and both percentages."""
    extra = frappe.parse_json(filters) if isinstance(filters, str) else filters
    where = build_filters(counterparty, order_state, responsible, only_mine, extra)
    data = frappe.get_list(
        DOCTYPE,
        filters=where,
        fields=[
            "name", "posting_date", "posting_time", "counterparty", "order_state", "document_amount",
            "currency", "responsible", "comment", "owner", "docstatus", "deletion_mark",
        ],
        order_by=ORDER_BY,
        limit_page_length=cint(limit) or 0,
    )
    names = [row.name for row in data]
    colors = state_colors()
    register = shipped_percents(names)
    paid = paid_amounts(names)
    groups = {row.name: row.state_group for row in frappe.get_all(STATE, fields=["name", "state_group"])}
    for row in data:
        ordered, balance = register.get(row.name, (0, 0))
        if flt(ordered) and groups.get(row.order_state) == "completed":
            row["shipped_percent"] = 100.0
        else:
            row["shipped_percent"] = _percent(flt(ordered) - flt(balance), ordered)
        row["paid_percent"] = _percent(paid.get(row.name), row.document_amount)
        row["state_color"] = colors.get(row.order_state) or DEFAULT_COLOR
    return {"columns": columns(), "data": data, "indicator": "state_color"}


@frappe.whitelist()
def get_list_settings():
    """Metadata for the client: quick filters, buttons of the list and the access of the current user."""
    return {
        "quick_filters": ["counterparty", "order_state", "responsible", "only_mine"],
        "columns": columns(),
        "sort": ORDER_BY,
        "only_own": not can_see_all(),
        "state_colors": state_colors(),
        "state_titles": state_titles(),
    }
