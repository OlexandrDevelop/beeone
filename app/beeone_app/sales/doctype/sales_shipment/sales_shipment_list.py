# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""PRD-076: Sales Shipment list data (docs/продажі/видаткова-накладна.md, «Статуси», «Форми › Форма списку», «Права»).

The rows come from one `get_list` call (it applies the roles and the User Permissions: organizations, warehouses,
counterparty access groups). The document status is `docstatus`; the payment status is calculated, never stored, from
the register «Customer Settlements» for the whole page at once (three queries at most, not one per document):
* `by_documents` — the debt keyed by the document: no payment → «Не оплачено», payments but a debt left → «Частково
  оплачено», debt 0 → «Оплачено»;
* `by_contract` — the same by the debt of the contract, informative only;
* `commission_transfer` — empty (no debt of the buyer).
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

DOCTYPE = "Sales Shipment"
COLUMNS = (
    ("name", "Номер"),
    ("posting_date", "Дата"),
    ("counterparty", "Контрагент"),
    ("operation_kind", "Вид операції"),
    ("warehouse", "Склад"),
    ("document_amount", "Сума"),
    ("currency", "Валюта"),
    ("responsible", "Відповідальний"),
    ("payment_status", "Статус оплати"),
    ("customer_order", "Замовлення"),
)
ORDER_BY = "posting_date desc, posting_time desc, creation desc"
FIELDS = [
    "name", "posting_date", "posting_time", "counterparty", "operation_kind", "warehouse", "document_amount",
    "currency", "responsible", "customer_order", "contract", "owner", "docstatus",
]
QUICK_FILTERS = ("counterparty", "warehouse", "operation_kind", "only_mine")
BY_DOCUMENTS = "by_documents"
EPSILON = 0.005

DRAFT, POSTED, CANCELLED = "Не проведено", "Проведено", "Скасовано"
NOT_PAID, PARTIAL, PAID = "Не оплачено", "Частково оплачено", "Оплачено"
DOCSTATUS_LABELS = {0: DRAFT, 1: POSTED, 2: CANCELLED}
DOCSTATUS_COLORS = {DRAFT: "light-gray", POSTED: "blue", CANCELLED: "red"}
PAYMENT_COLORS = {NOT_PAID: "gray", PARTIAL: "yellow", PAID: "green"}
NO_PAYMENT_KINDS = ("commission_transfer",)


def columns():
    return [{"fieldname": fieldname, "label": _(label)} for fieldname, label in COLUMNS]


def get_list_context(context=None):
    """Columns, the default sorting and the quick filters of the list."""
    context = context if context is not None else frappe._dict()
    context.update(
        columns=columns(),
        order_by=ORDER_BY,
        quick_filters=list(QUICK_FILTERS),
        title=_(DOCTYPE),
    )
    return context


def docstatus_label(docstatus) -> str:
    return DOCSTATUS_LABELS.get(cint(docstatus), DRAFT)


def _status(net, has_payment) -> str:
    if net <= EPSILON:
        return PAID
    return PARTIAL if has_payment else NOT_PAID


def payment_statuses(rows) -> dict:
    """`{name: payment status}` for the rows (dicts with name, docstatus, operation_kind, contract); at most three
    queries for any number of documents. A draft, a cancelled document and a transfer on commission have no status."""
    posted = [
        row for row in rows
        if cint(row.get("docstatus")) == 1 and row.get("operation_kind") not in NO_PAYMENT_KINDS
    ]
    result = {row.get("name"): "" for row in rows}
    if not posted:
        return result
    contracts = {row.get("contract") for row in posted if row.get("contract")}
    modes = {}
    if contracts:
        modes = dict(frappe.db.sql(
            "select name, settlement_mode from `tabCounterparty Contract` where name in %(names)s",
            {"names": tuple(contracts)},
        ))
    by_document = [row for row in posted if modes.get(row.get("contract")) == BY_DOCUMENTS]
    by_contract = [row for row in posted if row.get("contract") and modes.get(row.get("contract")) != BY_DOCUMENTS]

    if by_document:
        found = {
            name: (flt(net), cint(expenses))
            for name, net, expenses in frappe.db.sql(
                """select settlement_document, coalesce(sum(amount_currency), 0),
                    coalesce(sum(case when direction = 'expense' then 1 else 0 end), 0)
                from `tabCustomer Settlements`
                where settlement_document_type = %(doctype)s and settlement_document in %(names)s
                    and settlement_type = 'debt'
                group by settlement_document""",
                {"doctype": DOCTYPE, "names": tuple(row.get("name") for row in by_document)},
            )
        }
        for row in by_document:
            net, expenses = found.get(row.get("name"), (flt(row.get("document_amount")), 0))
            result[row.get("name")] = _status(net, bool(expenses))
    if by_contract:
        # the debt has no document key: the debt of the contract as a whole, informative only
        found = {
            name: (flt(net), cint(expenses))
            for name, net, expenses in frappe.db.sql(
                """select contract, coalesce(sum(amount_currency), 0),
                    coalesce(sum(case when direction = 'expense' then 1 else 0 end), 0)
                from `tabCustomer Settlements`
                where contract in %(names)s and settlement_type = 'debt'
                    and coalesce(settlement_document, '') = ''
                group by contract""",
                {"names": tuple({row.get("contract") for row in by_contract})},
            )
        }
        for row in by_contract:
            net, expenses = found.get(row.get("contract"), (flt(row.get("document_amount")), 0))
            result[row.get("name")] = _status(net, bool(expenses))
    return result


