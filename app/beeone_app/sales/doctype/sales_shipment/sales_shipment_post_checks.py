# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: checks on posting and unposting — rows, assets, currency, contract, period, order (PRD-065).

Source of truth: docs/продажі/видаткова-накладна.md (section «Перевірки при записі і проведенні»,
«Поведінка полів»). Every check collects its errors, `check_post` throws them as one list.
The stock balances, the credit limit, the balance of the order and the serial numbers are PRD-066.
"""

import frappe
from frappe.beeone.registers import posting
from frappe.utils import getdate

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_shipment.sales_shipment_assets_form import ASSETS, IN_USE
from beeone_app.sales.doctype.sales_shipment.sales_shipment_items_form import (
    CONSIGNED,
    CONSIGNOR_KIND,
    SALE,
    TABLE,
)
from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import post_check

COMMISSION = "commission_transfer"
COMMISSION_CONTRACT_KIND = "with_commission_agent"
STATE = "Customer Order State"
DELETED_MESSAGE = "Документ позначено на видалення"


def _lock_date(doc):
    """The latest lock date of the Period Lock records that close the day of the document."""
    records = []
    if doc.get("organization"):
        records = frappe.get_all("Period Lock", filters={"organization": doc.organization}, pluck="lock_date")
    if not records:
        records = frappe.get_all("Period Lock", filters=[["organization", "is", "not set"]], pluck="lock_date")
    day = getdate(doc.get("posting_date") or frappe.utils.today())
    dates = [getdate(value) for value in records if getdate(value) >= day]
    return max(dates) if dates else None


def check_period(doc, errors):
    if not posting.period_locked(doc):
        return
    until = _lock_date(doc)
    errors.append(
        f"Дата документа в закритому періоді (до {until.strftime('%d.%m.%Y')})"
        if until
        else "Дата документа в закритому періоді"
    )


def _check_header(doc, errors):
    if doc.get("deletion_mark"):
        errors.append(DELETED_MESSAGE)
    kind = doc.get("operation_kind")
    if not kind:
        errors.append("Не заповнено поле „Вид операції“")
    contract = None
    if doc.get("contract"):
        contract = frappe.db.get_value(
            "Counterparty Contract", doc.contract, ["contract_kind", "settlement_currency"], as_dict=True
        )
    if kind == COMMISSION and (not contract or contract.contract_kind != COMMISSION_CONTRACT_KIND):
        errors.append("Для передачі на комісію потрібен договір з комісіонером")
    if contract and contract.settlement_currency != doc.get("currency"):
        errors.append("Валюта документа не збігається з валютою договору")


def _canceled(order) -> bool:
    state = frappe.db.get_value("Customer Order", order, "order_state")
    return bool(state) and frappe.db.get_value(STATE, state, "state_group") == "canceled"


def _check_orders(doc, rows, errors):
    seen = set()
    orders = [doc.get("customer_order")] + [row.get("row_order") for row in rows]
    for order in orders:
        if order and order not in seen:
            seen.add(order)
            if _canceled(order):
                errors.append(f"Замовлення „{order}“ скасовано")


def _check_lists(doc, rows, assets, errors):
    if rows or (assets and (doc.get("operation_kind") or SALE) == SALE):
        return
    errors.append("Не заповнено список „Запаси“")


def _missing(column, no):
    return f"Не заповнено колонку „{column}“ у рядку {no}"


def _check_inventory(doc, rows, errors):
    address = bool(doc.get("warehouse")) and bool(frappe.db.get_value("Business Unit", doc.warehouse, "use_bins"))
    for no, row in enumerate(rows, start=1):
        if not row.get("item"):
            errors.append(_missing("Номенклатура", no))
            continue
        item = frappe.db.get_value("Item", row.item, ["use_variants", "item_type"], as_dict=True)
        if pricing._dec(row.get("qty")) <= 0:
            errors.append(f"Кількість у рядку {no} має бути більшою за нуль")
        if not row.get("vat_rate"):
            errors.append(_missing("Ставка ПДВ", no))
        if item and item.use_variants and not row.get("item_variant"):
            errors.append(_missing("Характеристика", no))
        # an empty batch under FIFO is not an error: the batches are picked by layers at posting (PRD-067)
        if address and item and item.item_type == "stock" and not row.get("bin"):
            errors.append(_missing("Комірка", no))
        if row.get("stock_owner") == CONSIGNED:
            _check_consignor(doc, row, no, errors)
        if not pricing._dec(row.get("price")):
            frappe.msgprint(f"У рядку {no} не вказано ціну", indicator="orange")


def _check_consignor(doc, row, no, errors):
    if not row.get("consignor_contract"):
        errors.append(_missing("Договір комітента", no))
        return
    contract = frappe.db.get_value(
        "Counterparty Contract", row.consignor_contract, ["contract_kind", "organization"], as_dict=True
    )
    if not contract or contract.contract_kind != CONSIGNOR_KIND or contract.organization != doc.get("organization"):
        errors.append(f"Договір комітента в рядку {no} не належить організації документа")


def _check_assets(doc, assets, errors):
    seen = {}
    for no, row in enumerate(assets, start=1):
        if not row.get("asset"):
            errors.append(_missing("Майно", no))
        else:
            title = frappe.db.get_value("Fixed Asset", row.asset, "title") or row.asset
            if row.asset in seen:
                errors.append(f"Майно „{title}“ уже є в рядку {seen[row.asset]}")
            else:
                seen[row.asset] = no
            if frappe.db.get_value("Fixed Asset", row.asset, "asset_state") != IN_USE:
                errors.append(f"Майно „{title}“ не перебуває в експлуатації")
        if pricing._dec(row.get("amount")) <= 0:
            errors.append(f"Вкажіть вартість продажу майна в рядку {no}")
        if not row.get("vat_rate"):
            errors.append(_missing("Ставка ПДВ", no))


def collect_errors(doc) -> list[str]:
    rows = list(doc.get(TABLE) or [])
    assets = list(doc.get(ASSETS) or [])
    errors: list[str] = []
    check_period(doc, errors)
    _check_header(doc, errors)
    _check_lists(doc, rows, assets, errors)
    _check_orders(doc, rows, errors)
    _check_inventory(doc, rows, errors)
    if (doc.get("operation_kind") or SALE) == SALE:
        _check_assets(doc, assets, errors)
    return errors


@post_check
def check_post(doc):
    errors = collect_errors(doc)
    if errors:
        frappe.throw(errors, as_list=True)


def check_unpost(doc):
    """Unposting in a closed period is refused with the same text as posting."""
    errors: list[str] = []
    check_period(doc, errors)
    if errors:
        frappe.throw(errors, as_list=True)
