# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Return: «При зміні», choices, visibility and save checks of the identity columns of the «Запаси» table —
№, item, variant, batch, bin, shipment row, order of the row (PRD-112).

Source of truth: docs/продажі/повернення-від-покупця.md (section «Поведінка полів › ТЧ «Запаси»»).
Fill by the base shipment (А9) is in `customer_return_fill.py`; quantity, unit, price, sums and VAT are PRD-113,
the checks of posting are PRD-114. The arithmetic is A2 of `customer_order/pricing.py`.
"""

import frappe
from frappe import _

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, totals
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_return.customer_return_registry import save_check

DOCTYPE = "Customer Return"
TABLE = "inventory"
BASE_DOCTYPE = "Sales Shipment"
COMMISSION = "from_commission_agent"
STOCK_ITEM_TYPE = "stock"
ORDER_CANCELED_GROUP = "canceled"


def _setting(fieldname):
    """A constant of BeeOne Settings; None when the setting does not exist."""
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def _rows(doc):
    return list(pricing._get(doc, TABLE, []) or [])


def _base(doc):
    return pricing._get(doc, "base_shipment")


def _base_rows(doc):
    """Rows of the «Запаси» table of the base shipment; empty without a base."""
    base = _base(doc)
    if not base or not frappe.db.exists(BASE_DOCTYPE, base):
        return []
    return list(frappe.get_doc(BASE_DOCTYPE, base).get(TABLE) or [])


def _base_row_of_item(doc, item, shipment_row=None):
    rows = _base_rows(doc)
    if shipment_row and 0 < int(shipment_row) <= len(rows):
        return rows[int(shipment_row) - 1]
    return next((row for row in rows if row.get("item") == item), None)


def _item_name(item):
    return frappe.db.get_value("Item", item, "item_name") or item


def _row_no(row, fallback=0):
    return pricing._get(row, "idx") or fallback


def _default_bin(warehouse):
    """The default bin of a warehouse that keeps address storage; None otherwise."""
    if not warehouse or not frappe.db.get_value("Business Unit", warehouse, "use_bins"):
        return None
    return frappe.db.get_value("Storage Bin", {"warehouse": warehouse, "is_default": 1, "deletion_mark": 0}, "name")


def _price_context(doc):
    """The document seen by A1: the price type is the one of the contract (the return has no price type of its own)."""
    contract = pricing._get(doc, "contract")
    price_type = frappe.db.get_value("Counterparty Contract", contract, "price_type") if contract else None
    return {
        "price_type": price_type,
        "posting_date": pricing._get(doc, "posting_date"),
        "currency": pricing._get(doc, "currency"),
        "exchange_rate": pricing._get(doc, "exchange_rate", 1),
        "exchange_multiplicity": pricing._get(doc, "exchange_multiplicity", 1),
        "vat_taxation": pricing._get(doc, "vat_taxation", "taxable"),
        "amount_includes_vat": pricing._get(doc, "amount_includes_vat", 0),
    }


# ---------------------------------------------------------------- №


@totals(DOCTYPE)
def renumber_inventory(doc):
    """The numbers of the rows are 1…N after every add and delete."""
    pricing.renumber(doc, TABLE)


# ---------------------------------------------------------------- the item


def fill_row_by_item(doc, row):
    """«При зміні» of `item`: dependants are cleared, unit is the document one, quantity 1, VAT rate, price, A2."""
    item = pricing._get(row, "item")
    values = frappe.db.get_value("Item", item, ["stock_uom", "vat_rate"], as_dict=True) if item else None
    if not values:
        return
    for fieldname in ("item_variant", "batch", "bin", "shipment_row"):
        pricing._set(row, fieldname, None)
    from beeone_app.products.platform import get_document_uom
    doc_uom = get_document_uom(item)
    pricing._set(row, "uom_doctype", doc_uom["uom_doctype"])
    pricing._set(row, "uom", doc_uom["uom"])
    pricing._set(row, "conversion_factor", doc_uom["conversion_factor"])
    pricing._set(row, "qty", 1)
    base_row = _base_row_of_item(doc, item)
    bin_ = (base_row.get("bin") if base_row else None) or _default_bin(pricing._get(doc, "warehouse"))
    pricing._set(row, "bin", bin_)
    if pricing._get(doc, "operation_kind") != COMMISSION:
        vat_rate = values.vat_rate
        if pricing._get(doc, "vat_taxation") == "not_taxable":
            from beeone_app.sales.doctype.customer_return.customer_return_header2_form import _exempt_vat_rate

            vat_rate = _exempt_vat_rate()
        pricing._set(row, "vat_rate", vat_rate)
        if base_row and pricing._dec(base_row.get("qty")):
            # the price of the base row is already after the discount and is not read from the price list again
            unit = pricing._dec(base_row.get("amount")) / pricing._dec(base_row.get("qty"))
            unit = unit / (pricing._dec(base_row.get("conversion_factor") or 1) or pricing.Decimal(1))
            pricing._set(row, "price", float(pricing._round2(unit)))
        else:
            price, warning = pricing.price_for_row(_price_context(doc), row)
            pricing._set(row, "price", price)
            if warning:
                frappe.msgprint(warning, indicator="orange")
    pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is None or not pricing._get(row, "item"):
        return
    fill_row_by_item(doc, row)


@choice(DOCTYPE, "inventory.item")
def item_choice(doc, row=None):
    filters = {"is_group": 0, "disabled": 0, "item_type": STOCK_ITEM_TYPE}
    rows = _base_rows(doc)
    if _base(doc):
        filters["name"] = ["in", sorted({r.get("item") for r in rows if r.get("item")}) or [""]]
    return filters


# ---------------------------------------------------------------- variant, batch


def _batch_matches_variant(doc, row):
    """False when the batch is known to belong to another variant of the item."""
    item, variant, batch = (pricing._get(row, f) for f in ("item", "item_variant", "batch"))
    base_rows = _base_rows(doc)
    if base_rows:
        return any(
            r.get("item") == item
            and (r.get("item_variant") or None) == (variant or None)
            and (r.get("batch") or None) == batch
            for r in base_rows
        )
    known = frappe.db.sql(
        "select count(*), coalesce(sum(case when coalesce(item_variant, '') = %s then 1 else 0 end), 0) "
        "from `tabStock` where item = %s and batch = %s",
        (variant or "", item, batch),
    )
    total, same = known[0] if known else (0, 0)
    return not total or bool(same)


@on_change(DOCTYPE, "inventory.item_variant")
def on_change_item_variant(doc, row=None):
    if row is None:
        return
    if pricing._get(row, "batch") and not _batch_matches_variant(doc, row):
        pricing._set(row, "batch", None)


@choice(DOCTYPE, "inventory.item_variant")
def item_variant_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    if not item:
        return {"disabled": 0}
    base_rows = [r for r in _base_rows(doc) if r.get("item") == item]
    if base_rows:
        names = sorted({r.get("item_variant") for r in base_rows if r.get("item_variant")})
        return {"disabled": 0, "item": item, "name": ["in", names or [""]]}
    return {"disabled": 0, "item": item}


@choice(DOCTYPE, "inventory.batch")
def batch_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    if not item:
        return {"disabled": 0}
    filters = {"disabled": 0, "item": item}
    base_rows = [r for r in _base_rows(doc) if r.get("item") == item]
    if base_rows:
        variant = pricing._get(row, "item_variant")
        names = sorted(
            {r.get("batch") for r in base_rows if r.get("batch") and (not variant or r.get("item_variant") == variant)}
        )
        filters["name"] = ["in", names or [""]]
    return filters


@choice(DOCTYPE, "inventory.bin")
def bin_choice(doc, row=None):
    return {"warehouse": pricing._get(doc, "warehouse") or "", "deletion_mark": 0, "is_group": 0}


@choice(DOCTYPE, "inventory.row_order")
def row_order_choice(doc, row=None):
    """Orders of this counterparty and organization, not canceled."""
    filters = {
        "counterparty": pricing._get(doc, "counterparty") or "",
        "organization": pricing._get(doc, "organization") or "",
    }
    canceled = frappe.get_all("Customer Order State", filters={"state_group": ORDER_CANCELED_GROUP}, pluck="name")
    if canceled:
        filters["order_state"] = ["not in", canceled]
    return filters


# ---------------------------------------------------------------- visibility


def row_field_state(doc, field):
    """Availability of a column of «Запаси»: {"read_only": bool, "hidden": bool}."""
    read_only = hidden = False
    if field == "idx":
        read_only = True
    elif field == "item_variant":
        hidden = not _setting("use_item_variants")
    elif field == "batch":
        hidden = not _setting("use_batches")
    elif field == "bin":
        warehouse = pricing._get(doc, "warehouse")
        addressed = bool(warehouse and frappe.db.get_value("Business Unit", warehouse, "use_bins"))
        hidden = not (_setting("use_storage_bins") and addressed)
    elif field == "shipment_row":
        read_only = hidden = True
    elif field == "row_order":
        hidden = pricing._get(doc, "operation_kind") == COMMISSION
    return {"read_only": read_only, "hidden": hidden}


# ---------------------------------------------------------------- server checks


@save_check
def check_lines_identity(doc):
    base = _base(doc)
    base_rows = _base_rows(doc)
    base_items = {r.get("item") for r in base_rows}
    for position, row in enumerate(_rows(doc), start=1):
        no = _row_no(row, position)
        item = pricing._get(row, "item")
        if not item:
            continue
        if base and item not in base_items:
            frappe.throw(
                _("Номенклатуру „{0}“ (рядок {1}) не відвантажено за накладною „{2}“").format(
                    _item_name(item), no, base
                ),
                frappe.ValidationError,
            )
        _check_batch(row, no)
        _check_bin(doc, row, no)
        _check_shipment_row(row, base, base_rows)
        _check_row_order(doc, row, no)


def _check_batch(row, no):
    batch = pricing._get(row, "batch")
    if not batch:
        return
    batch_item, batch_no = frappe.db.get_value("Item Batch", batch, ["item", "batch_no"])
    if batch_item != pricing._get(row, "item"):
        frappe.throw(
            _("Партія „{0}“ не належить номенклатурі „{1}“ (рядок {2})").format(
                batch_no or batch, _item_name(pricing._get(row, "item")), no
            ),
            frappe.ValidationError,
        )


def _check_bin(doc, row, no):
    bin_ = pricing._get(row, "bin")
    if bin_ and frappe.db.get_value("Storage Bin", bin_, "warehouse") != pricing._get(doc, "warehouse"):
        frappe.throw(
            _("Комірка „{0}“ (рядок {1}) не належить складу документа").format(bin_, no), frappe.ValidationError
        )


def _check_shipment_row(row, base, base_rows):
    shipment_row = pricing._get(row, "shipment_row")
    if not shipment_row:
        return
    if not base or not 0 < int(shipment_row) <= len(base_rows):
        frappe.throw(_("Рядок {0} відсутній у накладній „{1}“").format(shipment_row, base or ""), frappe.ValidationError)


def _check_row_order(doc, row, no):
    order = pricing._get(row, "row_order")
    if not order:
        return
    counterparty, organization = frappe.db.get_value("Customer Order", order, ["counterparty", "organization"])
    if counterparty != pricing._get(doc, "counterparty") or organization != pricing._get(doc, "organization"):
        frappe.throw(
            _("Замовлення „{0}“ (рядок {1}) належить іншому контрагенту або організації").format(order, no),
            frappe.ValidationError,
        )