def current_employee(user=None):
    return frappe.db.get_value("Employee", {"user": user or frappe.session.user}, "name")


def only_mine_filters(user=None):
    """OR filters: the author is the current user or the responsible is their employee."""
    user = user or frappe.session.user
    or_filters = [["owner", "=", user]]
    employee = current_employee(user)
    if employee:
        or_filters.append(["responsible", "=", employee])
    return or_filters


def build_filters(counterparty=None, warehouse=None, operation_kind=None, extra=None):
    filters = dict(extra) if isinstance(extra, dict) else {}
    for fieldname, value in (
        ("counterparty", counterparty), ("warehouse", warehouse), ("operation_kind", operation_kind),
    ):
        if value:
            filters[fieldname] = value
    return filters


def _decorate(data):
    statuses = payment_statuses(data)
    for row in data:
        row["status"] = docstatus_label(row.docstatus)
        row["status_color"] = DOCSTATUS_COLORS[row["status"]]
        row["payment_status"] = statuses.get(row.name, "")
        row["payment_color"] = PAYMENT_COLORS.get(row["payment_status"], "")
    return data


@frappe.whitelist()
def get_list_data(filters=None, order_by=None, start=0, limit=20, counterparty=None, warehouse=None,
                  operation_kind=None, only_mine=0):
    """Rows of the page, newest first, with the document status and the payment status."""
    extra = frappe.parse_json(filters) if isinstance(filters, str) else filters
    data = frappe.get_list(
        DOCTYPE,
        filters=build_filters(counterparty, warehouse, operation_kind, extra),
        or_filters=only_mine_filters() if cint(only_mine) else None,
        fields=FIELDS,
        order_by=order_by or ORDER_BY,
        start=cint(start),
        limit_page_length=cint(limit) or 0,
    )
    return {"columns": columns(), "data": _decorate(data), "indicator": "status_color"}


@frappe.whitelist()
def get_payment_statuses(names):
    """`{name: {payment_status, color}}` for the documents of a page; the ones the user may not read are left out."""
    names = frappe.parse_json(names) if isinstance(names, str) else names
    rows = frappe.get_list(
        DOCTYPE, filters={"name": ["in", names or []]}, fields=FIELDS, limit_page_length=0
    )
    return {
        row.name: {"payment_status": row["payment_status"], "color": row["payment_color"]}
        for row in _decorate(rows)
    }


@frappe.whitelist()
def get_filter_names():
    """Names of the shipments of the user («Лише мої»): the author or the responsible employee."""
    return frappe.get_list(DOCTYPE, or_filters=only_mine_filters(), pluck="name", limit_page_length=0)


@frappe.whitelist()
def get_list_settings():
    """Metadata for the client: quick filters, columns, sort, colours."""
    return {
        "quick_filters": list(QUICK_FILTERS),
        "columns": columns(),
        "sort": ORDER_BY,
        "status_colors": DOCSTATUS_COLORS,
        "payment_colors": PAYMENT_COLORS,
    }


# ---------------------------------------------------------------- commands of the form (sales_shipment.js)


def _document(doc):
    doc = frappe.parse_json(doc) if isinstance(doc, str) else doc
    return frappe.get_doc(doc)


def _check_draft(shipment):
    if cint(shipment.docstatus) != 0:
        frappe.throw(_("Команда доступна лише для непроведеного документа"))
    return shipment


@frappe.whitelist()
def refill_prices_command(doc):
    """Form command «Перезаповнити ціни»: A3 of PRD-063 for every row, the totals; returns the document."""
    from beeone_app.sales.doctype.customer_order import pricing

    shipment = _check_draft(_document(doc))
    pricing.refill_prices(shipment)
    return shipment.as_dict()


@frappe.whitelist()
def add_item_command(doc, item=None, barcode=None):
    """Form commands «Підбір» (`item`) and «Сканер штрихкодів» (`barcode`): the row with the same position gets
    `qty` + 1, otherwise a row is added; returns the document."""
    from beeone_app.sales.doctype.sales_shipment import sales_shipment_items_form as items

    shipment = _check_draft(_document(doc))
    if barcode:
        items.add_by_barcode(shipment, barcode)
    elif item:
        items.add_item(shipment, item)
    else:
        frappe.throw(_("Вкажіть номенклатуру або штрихкод"))
    return shipment.as_dict()
