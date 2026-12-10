# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Shipment: «При створенні», «При копіюванні», «При зміні» and choices of the header — number, date, operation
kind, organization, counterparty, contract, customer order (PRD-060).

Source of truth: docs/продажі/видаткова-накладна.md (sections «Нумерація і дата», «Поведінка полів › Шапка»).
Warehouse, prices, currency, VAT, discounts and the service fields are in `sales_shipment_header2_form.py` (PRD-061);
the server checks of this part are in `sales_shipment_header_checks.py`.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create
from beeone_app.sales.doctype.customer_order import pricing

DOCTYPE = "Sales Shipment"
COMMISSION = "commission_transfer"
PROCESSING = "processing_transfer"
CONTRACT_KIND = {"sale": "with_customer", COMMISSION: "with_commission_agent", PROCESSING: "other"}
OPEN_GROUPS = ("open", "in_progress")


def _setting(fieldname):
    """A constant of BeeOne Settings; None when the setting does not exist."""
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def _rows(doc):
    return list(pricing._get(doc, pricing.TABLE, []))


def _contract_kind(doc):
    return CONTRACT_KIND.get(pricing._get(doc, "operation_kind") or "sale", "with_customer")


def _date(doc):
    return str(pricing._get(doc, "posting_date") or frappe.utils.today())[:10]


def _read_rate(doc):
    rate, multiplicity = pricing._currency_rate(pricing._get(doc, "currency"), _date(doc))
    pricing._set(doc, "exchange_rate", float(rate))
    pricing._set(doc, "exchange_multiplicity", int(multiplicity))


def _policy_taxation(doc):
    """`vat_taxation` by the accounting policy of the organization on the date of the document; None without policy."""
    organization = pricing._get(doc, "organization")
    if not organization:
        return None
    vat_payer = frappe.db.get_value(
        "Accounting Policy",
        {"organization": organization, "valid_from": ["<=", _date(doc)]},
        "vat_payer",
        order_by="valid_from desc",
    )
    if vat_payer is None:
        return None
    return "taxable" if vat_payer else "not_taxable"


def _refill_prices(doc, only_without_order=False):
    """A3 for the rows of «Запаси»; with `only_without_order` the rows that have `row_order` are kept."""
    for row in _rows(doc):
        if only_without_order and pricing._get(row, "row_order"):
            continue
        price, warning = pricing.price_for_row(doc, row)
        pricing._set(row, "price", price)
        pricing.recalc_row(doc, row)
        if warning:
            frappe.msgprint(warning, indicator="orange")


