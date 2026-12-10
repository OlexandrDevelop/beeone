# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Shipment: save checks of the header — number, operation kind, organization, counterparty, contract, customer
order (PRD-060). Source of truth: docs/продажі/видаткова-накладна.md (section «Поведінка полів › Шапка»)."""

import frappe
from frappe import _

from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import save_check

DOCTYPE = "Sales Shipment"
COMMISSION = "commission_transfer"
PROCESSING = "processing_transfer"
CONTRACT_KIND = {"sale": "with_customer", COMMISSION: "with_commission_agent", PROCESSING: "other"}
KIND_SETTING = {COMMISSION: "use_commission_out", "processing_transfer": "use_production"}
KIND_TITLE = {"sale": "Продаж", COMMISSION: "Передача на комісію", "processing_transfer": "Передача в переробку"}


def _setting(fieldname):
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


@save_check
def check_header_parties(doc):
    for fieldname, label in (("organization", "Організація"), ("counterparty", "Контрагент")):
        if not doc.get(fieldname):
            frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)
    _check_number(doc)
    _check_operation_kind(doc)
    _check_counterparty(doc)
    _check_contract(doc)
    _check_order(doc)


def _check_number(doc):
    """The number is unique within the organization and the year."""
    if doc.is_new() or not doc.get("name"):
        return
    year = str(doc.get("posting_date") or "")[:4]
    others = frappe.get_all(
        DOCTYPE,
        filters={"name": doc.name, "organization": doc.organization, "docstatus": ["<", 2]},
        fields=["name", "posting_date"],
    )
    for other in others:
        if str(other.posting_date or "")[:4] == year and other.name != doc.name:
            frappe.throw(_("Номер „{0}“ вже існує в організації за {1} рік").format(doc.name, year))


def _check_operation_kind(doc):
    kind = doc.get("operation_kind") or "sale"
    setting = KIND_SETTING.get(kind)
    if setting and not _setting(setting):
        frappe.throw(
            _("Вид операції „{0}“ недоступний").format(_(KIND_TITLE.get(kind, kind))), frappe.ValidationError
        )
    if not doc.is_new():
        stored = frappe.db.get_value(DOCTYPE, doc.name, ["operation_kind", "docstatus"], as_dict=True)
        if stored and stored.docstatus and stored.operation_kind != kind:
            frappe.throw(_("Вид операції не можна змінити після проведення"), frappe.ValidationError)


def _check_counterparty(doc):
    if doc.get("operation_kind") == PROCESSING:
        values = frappe.db.get_value("Counterparty", doc.counterparty, ["is_group"], as_dict=True)
        if values and values.is_group:
            frappe.throw(_("Не можна вибрати групу „{0}“").format(doc.counterparty), frappe.ValidationError)
        return
    flag = "is_commission_agent" if doc.get("operation_kind") == COMMISSION else "is_customer"
    values = frappe.db.get_value("Counterparty", doc.counterparty, ["is_group", flag], as_dict=True)
    if values and values.is_group:
        frappe.throw(_("Не можна вибрати групу „{0}“").format(doc.counterparty), frappe.ValidationError)
    if values and not values.get(flag):
        sign = "Комісіонер" if flag == "is_commission_agent" else "Покупець"
        frappe.throw(
            _("Контрагент „{0}“ не має ознаки „{1}“").format(doc.counterparty, _(sign)), frappe.ValidationError
        )


def _check_contract(doc):
    if not doc.get("contract"):
        return
    kind = doc.get("operation_kind") or "sale"
    contract = frappe.db.get_value(
        "Counterparty Contract", doc.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
    )
    if not contract or (contract.counterparty, contract.organization, contract.contract_kind) != (
        doc.counterparty,
        doc.organization,
        CONTRACT_KIND.get(kind, "with_customer"),
    ):
        frappe.throw(
            _("Договір „{0}“ не підходить для виду операції „{1}“").format(
                doc.contract, _(KIND_TITLE.get(kind, kind))
            ),
            frappe.ValidationError,
        )


def _check_order(doc):
    if not doc.get("customer_order"):
        return
    order = frappe.db.get_value("Customer Order", doc.customer_order, ["counterparty", "organization"], as_dict=True)
    if not order or (order.counterparty, order.organization) != (doc.counterparty, doc.organization):
        frappe.throw(
            _("Замовлення „{0}“ не належить контрагенту й організації документа").format(doc.customer_order),
            frappe.ValidationError,
        )
