# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Purchases: «При зміні» helpers shared by the forms of the Supplier Order and the Purchase Receipt.

Source of truth: «Поведінка полів» of docs/закупівлі/замовлення-постачальнику.md and docs/закупівлі/прибуткова-накладна.md.
The prices and amounts are counted by А1з–А4з of `pricing.py`.
"""

import frappe

from beeone_app.purchases import pricing

_get = pricing._get
_set = pricing._set


def setting(fieldname):
    """A constant of BeeOne Settings; None when the setting does not exist."""
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def main_contract(organization, counterparty, kind="with_supplier"):
    """The main contract of the kind for the organization: the first one not marked for deletion."""
    if not organization or not counterparty:
        return None
    return frappe.db.get_value(
        "Counterparty Contract",
        {"organization": organization, "counterparty": counterparty, "contract_kind": kind, "deletion_mark": 0},
        "name",
        order_by="creation asc",
    )


def fill_from_contract(doc):
    """The currency of the settlements and the price type of the contract."""
    contract = _get(doc, "contract")
    if not contract:
        return
    currency, price_type = frappe.db.get_value("Counterparty Contract", contract, ["settlement_currency", "counterparty_price_type"])
    if currency:
        _set(doc, "currency", currency)
        apply_rate(doc)
    if price_type:
        _set(doc, "counterparty_price_type", price_type)
        fill_from_price_type(doc)


def default_price_type(doc):
    """The price type of the contract, else the default price type of the supplier."""
    contract = _get(doc, "contract")
    price_type = frappe.db.get_value("Counterparty Contract", contract, "counterparty_price_type") if contract else None
    if not price_type and _get(doc, "counterparty"):
        price_type = frappe.db.get_value(
            "Counterparty Price Type", {"counterparty": doc.get("counterparty"), "is_default": 1, "disabled": 0}, "name"
        )
    _set(doc, "counterparty_price_type", price_type)
    fill_from_price_type(doc)


def fill_from_price_type(doc):
    price_type = _get(doc, "counterparty_price_type")
    if not price_type:
        return
    currency, includes_vat = frappe.db.get_value("Counterparty Price Type", price_type, ["currency", "amount_includes_vat"])
    if currency:
        _set(doc, "currency", currency)
        apply_rate(doc)
    _set(doc, "amount_includes_vat", 1 if includes_vat else 0)


def apply_rate(doc):
    """The rate and the multiplicity of the currency on the date of the document (the amounts stay)."""
    rate, multiplicity = pricing.sales_pricing._currency_rate(_get(doc, "currency"), pricing._date(doc))
    _set(doc, "exchange_rate", float(rate))
    _set(doc, "exchange_multiplicity", int(multiplicity))


def exempt_vat_rate():
    """The rate «Без ПДВ» (created when the database has none yet)."""
    name = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")
    if name:
        return name
    return frappe.get_doc({"doctype": "VAT Rate", "vat_name": "Без ПДВ", "vat_kind": "exempt", "rate": 0}).insert(
        ignore_permissions=True
    ).name


def apply_taxation(doc, tables=("inventory",)):
    """«Не оподатковується» → the rate «Без ПДВ» in the rows, then the amounts of the rows are recounted."""
    for table in tables:
        for row in _get(doc, table, []) or []:
            if _get(doc, "vat_taxation", "taxable") != "taxable" and _get(row, "vat_rate"):
                _set(row, "vat_rate", exempt_vat_rate())
            pricing.count_vat(doc, row)
    pricing.recalc_totals(doc, tables)


def item_defaults(doc, row, *, with_unit=True):
    """The item of a row changed: the main unit, qty 1, the VAT rate of the item, the price by А1з, А2з."""
    item = _get(row, "item")
    if not item:
        return
    values = frappe.db.get_value("Item", item, ["stock_uom", "vat_rate"], as_dict=True)
    if with_unit:
        for field in ("item_variant", "batch", "bin"):
            if field in _row_fields(row):
                _set(row, field, None)
        from beeone_app.products.platform import get_document_uom

        unit = get_document_uom(item)
        _set(row, "uom_doctype", unit["uom_doctype"])
        _set(row, "uom", unit["uom"])
        _set(row, "conversion_factor", unit["conversion_factor"])
    _set(row, "qty", 1)
    if with_unit and "places_uom" in _row_fields(row):
        from beeone_app.products.platform import fill_places

        fill_places(row, reset_unit=True)
    vat_rate = values.vat_rate
    if _get(doc, "vat_taxation", "taxable") != "taxable":
        vat_rate = exempt_vat_rate()
    _set(row, "vat_rate", vat_rate)
    _set(row, "content", None)
    price, _warning = pricing.price_for_row(doc, row)
    _set(row, "price", price)
    pricing.recalc_row(doc, row)


def _row_fields(row):
    if isinstance(row, dict):
        return set(row) | {"item_variant", "batch", "bin"}
    return {field.fieldname for field in row.meta.fields}


def uom_changed(doc, row):
    """The unit changed: the factor from the catalog, the price in proportion to the factors (`price / k_old × k_new`), А2з."""
    item, uom = _get(row, "item"), _get(row, "uom")
    if not item or not uom:
        return
    old = pricing._dec(_get(row, "conversion_factor", 1)) or pricing.Decimal(1)
    factor = pricing.Decimal(1)
    if _get(row, "uom_doctype") == "Item UOM":
        factor = pricing._dec(frappe.db.get_value("Item UOM", uom, "conversion_factor")) or factor
    _set(row, "conversion_factor", float(factor))
    _set(row, "price", float(pricing._round2(pricing._dec(_get(row, "price")) / old * factor)))
    pricing.recalc_row(doc, row)
    recount_places(row)


def recount_places(row):
    """The quantity or the unit of a row changed: «Кількість місць» = ceil(qty × factor / factor of the places unit)."""
    if "places_uom" in _row_fields(row):
        from beeone_app.products.platform import fill_places

        fill_places(row)
