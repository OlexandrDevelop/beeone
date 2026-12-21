# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Shipment: «При зміні», choices, picking and scanner of the identity columns of the «Запаси» table —
item, variant, batch, stock owner, consignor contract, bin (PRD-062).

Source of truth: docs/продажі/видаткова-накладна.md (section «Поведінка полів › ТЧ «Запаси»»).
Quantity, unit, price, amount and VAT are counted by `customer_order/pricing.py` (PRD-023, PRD-063);
the server checks of the same columns are in `sales_shipment_items_checks.py`.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy
from beeone_app.products.platform import fill_places
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_shipment.sales_shipment_header2_form import (
    _discount_percent,
    _exempt_vat_rate,
)

DOCTYPE = "Sales Shipment"
TABLE = "inventory"
STOCK_ITEM_TYPES = ("stock", "bundle")
CONSIGNED = "consigned"
OWN = "own"
SALE = "sale"
CONSIGNOR_KIND = "with_consignor"


def _setting(fieldname):
    """A constant of BeeOne Settings; None when the setting does not exist."""
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def _rows(doc):
    return list(pricing._get(doc, TABLE, []))


def _date(doc):
    return str(pricing._get(doc, "posting_date") or frappe.utils.today())[:10]


# ---------------------------------------------------------------- balances


def _signed_sum(doctype, filters):
    """Balance of a register: receipts minus expenses of the rows that match `filters`."""
    conditions = ["1 = 1"]
    values = {}
    for key, value in filters.items():
        if value is None:
            continue
        conditions.append(f"`{key}` = %({key})s")
        values[key] = value
    result = frappe.db.sql(
        f"select coalesce(sum(qty), 0) "
        f"from `tab{doctype}` where {' and '.join(conditions)}",
        values,
    )
    return float(result[0][0]) if result else 0.0


def stock_balance(organization, warehouse, item, item_variant=None, batch=None, bin_=None):
    """Free balance of own stock (register «Запаси» / «Запаси на складах» for a bin)."""
    if bin_:
        return _signed_sum(
            "Stock In Warehouses",
            {"warehouse": warehouse, "bin": bin_, "item": item, "item_variant": item_variant, "batch": batch},
        )
    return _signed_sum(
        "Stock",
        {
            "organization": organization,
            "warehouse": warehouse,
            "item": item,
            "item_variant": item_variant,
            "batch": batch,
        },
    )


def accepted_balance(organization, item, contract=None, batch=None, item_variant=None):
    """Balance of the stock accepted for commission and not yet sold (register «Запаси на комісії»)."""
    return _signed_sum(
        "Consignment Stock",
        {
            "organization": organization,
            "kind": "accepted",
            "state": "on_hand",
            "item": item,
            "contract": contract,
            "batch": batch,
            "item_variant": item_variant,
        },
    )


def accepted_contracts(organization, item):
    """Contracts of consignors under which `item` is accepted and still on hand."""
    rows = frappe.db.sql(
        "select contract from `tabConsignment Stock` where organization = %s and kind = 'accepted' "
        "and state = 'on_hand' and item = %s and contract is not null and contract != '' "
        "group by contract having sum(qty) > 0",
        (organization, item),
    )
    return [row[0] for row in rows]


def _batches_with_balance(doc, row, order="asc"):
    """Batches of the item of the row with a positive balance on the warehouse, the oldest first."""
    item = pricing._get(row, "item")
    batches = frappe.get_all(
        "Item Batch",
        filters={"item": item, "disabled": 0},
        fields=["name", "manufacturing_date", "creation"],
    )
    found = []
    for batch in batches:
        balance = stock_balance(
            pricing._get(doc, "organization"),
            pricing._get(doc, "warehouse"),
            item,
            pricing._get(row, "item_variant") or None,
            batch.name,
        )
        if balance > 0:
            found.append(batch)
    found.sort(key=lambda b: (str(b.manufacturing_date or b.creation), b.name), reverse=order == "desc")
    return [b.name for b in found]


def _uses_fifo(doc, item):
    """The write-off method of the item; an empty one is taken from the accounting policy of the organization."""
    method = frappe.db.get_value("Item", item, "write_off_method")
    if method:
        return method == "fifo"
    organization = pricing._get(doc, "organization")
    if not organization:
        return False
    cost_method = frappe.db.get_value(
        "Accounting Policy",
        {"organization": organization, "valid_from": ["<=", _date(doc)]},
        "cost_method",
        order_by="valid_from desc",
    )
    return cost_method == "fifo"


# ---------------------------------------------------------------- the item


def _fill_vat_and_price(doc, row, values):
    vat_rate = values.vat_rate
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        vat_rate = _exempt_vat_rate()
    pricing._set(row, "vat_rate", vat_rate)
    pricing._set(row, "discount_percent", float(_discount_percent(doc)))
    price, warning = pricing.price_for_row(doc, row)
    pricing._set(row, "price", price)
    if warning:
        frappe.msgprint(warning, indicator="orange")


