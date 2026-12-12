# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Table «Операції» (`operations`) of Bill of Materials, Production Order and Production (T-2844).

docs/виробництво/специфікації.md, замовлення-на-виробництво.md (А1, «Підсумки документа»), виробництво.md (А6):
`amount = qty × norm_hours × rate` rounded to 0.01; `norm_hours`, `rate` default to the operation catalog; the rows of
a product row are filled from the bill of materials scaled by the quantity; `product_row` follows the product rows.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _

CENT = Decimal("0.01")


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def amount_of(row) -> Decimal:
    return (_dec(row.get("qty")) * _dec(row.get("norm_hours")) * _dec(row.get("rate"))).quantize(CENT, ROUND_HALF_UP)


def _operation(name):
    return frappe.db.get_value(
        "Operation", name, ["norm_hours", "rate", "resource_kind", "deletion_mark"], as_dict=True
    )


def process(doc, with_rows=True) -> None:
    """Defaults from the catalog, checks and `amount` of every row of `doc.operations`."""
    rows = doc.get("operations") or []
    rows_count = len(doc.get("products") or [])
    for row in rows:
        if not row.get("operation"):
            frappe.throw(_("Не заповнено поле „Операція“ (рядок {0})").format(row.idx), frappe.MandatoryError)
        info = _operation(row.operation)
        if not info:
            frappe.throw(_("Операція „{0}“ (рядок {1}) не існує").format(row.operation, row.idx))
        if info.deletion_mark and doc.is_new():
            frappe.throw(_("Операція „{0}“ (рядок {1}) позначена на видалення").format(row.operation, row.idx))
        if not row.get("norm_hours"):
            row.norm_hours = info.norm_hours
        if not row.get("rate"):
            row.rate = info.rate
        if row.meta.has_field("resource_kind") and not row.get("resource_kind"):
            row.resource_kind = info.resource_kind
        if row.meta.has_field("employee") and not row.get("employee") and doc.get("responsible"):
            row.employee = doc.responsible
        if row.get("qty") is None:
            row.qty = 1
        if _dec(row.qty) < 0 or _dec(row.norm_hours) < 0 or _dec(row.rate) < 0:
            frappe.throw(_("Від'ємне значення в рядку {0}").format(row.idx))
        if _dec(row.qty) == 0:
            frappe.throw(_("Кількість операції в рядку {0} має бути більшою за нуль").format(row.idx))
        if row.meta.has_field("amount"):
            row.amount = float(amount_of(row))
        if with_rows and row.meta.has_field("product_row"):
            if not 1 <= int(row.product_row or 0) <= rows_count:
                frappe.throw(
                    _("Рядок продукції {0} (операції, рядок {1}) не існує").format(row.product_row, row.idx)
                )


def total(doc) -> Decimal:
    return sum((_dec(row.get("amount")) for row in doc.get("operations") or []), Decimal(0))


def _factor(product, bom) -> Decimal:
    """Quantity of the product row in the units of the bill of materials."""
    wanted = _dec(product.get("qty")) * (_dec(product.get("conversion_factor")) or Decimal(1))
    given = _dec(bom.qty) * (_dec(bom.conversion_factor) or Decimal(1))
    return wanted / given if given else Decimal(0)


def rows_from_bom(product, product_row) -> list[dict]:
    """Operation rows (А1 / А6) of the bill of materials of `product`, the quantity scaled to the product row."""
    if not product.get("bom"):
        return []
    bom = frappe.get_cached_doc("Bill of Materials", product.bom)
    factor = _factor(product, bom)
    rows = []
    for source in bom.get("operations") or []:
        rows.append(
            {
                "product_row": product_row,
                "operation": source.operation,
                "qty": float((_dec(source.qty) * factor).quantize(Decimal("0.001"), ROUND_HALF_UP)),
                "norm_hours": source.norm_hours,
                "rate": source.rate,
                "resource_kind": source.get("resource_kind"),
                "auto_filled": 1,
            }
        )
    return rows


def renumber_product_rows(doc) -> None:
    """Deleting a product row moves `product_row` of «Матеріали» and «Операції»; the rows of a deleted product go."""
    before = doc.get_doc_before_save() if not doc.is_new() else None
    if not before:
        return
    old = {row.name: row.idx for row in before.get("products") or []}
    new = {row.name: row.idx for row in doc.get("products") or [] if row.name in old}
    if len(new) == len(old) and all(new[name] == old[name] for name in old):
        return
    mapping = {old[name]: new[name] for name in new}
    for table in ("materials", "operations"):
        if not doc.meta.has_field(table):
            continue
        kept = [row for row in doc.get(table) or [] if int(row.get("product_row") or 0) in mapping]
        for row in kept:
            row.product_row = mapping[int(row.product_row)]
        if len(kept) != len(doc.get(table) or []):
            doc.set(table, kept)


def autofill(doc) -> None:
    """Operations of the bill of materials for the product rows that are new or whose product, bill or quantity changed.

    The auto-filled rows of a changed product row are replaced; the rows added by hand stay.
    """
    before = doc.get_doc_before_save() if not doc.is_new() else None
    old = {row.name: row for row in before.get("products") or []} if before else {}
    for number, product in enumerate(doc.get("products") or [], start=1):
        if not product.get("bom"):
            continue
        previous = old.get(product.name)
        current = [row for row in doc.get("operations") or [] if int(row.get("product_row") or 0) == number]
        if previous is None and current:
            continue
        if previous is not None:
            same = (
                previous.get("bom") == product.get("bom")
                and previous.get("item") == product.get("item")
                and _dec(previous.get("qty")) == _dec(product.get("qty"))
                and _dec(previous.get("conversion_factor")) == _dec(product.get("conversion_factor"))
            )
            if same:
                continue
        keep = [row for row in doc.get("operations") or [] if not (row.get("auto_filled") and int(row.get("product_row") or 0) == number)]
        doc.set("operations", keep)
        for values in rows_from_bom(product, number):
            doc.append("operations", values)


def planned_materials_cost(doc) -> Decimal:
    """Σ materials.qty × the purchase price of the item (А3 of docs/виробництво/специфікації.md)."""
    price_type = frappe.db.get_single_value("BeeOne Settings", "default_purchase_price_type")
    if not price_type:
        return Decimal(0)
    cost = Decimal(0)
    for row in doc.get("materials") or []:
        filters = {"price_type": price_type, "item": row.item}
        if row.get("item_variant"):
            filters["item_variant"] = row.item_variant
        price = frappe.db.get_value(
            "Item Price",
            filters,
            ["price", "conversion_factor"],
            order_by="period desc",
            as_dict=True,
        )
        if price and _dec(price.price):
            unit = _dec(price.price) / (_dec(price.conversion_factor) or Decimal(1))
            cost += _dec(row.qty) * (_dec(row.get("conversion_factor")) or Decimal(1)) * unit
    return cost


def check_operation_unused(operation: str) -> None:
    """«Операція використовується в документах»: an operation of a bill of materials or a document cannot be deleted."""
    for table in ("Bill of Materials Operation", "Production Order Operation", "Production Operation"):
        if frappe.db.exists(table, {"operation": operation}):
            frappe.throw(_("Операція використовується в документах"))
