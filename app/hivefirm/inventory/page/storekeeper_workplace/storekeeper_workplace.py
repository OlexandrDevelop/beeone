# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Робоче місце працівника складу» — копія обробки 1С користувача (docs/склад/робоче-місце-працівника-складу.md).

Реалізація: видаткові накладні складів комірника за період з управлінським обліком; Надходження: прибуткові
накладні складів комірника. Команди: «Відвантажено», «Додати коментар», «Статус»; друк і звіт — у формі сторінки.
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, getdate

SHIPMENT = "Sales Shipment"
RECEIPT = "Purchase Receipt"
ORDER = "Customer Order"
RECEIPT_STATUSES = ("goods_accepted", "goods_accepted_with_clarification", "goods_not_accepted")


def storekeeper_warehouses():
    """«Склади місця комірника» з налаштувань HiveFirm (1С: предвизначений список «СкладиМестоКладовщика»)."""
    rows = frappe.get_all(
        "Storekeeper Warehouse",
        filters={"parent": "HiveFirm Settings", "parenttype": "HiveFirm Settings"},
        pluck="warehouse",
        order_by="idx asc",
    )
    return [w for w in rows if w]


def _period(date_from, date_to):
    start = get_datetime(f"{getdate(date_from)} 00:00:00")
    end = get_datetime(f"{getdate(date_to)} 23:59:59")
    return start, end


def _titles(doctype, names, field):
    names = list({n for n in names if n})
    if not names:
        return {}
    return dict(frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", field], as_list=True))


@frappe.whitelist()
def defaults():
    """Періоди при відкритті, як у 1С: реалізація — від зараз мінус доба, поступлення — мінус три доби."""
    now = frappe.utils.now_datetime()
    return {
        "shipments": [str(add_to_date(now, days=-1).date()), str(now.date())],
        "receipts": [str(add_to_date(now, days=-3).date()), str(now.date())],
        "warehouses": storekeeper_warehouses(),
    }


@frappe.whitelist()
def get_shipments(date_from, date_to):
    """Реалізація: дата в періоді, склад — склад комірника, «Відображати в управлінському обліку»; за датою."""
    frappe.has_permission(SHIPMENT, "read", throw=True)
    warehouses = storekeeper_warehouses()
    if not warehouses:
        return []
    start, end = _period(date_from, date_to)
    rows = frappe.get_list(
        SHIPMENT,
        filters=[
            ["docstatus", "<", 2],
            ["warehouse", "in", warehouses],
            ["reflect_in_management", "=", 1],
            ["posting_date", "between", [start.date(), end.date()]],
        ],
        fields=[
            "name", "posting_date", "posting_time", "counterparty", "document_amount", "currency", "shipped",
            "vehicle", "customer_order", "storekeeper_comment", "docstatus",
        ],
        order_by="posting_date asc, posting_time asc, name asc",
        limit_page_length=0,
    )
    orders = {
        o.name: o
        for o in frappe.get_all(
            ORDER,
            filters={"name": ["in", [r.customer_order for r in rows if r.customer_order] or [""]]},
            fields=["name", "shipment_date", "shipment_time", "warehouse_comment", "payment_kind"],
        )
    }
    vehicles = {
        v.name: v
        for v in frappe.get_all(
            "Vehicle", filters={"name": ["in", [r.vehicle for r in rows if r.vehicle] or [""]]},
            fields=["name", "title", "driver"],
        )
    }
    counterparties = _titles("Counterparty", [r.counterparty for r in rows], "counterparty_name")
    drivers = _titles("Driver", [v.driver for v in vehicles.values()], "title") if frappe.db.exists("DocType", "Driver") else {}
    out = []
    for r in rows:
        order = orders.get(r.customer_order) or {}
        vehicle = vehicles.get(r.vehicle) or {}
        out.append({
            "name": r.name,
            "shipment_date": order.get("shipment_date"),
            "shipment_time": order.get("shipment_time"),
            "posting_date": r.posting_date,
            "posting_time": r.posting_time,
            "number": r.name,
            "counterparty": counterparties.get(r.counterparty) or r.counterparty,
            "document_amount": r.document_amount,
            "currency": r.currency,
            "shipped": r.shipped,
            "vehicle": vehicle.get("title") or r.vehicle,
            "driver": drivers.get(vehicle.get("driver")) or vehicle.get("driver"),
            "payment_kind": order.get("payment_kind"),
            "warehouse_comment": order.get("warehouse_comment"),
            # 1С: колонка «Склад» цієї вкладки показує «КомментарийКладовщика»
            "storekeeper_comment": r.storekeeper_comment,
            "docstatus": r.docstatus,
        })
    return out


@frappe.whitelist()
def get_receipts(date_from, date_to):
    """Надходження: дата в періоді, склад — склад комірника; за датою."""
    frappe.has_permission(RECEIPT, "read", throw=True)
    warehouses = storekeeper_warehouses()
    if not warehouses:
        return []
    start, end = _period(date_from, date_to)
    rows = frappe.get_list(
        RECEIPT,
        filters=[
            ["docstatus", "<", 2],
            ["warehouse", "in", warehouses],
            ["posting_date", "between", [start.date(), end.date()]],
        ],
        fields=["name", "posting_date", "posting_time", "counterparty", "document_amount", "currency", "warehouse",
                "receipt_status", "docstatus"],
        order_by="posting_date asc, posting_time asc, name asc",
        limit_page_length=0,
    )
    counterparties = _titles("Counterparty", [r.counterparty for r in rows], "counterparty_name")
    units = _titles("Business Unit", [r.warehouse for r in rows], "title")
    return [{
        "name": r.name,
        "posting_date": r.posting_date,
        "posting_time": r.posting_time,
        "number": r.name,
        "counterparty": counterparties.get(r.counterparty) or r.counterparty,
        "document_amount": r.document_amount,
        "currency": r.currency,
        "warehouse": units.get(r.warehouse) or r.warehouse,
        "receipt_status": r.receipt_status,
        "docstatus": r.docstatus,
    } for r in rows]


def _doc_for_write(doctype, name):
    doc = frappe.get_doc(doctype, name)
    if not doc.has_permission("write") and not doc.has_permission("submit"):
        frappe.throw(_("Немає права змінювати {0} {1}").format(_(doctype), name), frappe.PermissionError)
    return doc


@frappe.whitelist()
def mark_shipped(name):
    """«Відвантажено» (1С: ПолныеПрава.ПризнакОтгруженРТУ): «Відвантажив» = так, без перепроведення."""
    doc = _doc_for_write(SHIPMENT, name)
    doc.db_set("shipped", 1, notify=True)
    return 1


@frappe.whitelist()
def set_comment(name, text=None):
    """«Додати коментар» (1С: форма «ФормаКомментарийРТУ», РТУЗаполнитьПоле): коментар комірника накладної."""
    doc = _doc_for_write(SHIPMENT, name)
    doc.db_set("storekeeper_comment", (text or "").strip() or None, notify=True)
    return doc.storekeeper_comment


@frappe.whitelist()
def set_receipt_status(name, status):
    """«Статус» (1С: ПолныеПрава.СтатусПТУ): Прийнятий / Прийнятий з уточненням / Не прийнятий."""
    if status not in RECEIPT_STATUSES:
        frappe.throw(_("Невідомий статус {0}").format(status))
    doc = _doc_for_write(RECEIPT, name)
    doc.db_set("receipt_status", status, notify=True)
    return status