def fill_row_by_item(doc, row):
    """«При зміні» of `item`, steps 1–9; a set (bundle) is not handled here (see `expand_bundle`)."""
    item = pricing._get(row, "item")
    values = frappe.db.get_value("Item", item, ["stock_uom", "vat_rate", "use_batches"], as_dict=True) if item else None
    if not values:
        return
    for fieldname in ("item_variant", "batch", "bin"):  # 1
        pricing._set(row, fieldname, None)
    from beeone_app.products.platform import get_document_uom
    doc_uom = get_document_uom(item)
    pricing._set(row, "uom_doctype", doc_uom["uom_doctype"])  # 2
    pricing._set(row, "uom", doc_uom["uom"])
    pricing._set(row, "conversion_factor", doc_uom["conversion_factor"])
    pricing._set(row, "qty", 1)  # 3
    fill_places(row, reset_unit=True)  # places unit of the item, «Кількість місць»
    _fill_vat_and_price(doc, row, values)  # 4–6
    pricing._set(row, "content", None)  # 7
    if _setting("use_batches") and values.use_batches and _uses_fifo(doc, item):  # 8
        batches = _batches_with_balance(doc, row)
        if batches:
            pricing._set(row, "batch", batches[0])
    pricing.recalc_row(doc, row)  # 9


def expand_bundle(doc, row):
    """A set is replaced by the rows of its components (decision: as in 1С:УНФ); returns the new rows."""
    item = pricing._get(row, "item")
    components = frappe.get_all(
        "Item Bundle Item",
        filters={"parent": item, "parenttype": "Item Bundle"},
        fields=["component", "item_variant", "qty", "uom", "conversion_factor"],
        order_by="idx asc",
    )
    if not components:
        return []
    position = _rows(doc).index(row) if row in _rows(doc) else len(_rows(doc))
    created = []
    for component in components:
        new = frappe.new_doc("Sales Shipment Inventory", parent_doc=doc, parentfield=TABLE) if hasattr(
            doc, "append"
        ) else {}
        pricing._set(new, "item", component.component)
        pricing._set(new, "stock_owner", OWN)
        fill_row_by_item(doc, new)
        if component.item_variant:
            pricing._set(new, "item_variant", component.item_variant)
            price, _warning = pricing.price_for_row(doc, new)
            pricing._set(new, "price", price)
        if component.uom:
            # the unit of the component is a classifier unit with its own factor, not the packing of the document unit
            pricing._set(new, "uom_doctype", "UOM")
            pricing._set(new, "uom", component.uom)
            pricing._set(new, "conversion_factor", component.conversion_factor or 1)
            price, _warning = pricing.price_for_row(doc, new)  # base price × the factor of the component
            pricing._set(new, "price", price)
        pricing._set(new, "qty", (component.qty or 1) * (pricing._get(row, "qty") or 1))
        fill_places(new)
        pricing.recalc_row(doc, new)
        created.append(new)
    rows = _rows(doc)
    rest = [r for r in rows if r is not row]
    ordered = rest[:position] + created + rest[position:]
    if hasattr(doc, "set"):
        doc.set(TABLE, ordered)
    else:
        doc[TABLE] = ordered
    pricing.renumber(doc)
    return created


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is None or not pricing._get(row, "item"):
        return
    if frappe.db.get_value("Item", pricing._get(row, "item"), "item_type") == "bundle":
        if expand_bundle(doc, row):
            return
    fill_row_by_item(doc, row)


@on_change(DOCTYPE, "inventory.item_variant")
def on_change_item_variant(doc, row=None):
    if row is None:
        return
    batch = pricing._get(row, "batch")
    if batch and stock_balance(
        pricing._get(doc, "organization"),
        pricing._get(doc, "warehouse"),
        pricing._get(row, "item"),
        pricing._get(row, "item_variant") or None,
        batch,
    ) <= 0:
        pricing._set(row, "batch", None)
    price, warning = pricing.price_for_row(doc, row)  # A1, then A2
    pricing._set(row, "price", price)
    if warning:
        frappe.msgprint(warning, indicator="orange")
    pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.batch")
def on_change_batch(doc, row=None):
    if row is None:
        return
    bin_ = pricing._get(row, "bin")
    batch = pricing._get(row, "batch")
    if bin_ and batch and stock_balance(
        None, pricing._get(doc, "warehouse"), pricing._get(row, "item"), pricing._get(row, "item_variant") or None, batch, bin_
    ) <= 0:
        pricing._set(row, "bin", None)


# ---------------------------------------------------------------- stock owner, consignor contract


@on_change(DOCTYPE, "inventory.stock_owner")
def on_change_stock_owner(doc, row=None):
    if row is None:
        return
    pricing._set(row, "batch", None)
    pricing._set(row, "bin", None)
    contract = None
    if pricing._get(row, "stock_owner") == CONSIGNED:
        contracts = accepted_contracts(pricing._get(doc, "organization"), pricing._get(row, "item"))
        contract = contracts[0] if len(contracts) == 1 else None
    pricing._set(row, "consignor_contract", contract)
    # the price stays: A1 is the same for both owners


