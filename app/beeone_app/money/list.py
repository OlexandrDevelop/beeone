# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""GRO-136: Cash Payment list form and the form command «Заповнити за заявкою»
(docs/гроші/видаток-з-каси.md, «Форми»)."""

import frappe
from frappe import _

from beeone_app.money.doctype.cash_payment import cash_payment_form as form

DOCTYPE = "Cash Payment"
SORT = "posting_date DESC, posting_time DESC, name DESC"
ADVANCE_KIND = "advance_issue"

LIST_CONFIG = {
    "columns": [
        {"fieldname": "posting_date", "label": "Дата"},
        {"fieldname": "name", "label": "Номер"},
        {"fieldname": "operation_kind", "label": "Вид операції"},
        {"fieldname": "organization", "label": "Організація"},
        {"fieldname": "cash_box", "label": "Каса"},
        {"fieldname": "party", "label": "Контрагент/співробітник"},
        {"fieldname": "document_amount", "label": "Сума"},
    ],
    "standard_filters": ["posting_date", "cash_box", "operation_kind", "counterparty"],
    "sort": SORT,
    "indicators": {
        "draft": {"label": "Не проведений", "color": "gray"},
        "posted": {"label": "Проведений", "color": "green"},
    },
}

FORM_COMMANDS = ["Заповнити за заявкою", "Провести", "Друк"]


def party(row):
    """Counterparty, or the advance holder for «Видача під звіт»."""
    if row.get("operation_kind") == ADVANCE_KIND:
        return row.get("advance_holder")
    return row.get("counterparty")


def indicator(row):
    return LIST_CONFIG["indicators"]["posted" if row.get("docstatus") == 1 else "draft"]


def get_indicator(doc):
    """List view indicator hook: (label, color, filter)."""
    ind = indicator(doc.as_dict() if hasattr(doc, "as_dict") else doc)
    return (_(ind["label"]), ind["color"], f"docstatus,=,{doc.get('docstatus') or 0}")


def _normalize(filters):
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    return filters or {}


@frappe.whitelist()
def get_rows(filters=None, page_length=20):
    """Rows of the list, newest first; the «party» column is the counterparty, for `advance_issue` the advance holder.

    Permissions and user permissions are applied by frappe.get_list.
    """
    frappe.has_permission(DOCTYPE, "read", throw=True)
    fields = [
        "name", "posting_date", "posting_time", "operation_kind", "organization", "cash_box",
        "counterparty", "advance_holder", "document_amount", "docstatus",
    ]
    rows = frappe.get_list(
        DOCTYPE, filters=_normalize(filters), fields=fields, order_by=SORT, page_length=int(page_length or 20)
    )
    for row in rows:
        row["party"] = party(row)
        row["indicator"] = indicator(row)
    return rows


@frappe.whitelist()
def fill_from_payment_request(doc):
    """«Заповнити за заявкою»: adds a row per approved payment request of the counterparty with a balance;
    the payment amount is the balance, the document amount is recalculated."""
    doc = _document(doc)
    if doc.get("operation_kind") not in form.TABLE_KINDS:
        frappe.throw(_("Команда доступна лише для видів «Оплата постачальнику» і «Повернення покупцю»"))
    if not doc.get("counterparty"):
        frappe.throw(_("Вкажіть контрагента"))
    already = {row.get("payment_request") for row in form._rows(doc) if row.get("payment_request")}
    requests = frappe.get_all(
        "Payment Request",
        filters={
            "approval_state": form.OPEN_APPROVAL_STATE,
            "counterparty": doc.counterparty,
            "organization": doc.get("organization") or "",
        },
        fields=["name", "contract"],
        order_by="creation asc, name asc",
    )
    for request in requests:
        if request.name in already:
            continue
        balance = form.payment_request_balance(request.name)
        if balance <= 0.005:
            continue
        row = doc.append(form.TABLE, {"payment_request": request.name, "payment_amount": balance})
        if request.contract:
            row.contract = request.contract
            form.settlement_type_by_contract(row)
    form._recalculate_rows(doc, refresh_rate=False)
    form.calculate_totals(doc)
    return doc.as_dict()


def _document(doc):
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if isinstance(doc, dict):
        doc = frappe.get_doc(doc)
    frappe.has_permission(DOCTYPE, "read", throw=True)
    return doc


# ------------------------------------------------------------ GRO-240: Payment Request list
# (docs/гроші/заявка-на-витрачання-коштів.md, «Форми», «Права»)

PAYMENT_REQUEST = "Payment Request"
PAYMENT_REQUEST_SORT = "posting_date DESC, posting_time DESC, name DESC"
PAYMENT_REQUEST_LIST_CONFIG = {
    "columns": [
        {"fieldname": "posting_date", "label": "Дата"},
        {"fieldname": "name", "label": "Номер"},
        {"fieldname": "counterparty", "label": "Контрагент"},
        {"fieldname": "document_amount", "label": "Сума"},
        {"fieldname": "payment_date", "label": "Дата платежу"},
        {"fieldname": "approval_state", "label": "Стан"},
        {"fieldname": "paid_amount", "label": "Оплачено"},
    ],
    "filters": ["posting_date", "approval_state", "organization"],
    "quick_filters": [
        {"label": "Мої заявки", "filter": {"requester": "<employee of the user>"}},
        {"label": "На погодженні", "filter": {"approval_state": "pending"}},
    ],
    "sort": PAYMENT_REQUEST_SORT,
    "indicators": {
        "draft": {"label": "Чернетка", "color": "gray"},
        "pending": {"label": "На погодженні", "color": "yellow"},
        "approved": {"label": "Погоджено", "color": "green"},
        "rejected": {"label": "Відхилено", "color": "red"},
        "paid": {"label": "Оплачено", "color": "blue"},
    },
}
PAYMENT_REQUEST_OWN_ROLES = {"Ініціатор", "Менеджер з продажу", "Закупівельник"}
PAYMENT_REQUEST_ALL_ROLES = {"Керівник", "Бухгалтер-обліковець", "System Manager"}


def payment_request_indicator(state):
    return PAYMENT_REQUEST_LIST_CONFIG["indicators"].get(state or "draft") or PAYMENT_REQUEST_LIST_CONFIG["indicators"]["draft"]


def payment_request_get_indicator(doc):
    """List view indicator hook: (label, color, filter)."""
    state = doc.get("approval_state") or "draft"
    ind = payment_request_indicator(state)
    return (_(ind["label"]), ind["color"], f"approval_state,=,{state}")


def _own_requests_only(user):
    """The initiator, the sales manager and the buyer see only their own requests, unless a role of the wide access is held."""
    if user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    if roles & PAYMENT_REQUEST_ALL_ROLES:
        return False
    return bool(roles & PAYMENT_REQUEST_OWN_ROLES)


def _employee_of(user):
    return frappe.db.get_value("Employee", {"user": user}, "name")


def payment_request_has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if not _own_requests_only(user):
        return True
    employee = _employee_of(user)
    return bool(employee) and doc.get("requester") == employee


def payment_request_query_conditions(user=None):
    """RLS: records of the organizations come from the User Permissions of the role; the own-only roles are limited by requester."""
    user = user or frappe.session.user
    if not _own_requests_only(user):
        return ""
    employee = _employee_of(user)
    if not employee:
        return "1=0"
    return "`tabPayment Request`.`requester` = {}".format(frappe.db.escape(employee))


@frappe.whitelist()
def get_payment_request_totals(filters=None):
    """Footer of the list: sums of the document amount and the paid amount by the filter, in the currency of the organization
    (amount * rate / multiplicity). Permissions and user permissions are applied by frappe.get_list."""
    frappe.has_permission(PAYMENT_REQUEST, "read", throw=True)
    rows = frappe.get_list(
        PAYMENT_REQUEST,
        filters=_normalize(filters),
        fields=["document_amount", "paid_amount", "exchange_rate", "exchange_multiplicity"],
        limit_page_length=0,
    )
    totals = {"document_amount": 0.0, "paid_amount": 0.0}
    for row in rows:
        factor = (row.get("exchange_rate") or 1) / (row.get("exchange_multiplicity") or 1)
        totals["document_amount"] += (row.get("document_amount") or 0) * factor
        totals["paid_amount"] += (row.get("paid_amount") or 0) * factor
    return {key: round(value, 2) for key, value in totals.items()}
