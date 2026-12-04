# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-074: Warehouse Issue Order list data (columns, filters), the document form commands and the storekeeper's
list «До відвантаження».

Source: docs/склад/видатковий-ордер.md (Форми).
"""

import frappe
from frappe.utils import cint

from beeone_app.inventory.stock_queries import pending_shipments

DOCTYPE = "Warehouse Issue Order"
ORDER_BY = "posting_date desc, posting_time desc, name desc"
COLUMNS = [
    {"fieldname": "name", "label": "Number"},
    {"fieldname": "posting_date", "label": "Date"},
    {"fieldname": "warehouse", "label": "Warehouse"},
    {"fieldname": "basis_document", "label": "Basis"},
    {"fieldname": "counterparty", "label": "Counterparty"},
    {"fieldname": "responsible", "label": "Responsible"},
]
FIELDS = ["name", "posting_date", "posting_time", "warehouse", "basis_document_type", "basis_document",
          "counterparty", "responsible", "docstatus"]
FILTER_FIELDS = ["warehouse", "basis_document_type", "period", "only_mine"]
NON_FIELD_FILTERS = ("period", "only_mine")

# document form: header; tab «Товари» commands; tab «Додатково»
HEADER_FIELDS = ["name", "posting_date", "organization", "warehouse", "basis_document_type", "basis_document",
                 "counterparty"]
ITEMS_COMMANDS = [
    {"name": "fill_by_basis", "label": "Заповнити за підставою"},
    {"name": "barcode_scanner", "label": "Сканер штрихкодів"},
    {"name": "serial_numbers", "label": "Серійні номери"},
]
EXTRA_FIELDS = ["responsible", "comment"]


def get_columns():
    return COLUMNS


def _filters(filters):
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    return dict(filters or {})


def _where(filters, period=None, only_mine=0):
    where = {k: v for k, v in filters.items() if k not in NON_FIELD_FILTERS}
    if period and len(period) == 2 and period[0] and period[1]:
        where["posting_date"] = ["between", [period[0], period[1]]]
    if cint(only_mine) or cint(filters.get("only_mine")):
        where["responsible"] = frappe.db.get_value(
            "Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name"
        ) or "\0"  # no employee: nothing is «mine»
    where["deletion_mark"] = where.get("deletion_mark", 0)
    return where


@frappe.whitelist()
def get_list_data(filters=None, warehouse=None, basis_document_type=None, period=None, only_mine=0, limit=None):
    """Rows newest first; the basis column shows the document name, the filters are warehouse and basis type."""
    filters = _filters(filters)
    if warehouse:
        filters["warehouse"] = warehouse
    if basis_document_type:
        filters["basis_document_type"] = basis_document_type
    period = frappe.parse_json(period) if isinstance(period, str) else (period or filters.get("period"))
    data = frappe.get_list(
        DOCTYPE,
        filters=_where(filters, period, only_mine),
        fields=FIELDS,
        order_by=ORDER_BY,
        limit_page_length=cint(limit) or 0,
    )
    for row in data:
        row["basis"] = row.basis_document or ""
    return {"columns": get_columns(), "data": data}


@frappe.whitelist()
def get_list_settings():
    return {"quick_filters": FILTER_FIELDS, "columns": get_columns(), "sort": ORDER_BY}


def form_meta(doc=None):
    return {
        "header_fields": HEADER_FIELDS,
        "tabs": [
            {"name": "items", "label": "Товари", "commands": ITEMS_COMMANDS},
            {"name": "extra", "label": "Додатково", "fields": EXTRA_FIELDS},
        ],
        "items_commands": ITEMS_COMMANDS,
    }


@frappe.whitelist()
def get_form_meta(doc=None):
    return form_meta(doc)


@frappe.whitelist()
def fill_by_basis_command(doc):
    """The «Заповнити за підставою» button: rows and serial numbers by the algorithm А25; the form takes the result."""
    from beeone_app.inventory.doctype.warehouse_issue_order.warehouse_issue_order_form import fill_by_basis

    order = frappe.get_doc(frappe.parse_json(doc) if isinstance(doc, str) else doc)
    if order.docstatus != 0:
        frappe.throw("Заповнення доступне лише для непроведеного документа")
    if not order.basis_document:
        frappe.throw("Не заповнено поле „Документ-підстава“")
    fill_by_basis(order)
    return order.as_dict()


@frappe.whitelist()
def get_pending_shipments(warehouse):
    """Storekeeper's workplace: the placed-to-ship documents of the warehouse (SKL-018), each with a balance above zero."""
    frappe.has_permission(DOCTYPE, "read", throw=True)
    if not warehouse:
        return []
    rows = []
    for basis, qty in pending_shipments(warehouse):
        doctype = frappe.db.get_value(
            "Stock To Ship", {"warehouse": warehouse, "basis_document": basis}, "basis_document_type"
        )
        rows.append({"basis_document_type": doctype, "basis_document": basis, "qty": qty})
    return sorted(rows, key=lambda r: (r["basis_document_type"] or "", r["basis_document"]))


@frappe.whitelist()
def create_from_pending(warehouse, basis_document_type, basis_document):
    """The «Створити ордер» button: a new order for the basis, rows filled by the algorithm А25."""
    from beeone_app.inventory.doctype.warehouse_issue_order.warehouse_issue_order_form import fill_by_basis

    if basis_document not in {b for b, _q in pending_shipments(warehouse)}:
        frappe.throw(f"За документом „{basis_document}“ немає очікуваного відвантаження зі складу „{warehouse}“")
    doc = frappe.new_doc(DOCTYPE)
    doc.warehouse = warehouse
    doc.basis_document_type = basis_document_type
    doc.basis_document = basis_document
    if not doc.get("organization"):
        doc.organization = frappe.db.get_value(
            "Stock To Ship", {"warehouse": warehouse, "basis_document": basis_document}, "organization"
        )
    fill_by_basis(doc)
    doc.insert()
    return doc.name