@on_change(DOCTYPE, "inventory.consignor_contract")
def on_change_consignor_contract(doc, row=None):
    if row is None:
        return
    batch = pricing._get(row, "batch")
    contract = pricing._get(row, "consignor_contract")
    if batch and accepted_balance(
        pricing._get(doc, "organization"), pricing._get(row, "item"), contract, batch
    ) <= 0:
        pricing._set(row, "batch", None)


# ---------------------------------------------------------------- picking, scanner, copy


def _free_in_accepted_only(doc, item, item_variant=None):
    """True when the item is on hand only as accepted for commission (not in own stock)."""
    organization = pricing._get(doc, "organization")
    own = stock_balance(organization, pricing._get(doc, "warehouse"), item, item_variant)
    return own <= 0 and accepted_balance(organization, item, item_variant=item_variant) > 0


def _commission_in_allowed(doc):
    return bool(_setting("use_commission_in")) and (pricing._get(doc, "operation_kind") or SALE) == SALE


def add_item(doc, item, item_variant=None, batch=None, uom=None):
    """Picking and scanner: the row with the same position gets `qty` + 1, otherwise a new row is added."""
    stock_owner = (
        CONSIGNED if _commission_in_allowed(doc) and _free_in_accepted_only(doc, item, item_variant) else OWN
    )
    for row in _rows(doc):
        if (
            pricing._get(row, "item") == item
            and (pricing._get(row, "item_variant") or None) == (item_variant or None)
            and (pricing._get(row, "batch") or None) == (batch or None)
            and (pricing._get(row, "stock_owner") or OWN) == stock_owner
            and (not uom or pricing._get(row, "uom") == uom)
        ):
            pricing._set(row, "qty", pricing._get(row, "qty") + 1)
            pricing.recalc_row(doc, row)
            fill_places(row)
            return row
    new = doc.append(TABLE, {"item": item}) if hasattr(doc, "append") else {"item": item}
    pricing._set(new, "stock_owner", stock_owner)
    if frappe.db.get_value("Item", item, "item_type") == "bundle":
        created = expand_bundle(doc, new)
        if created:
            return created[0]
    fill_row_by_item(doc, new)
    if item_variant:
        pricing._set(new, "item_variant", item_variant)
        on_change_item_variant(doc, new)
    if batch:
        pricing._set(new, "batch", batch)
    if uom:
        pricing._set(new, "uom", uom)
        fill_places(new)
    if stock_owner == CONSIGNED:
        on_change_stock_owner(doc, new)
    pricing.renumber(doc)
    return new


def add_by_barcode(doc, barcode):
    """Scanner: finds the position of a barcode and adds it like the picking does."""
    found = frappe.db.get_value(
        "Item Barcode", {"barcode": barcode}, ["item", "item_variant", "batch", "uom"], as_dict=True
    )
    if not found:
        frappe.throw(f"Штрихкод „{barcode}“ не знайдено")
    return add_item(doc, found.item, found.item_variant, found.batch, found.uom)


@on_copy(DOCTYPE)
def on_copy_items(doc, source):
    """A copy keeps the bin only for the same warehouse; rows are renumbered."""
    same = pricing._get(doc, "warehouse") == pricing._get(source, "warehouse")
    for row in _rows(doc):
        if not same:
            pricing._set(row, "bin", None)
    pricing.renumber(doc)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "inventory.item")
def item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": ["in", list(STOCK_ITEM_TYPES)]}


@choice(DOCTYPE, "inventory.item_variant")
def item_variant_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    if not item:
        return {"disabled": 0}
    category = frappe.db.get_value("Item", item, "category")
    names = frappe.get_all("Item Variant", filters={"item": item}, pluck="name")
    if category:
        names += frappe.get_all("Item Variant", filters={"item_category": category, "item": ["is", "not set"]}, pluck="name")
    return {"disabled": 0, "name": ["in", names or [""]]}


@choice(DOCTYPE, "inventory.batch")
def batch_choice(doc, row=None):
    if row is None or not pricing._get(row, "item"):
        return {"disabled": 0}
    if pricing._get(row, "stock_owner") == CONSIGNED:
        return {"disabled": 0, "item": pricing._get(row, "item")}
    names = _batches_with_balance(doc, row)
    return {"disabled": 0, "item": pricing._get(row, "item"), "name": ["in", names or [""]]}


@choice(DOCTYPE, "inventory.consignor_contract")
def consignor_contract_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    filters = {
        "contract_kind": CONSIGNOR_KIND,
        "organization": pricing._get(doc, "organization") or "",
        "deletion_mark": 0,
    }
    if item:
        filters["name"] = ["in", accepted_contracts(pricing._get(doc, "organization"), item) or [""]]
    return filters


@choice(DOCTYPE, "inventory.bin")
def bin_choice(doc, row=None):
    filters = {"warehouse": pricing._get(doc, "warehouse") or "", "deletion_mark": 0, "is_group": 0}
    item = pricing._get(row, "item") if row is not None else None
    if item:
        rows = frappe.db.sql(
            "select bin from `tabStock In Warehouses` where warehouse = %s and item = %s and bin is not null "
            "group by bin having sum(qty) != 0",
            (pricing._get(doc, "warehouse"), item),
        )
        filters["name"] = ["in", [r[0] for r in rows] or [""]]
    return filters