def _main_contract(counterparty, organization, kind):
    """The main contract of the counterparty of the `kind` for the organization.

    `Counterparty.main_contract` is used when the structure has it (docs/контрагенти/договори-контрагентів.md);
    until then the only live contract of the kind is taken, with several of them the contract stays empty.
    """
    if not counterparty:
        return None
    filters = {"counterparty": counterparty, "contract_kind": kind, "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    if frappe.get_meta("Counterparty").has_field("main_contract"):
        main = frappe.db.get_value("Counterparty", counterparty, "main_contract")
        if main and frappe.db.exists("Counterparty Contract", {**filters, "name": main}):
            return main
        return None
    found = frappe.get_all("Counterparty Contract", filters=filters, pluck="name", limit=2)
    return found[0] if len(found) == 1 else None


def _main_bank_account(organization):
    """The main bank account of the organization (the only open one when there is no flag of the main one)."""
    if not organization:
        return None
    filters = {"owner_doctype": "Organization", "owner": organization, "deletion_mark": 0, "is_closed": 0}
    meta = frappe.get_meta("Bank Account")
    for flag in ("is_main", "is_default"):
        if meta.has_field(flag):
            main = frappe.db.get_value("Bank Account", {**filters, flag: 1}, "name")
            if main:
                return main
    found = frappe.get_all("Bank Account", filters=filters, pluck="name", limit=2)
    return found[0] if len(found) == 1 else None


def _apply_contract(doc):
    """Currency, price type and discount type of the contract (a part of «При зміні» of `contract`)."""
    contract = pricing._get(doc, "contract")
    values = {}
    if contract:
        meta = frappe.get_meta("Counterparty Contract")
        fields = ["settlement_currency"] + [f for f in ("price_type", "discount_type") if meta.has_field(f)]
        values = frappe.db.get_value("Counterparty Contract", contract, fields, as_dict=True) or {}
    currency = values.get("settlement_currency")
    if currency:
        pricing._set(doc, "currency", currency)
    _read_rate(doc)
    price_type = values.get("price_type") or _setting("default_sales_price_type")
    if price_type:
        pricing._set(doc, "price_type", price_type)
    if values.get("discount_type"):
        pricing._set(doc, "discount_type", values["discount_type"])


# ---------------------------------------------------------------- on create / on copy


@on_create(DOCTYPE)
def on_create_header(doc):
    pricing._set(doc, "posting_date", frappe.utils.nowdate())
    pricing._set(doc, "posting_time", frappe.utils.nowtime())
    if not pricing._get(doc, "operation_kind") or (
        pricing._get(doc, "operation_kind") == COMMISSION and not _setting("use_commission_out")
    ):
        pricing._set(doc, "operation_kind", "sale")
    pricing._set(doc, "name", None)


@on_copy(DOCTYPE)
def on_copy_header(doc, source):
    pricing._set(doc, "name", None)
    pricing._set(doc, "posting_date", frappe.utils.nowdate())
    pricing._set(doc, "posting_time", frappe.utils.nowtime())
    if hasattr(doc, "set"):
        doc.set("serial_numbers", [])
    else:
        doc["serial_numbers"] = []


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    _read_rate(doc)
    taxation = _policy_taxation(doc)
    if taxation:
        pricing._set(doc, "vat_taxation", taxation)
    if _rows(doc):
        confirm("Дата змінилася. Перезаповнити ціни?")
        _refill_prices(doc, only_without_order=True)


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    # the contract of the other kind does not fit; VAT, prices and the rows stay
    pricing._set(doc, "contract", None)
    if pricing._get(doc, "operation_kind") == COMMISSION:
        pricing._set(doc, "customer_order", None)
        for line in _rows(doc):
            pricing._set(line, "row_order", None)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = pricing._get(doc, "organization")
    pricing._set(
        doc, "contract", _main_contract(pricing._get(doc, "counterparty"), organization, _contract_kind(doc))
    )
    pricing._set(doc, "bank_account", _main_bank_account(organization))
    taxation = _policy_taxation(doc)
    if taxation:
        pricing._set(doc, "vat_taxation", taxation)
    warehouse = pricing._get(doc, "warehouse")
    if warehouse and not frappe.has_permission("Business Unit", "read", doc=warehouse):
        pricing._set(doc, "warehouse", None)


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    counterparty = pricing._get(doc, "counterparty")
    pricing._set(
        doc, "contract", _main_contract(counterparty, pricing._get(doc, "organization"), _contract_kind(doc))
    )
    card = pricing._get(doc, "discount_card")
    if card:
        owner = frappe.db.get_value("Discount Card", card, "owner_counterparty")
        if owner and owner != counterparty:
            pricing._set(doc, "discount_card", None)
    order = pricing._get(doc, "customer_order")
    if order and frappe.db.get_value("Customer Order", order, "counterparty") != counterparty:
        pricing._set(doc, "customer_order", None)


@on_change(DOCTYPE, "contract")
def on_change_contract(doc, row=None):
    _apply_contract(doc)
    if pricing._get(doc, "contract") and _rows(doc):
        confirm("Перезаповнити ціни?")
        _refill_prices(doc)


@on_change(DOCTYPE, "customer_order")
def on_change_customer_order(doc, row=None):
    order = pricing._get(doc, "customer_order")
    if not order:
        return
    if not _rows(doc):
        confirm("Заповнити рядки за замовленням?")
        from beeone_app.sales.doctype.sales_shipment.sales_shipment_basis import fill_from_order

        fill_from_order(doc, order)
    for line in _rows(doc):
        if not pricing._get(line, "row_order"):
            pricing._set(line, "row_order", order)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "organization")
def organization_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "counterparty", message="Контрагент „{значення}“ не підходить для цього виду операції")
def counterparty_choice(doc, row=None):
    kind = pricing._get(doc, "operation_kind")
    if kind == PROCESSING:
        return {"deletion_mark": 0, "is_group": 0}
    flag = "is_commission_agent" if kind == COMMISSION else "is_customer"
    return {"deletion_mark": 0, "is_group": 0, flag: 1}


@choice(DOCTYPE, "contract", message="Договір „{значення}“ не підходить для цього документа")
def contract_choice(doc, row=None):
    filters = {"counterparty": pricing._get(doc, "counterparty") or "", "contract_kind": _contract_kind(doc)}
    filters["organization"] = pricing._get(doc, "organization") or ""
    filters["deletion_mark"] = 0
    return filters


def _order_has_remainder(order_name):
    from beeone_app.sales.doctype.customer_order import customer_order_basis as basis

    order = frappe.get_doc("Customer Order", order_name)
    if basis.movements.state_group(order) not in OPEN_GROUPS:
        return False
    return bool(basis._remainder_rows(order, list(order.get("inventory") or []), ("stock",)))


@choice(DOCTYPE, "customer_order", message="Замовлення „{значення}“ не підходить для цього документа")
def customer_order_choice(doc, row=None):
    candidates = frappe.get_all(
        "Customer Order",
        filters={
            "counterparty": pricing._get(doc, "counterparty") or "",
            "organization": pricing._get(doc, "organization") or "",
            "deletion_mark": 0,
        },
        pluck="name",
    )
    # the order already saved in the document is kept even when this very document ships it completely
    name = pricing._get(doc, "name")
    current = frappe.db.get_value(DOCTYPE, name, "customer_order") if name else None
    return {"name": ["in", [n for n in candidates if n == current or _order_has_remainder(n)] or [""]]}
