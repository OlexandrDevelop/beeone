# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Purchase Receipt: filling and «При зміні» of the header and the rows (ZAK-027).

Source of truth: docs/закупівлі/прибуткова-накладна.md («Поведінка полів»). The prices and amounts are counted by
А1з–А3з of beeone_app/purchases/pricing.py (the same as in the Supplier Order), the shared helpers are in
beeone_app/purchases/form_common.py; the checks are in purchase_receipt_checks.py.
"""

import frappe
from frappe.utils import getdate

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.purchases import form_common as common
from beeone_app.purchases import pricing
from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_checks as checks

DOCTYPE = "Purchase Receipt"
TABLES = ("inventory", "expenses", "assets")
EXPENSE_ITEM = "other_expenses"
_get = pricing._get
_set = pricing._set


def _rows(doc, table="inventory"):
    return list(_get(doc, table, []) or [])


def _totals(doc):
    pricing.recalc_totals(doc, TABLES)


def _free_of_order(row) -> bool:
    """А3з refills only the rows without the order of the basis: a row of an order keeps the price of the order row."""
    return bool(_get(row, "row_supplier_order"))


def _refill(doc, question):
    if _rows(doc) or _rows(doc, "expenses"):
        confirm(question, key="refill_prices")
        pricing.refill_prices(doc, "inventory", skip=_free_of_order)
        for row in _rows(doc, "expenses"):
            _price_of_service(doc, row)
        _totals(doc)


# ---------------------------------------------------------------- creation and copying


@on_create(DOCTYPE)
def on_create_purchase_receipt(doc):
    if not _get(doc, "operation_kind"):
        _set(doc, "operation_kind", checks.FROM_SUPPLIER)
    if not _get(doc, "supplier_date") and _get(doc, "posting_date") and not _get(doc, "supplier_order"):
        _set(doc, "supplier_date", getdate(doc.get("posting_date")))


@on_copy(DOCTYPE)
def on_copy_purchase_receipt(doc, source):
    """A copy has a new date and a new number of the supplier document."""
    _set(doc, "supplier_number", None)
    _set(doc, "supplier_date", getdate(_get(doc, "posting_date")) if _get(doc, "posting_date") else None)
    for row in _rows(doc):
        if _get(row, "bin") and _get(doc, "warehouse") != _get(source, "warehouse"):
            _set(row, "bin", None)
    for table in ("serial_numbers",):
        if isinstance(doc, dict):
            doc[table] = []
        else:
            doc.set(table, [])


# ---------------------------------------------------------------- header


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    """The contract is cleared (another kind is needed); for the commission the supplier prices and the VAT are hidden."""
    _set(doc, "contract", None)
    _set(doc, "supplier_order", None)
    if _get(doc, "operation_kind") in (checks.COMMISSION, checks.PROCESSING):
        _set(doc, "register_supplier_prices", 0)
        _set(doc, "incoming_tax_invoice", None)
        _set(doc, "vat_taxation", "not_taxable")
        common.apply_taxation(doc, TABLES)
    contract_kind = checks.KIND_CONTRACTS.get(checks.kind(doc), "with_supplier")
    _set(doc, "contract", common.main_contract(_get(doc, "organization"), _get(doc, "counterparty"), contract_kind))
    common.fill_from_contract(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    contract_kind = checks.KIND_CONTRACTS.get(checks.kind(doc), "with_supplier")
    _set(doc, "contract", common.main_contract(_get(doc, "organization"), _get(doc, "counterparty"), contract_kind))
    common.fill_from_contract(doc)


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    contract_kind = checks.KIND_CONTRACTS.get(checks.kind(doc), "with_supplier")
    _set(doc, "contract", common.main_contract(_get(doc, "organization"), _get(doc, "counterparty"), contract_kind))
    _set(doc, "counterparty_price_type", None)
    common.fill_from_contract(doc)
    order = _get(doc, "supplier_order")
    if order and frappe.db.get_value("Supplier Order", order, "counterparty") != _get(doc, "counterparty"):
        _set(doc, "supplier_order", None)
    _refill(doc, "Змінився постачальник. Перезаповнити ціни?")


@on_change(DOCTYPE, "contract")
def on_change_contract(doc, row=None):
    common.fill_from_contract(doc)
    _refill(doc, "Змінився договір. Перезаповнити ціни?")


@on_change(DOCTYPE, "counterparty_price_type")
def on_change_price_type(doc, row=None):
    common.fill_from_price_type(doc)
    _totals(doc)
    _refill(doc, "Змінився вид цін. Перезаповнити ціни?")


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    common.apply_rate(doc)
    _refill(doc, "Дата змінилася. Перезаповнити ціни?")


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    common.apply_rate(doc)
    _refill(doc, "Змінилася валюта. Перезаповнити ціни?")


@on_change(DOCTYPE, "amount_includes_vat")
def on_change_amount_includes_vat(doc, row=None):
    common.apply_taxation(doc, TABLES)


@on_change(DOCTYPE, "vat_taxation")
def on_change_vat_taxation(doc, row=None):
    if _get(doc, "vat_taxation") != "taxable":
        _set(doc, "incoming_tax_invoice", None)
    common.apply_taxation(doc, TABLES)


@on_change(DOCTYPE, "supplier_order")
def on_change_supplier_order(doc, row=None):
    """The value is carried into the rows without an order; an empty table offers the filling by А6з (the form command)."""
    for row_ in _rows(doc):
        if not _get(row_, "row_supplier_order"):
            _set(row_, "row_supplier_order", _get(doc, "supplier_order"))
    order = _get(doc, "supplier_order")
    if order and not _rows(doc):
        warehouse = frappe.db.get_value("Supplier Order", order, "receipt_warehouse")
        if warehouse:
            _set(doc, "warehouse", warehouse)


@on_change(DOCTYPE, "warehouse")
def on_change_warehouse(doc, row=None):
    """A bin that does not belong to the new warehouse is cleared."""
    for row_ in _rows(doc):
        bin_ = _get(row_, "bin")
        if bin_ and frappe.db.get_value("Storage Bin", bin_, "warehouse") != _get(doc, "warehouse"):
            _set(row_, "bin", None)


# ---------------------------------------------------------------- «Запаси»


def _supplier_sku(doc, row):
    """The supplier SKU of the last record of «Ціни номенклатури контрагентів» for (price type, item, variant), if any."""
    price_type = _get(doc, "counterparty_price_type")
    if not price_type or not _get(row, "item"):
        return None
    found = frappe.get_all(
        "Counterparty Item Price",
        filters={
            "counterparty_price_type": price_type,
            "item": row.item,
            "item_variant": _get(row, "item_variant") or ["is", "not set"],
            "supplier_sku": ["is", "set"],
        },
        pluck="supplier_sku",
        order_by="period desc, creation desc",
        limit=1,
    )
    return found[0] if found else None


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is None:
        return
    common.item_defaults(doc, row)
    _set(row, "row_supplier_order", _get(doc, "supplier_order"))
    _set(row, "supplier_sku", _supplier_sku(doc, row))
    _totals(doc)


@on_change(DOCTYPE, "inventory.item_variant")
def on_change_item_variant(doc, row=None):
    if row is None:
        return
    _set(row, "batch", None)
    price, _warning = pricing.price_for_row(doc, row)
    _set(row, "price", price)
    pricing.recalc_row(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is not None:
        pricing.recalc_row(doc, row)
        common.recount_places(row)
    _totals(doc)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    if row is not None:
        common.uom_changed(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "inventory.places_uom")
def on_change_places_uom(doc, row=None):
    if row is not None:
        common.recount_places(row)


@on_change(DOCTYPE, "inventory.price")
def on_change_price(doc, row=None):
    if row is not None:
        pricing.recalc_row(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "inventory.amount")
def on_change_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_amount(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "inventory.vat_rate")
def on_change_vat_rate(doc, row=None):
    if row is not None:
        pricing.count_vat(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "inventory.vat_amount")
def on_change_vat_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_vat_amount(doc, row)
    _totals(doc)


# ---------------------------------------------------------------- «Витрати»


def _price_of_service(doc, row):
    """The last price of the service of this supplier (А1з step 2 for the service)."""
    probe = {"item": _get(row, "expense_item"), "conversion_factor": 1, "vat_rate": _get(row, "vat_rate")}
    price, _warning = pricing.price_for_row(doc, probe)
    _set(row, "price", price)
    pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "expenses.expense_item")
def on_change_expense_item(doc, row=None):
    if row is None:
        return
    item = _get(row, "expense_item")
    if not item:
        return
    _set(row, "qty", 1)
    if not _get(row, "income_expense_item"):
        # the expense item of a new row is «Інші витрати» (docs/закупівлі/прибуткова-накладна.md, ТЧ «Витрати»)
        _set(row, "income_expense_item", frappe.db.get_value("Income Expense Item", {"predefined_id": EXPENSE_ITEM}, "name"))
    vat_rate = frappe.db.get_value("Item", item, "vat_rate")
    _set(row, "vat_rate", common.exempt_vat_rate() if _get(doc, "vat_taxation", "taxable") != "taxable" else vat_rate)
    _set(row, "content", None)
    _price_of_service(doc, row)
    _totals(doc)


@on_create(DOCTYPE)
def fill_expense_items(doc):
    """A row of «Витрати» created with the document gets the expense item «Інші витрати»."""
    item = frappe.db.get_value("Income Expense Item", {"predefined_id": EXPENSE_ITEM}, "name")
    for row in _rows(doc, "expenses"):
        if not _get(row, "income_expense_item"):
            _set(row, "income_expense_item", item)


@on_change(DOCTYPE, "expenses.qty")
def on_change_expense_qty(doc, row=None):
    if row is not None:
        pricing.recalc_row(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "expenses.price")
def on_change_expense_price(doc, row=None):
    if row is not None:
        pricing.recalc_row(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "expenses.amount")
def on_change_expense_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_amount(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "expenses.vat_rate")
def on_change_expense_vat_rate(doc, row=None):
    if row is not None:
        pricing.count_vat(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "expenses.vat_amount")
def on_change_expense_vat_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_vat_amount(doc, row)
    _totals(doc)


# ---------------------------------------------------------------- «Майно»


@on_change(DOCTYPE, "assets.asset")
def on_change_asset(doc, row=None):
    if row is None:
        return
    _set(row, "vat_rate", common.exempt_vat_rate() if _get(doc, "vat_taxation", "taxable") != "taxable" else common.setting("default_vat_rate"))
    _set(row, "content", None)
    pricing.count_vat(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "assets.amount")
def on_change_asset_amount(doc, row=None):
    if row is not None:
        pricing.count_vat(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "assets.vat_rate")
def on_change_asset_vat_rate(doc, row=None):
    if row is not None:
        pricing.count_vat(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "assets.vat_amount")
def on_change_asset_vat_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_vat_amount(doc, row)
    _totals(doc)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "counterparty", message="Контрагент „{значення}“ не підходить для цього документа")
def counterparty_choice(doc, row=None):
    # the filter «Постачальник»/«Комітент» is soft: a counterparty without the flag is still accepted by the save checks
    return {"is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "contract")
def contract_choice(doc, row=None):
    return {
        "counterparty": _get(doc, "counterparty") or "",
        "organization": _get(doc, "organization") or "",
        "contract_kind": checks.KIND_CONTRACTS.get(checks.kind(doc), "with_supplier"),
        "deletion_mark": 0,
    }


@choice(DOCTYPE, "counterparty_price_type")
def price_type_choice(doc, row=None):
    return {"counterparty": _get(doc, "counterparty") or "", "disabled": 0}


@choice(DOCTYPE, "warehouse")
def warehouse_choice(doc, row=None):
    return {"unit_type": ["in", ["warehouse", "retail_store"]], "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "department")
def department_choice(doc, row=None):
    return {"unit_type": "department", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "inventory.item_variant")
def variant_choice(doc, row=None):
    return {"item": _get(row, "item") or ""} if row is not None else {}


@choice(DOCTYPE, "inventory.batch")
def batch_choice(doc, row=None):
    return {"item": _get(row, "item") or ""} if row is not None else {}


@choice(DOCTYPE, "inventory.bin")
def bin_choice(doc, row=None):
    return {"warehouse": _get(doc, "warehouse") or "", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "expenses.income_expense_item", message="Стаття „{значення}“ не є статтею витрат")
def expense_item_kind_choice(doc, row=None):
    return {"item_kind": "expense", "is_group": 0}


@choice(DOCTYPE, "assets.asset")
def asset_choice(doc, row=None):
    return {"is_group": 0, "deletion_mark": 0, "asset_state": "not_accepted"}


# ---------------------------------------------------------------- «Тара» (ZAK-041)


def _packaging_amount(row):
    return round(float(_get(row, "quantity") or 0) * float(_get(row, "price") or 0), 2)


def _packaging_totals(doc):
    """The deposit of the packaging is shown apart: it is not in document_amount and vat_amount (the debt is without VAT)."""
    rows = _rows(doc, "packaging")
    for row in rows:
        _set(row, "amount", _packaging_amount(row))
    _set(doc, "packaging_amount", round(sum(float(_get(row, "amount") or 0) for row in rows), 2))


@totals(DOCTYPE)
def calc_packaging_totals(doc):
    if _rows(doc, "packaging") and _get(doc, "operation_kind") != checks.FROM_SUPPLIER:
        kind = _get(doc, "operation_kind")
        frappe.throw(f"Для виду „{checks.KIND_TITLES.get(kind, kind)}“ ТЧ „Тара“ недоступна")
    _packaging_totals(doc)


@on_change(DOCTYPE, "packaging.item")
def on_change_packaging_item(doc, row=None):
    if row is None:
        return
    item = _get(row, "item")
    _set(row, "price", frappe.db.get_value("Item", item, "deposit_price") or 0 if item else 0)
    _packaging_totals(doc)


@on_change(DOCTYPE, "packaging.quantity")
def on_change_packaging_quantity(doc, row=None):
    _packaging_totals(doc)


@on_change(DOCTYPE, "packaging.price")
def on_change_packaging_price(doc, row=None):
    _packaging_totals(doc)


@choice(DOCTYPE, "packaging.item", message="Номенклатура „{значення}“ не є зворотною тарою")
def packaging_item_choice(doc, row=None):
    return {"item_type": "stock", "is_returnable_packaging": 1, "is_group": 0}
