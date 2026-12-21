# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Context of the print forms «Видаткова накладна» (`sales_shipment`) and «Рахунок-фактура» (`sales_shipment_invoice`).

Source of truth: docs/продажі/видаткова-накладна.md, "Друковані форми". Always Ukrainian (П14).
"""

import frappe
from frappe.utils import flt, formatdate

from beeone_app.company.responsible import get_responsible

INVOICE_ONLY_FOR_SALE = "Рахунок-фактура друкується лише для виду операції „Продаж“"


def build_context(doc, invoice=False):
    """Everything the templates need: parties, rows, assets, totals and signatures."""
    if invoice and doc.operation_kind != "sale":
        frappe.throw(INVOICE_ONLY_FOR_SALE)

    taxable = doc.vat_taxation != "not_taxable"
    rows = [_row(i, r, taxable) for i, r in enumerate(doc.get("inventory") or [], 1)]
    assets = [_asset(r, taxable) for r in doc.get("assets") or []]
    all_rows = [*rows, *assets]
    total = sum(flt(r["total"]) for r in all_rows)
    vat = sum(flt(r["vat_amount"]) for r in all_rows)

    return {
        "title": f"Видаткова накладна № {doc.get('number') or doc.name} від {_date(doc.posting_date)}",
        "date": _date(doc.posting_date),
        "draft": doc.docstatus == 0,
        "taxable": taxable,
        "organization": _organization(doc),
        "counterparty": _counterparty(doc),
        "contract": _contract(doc),
        "warehouse": frappe.db.get_value("Business Unit", doc.warehouse, "title") if doc.warehouse else None,
        "rows": rows,
        "assets": assets,
        "has_discount": any(flt(r["discount_amount"]) or flt(r["discount_percent"]) for r in rows),
        "base_total": total - vat,
        "vat_total": vat,
        "total": total,
        "mass": sum(r["mass"] for r in rows),
        "has_places": any(r["places_qty"] for r in rows),
        "places_total": sum(r["places_qty"] for r in rows),
        "released_by": _released_by(doc),
        "received_by": _received_by(doc),
    }


def _date(value):
    return formatdate(value, "dd.mm.yyyy") if value else ""


def _organization(doc):
    org = frappe.db.get_value(
        "Organization", doc.organization,
        ["full_name", "title", "edrpou", "rnokpp", "vat_number", "legal_address"], as_dict=True,
    ) or {}
    account = {}
    if doc.bank_account:
        account = frappe.db.get_value("Bank Account", doc.bank_account, ["iban", "bank"], as_dict=True) or {}
    bank = frappe.db.get_value("Bank", account.get("bank"), "title") if account.get("bank") else None
    return {
        "name": org.get("full_name") or org.get("title") or doc.organization,
        "code": org.get("edrpou") or org.get("rnokpp"),
        "vat_number": org.get("vat_number"),
        "address": org.get("legal_address"),
        "iban": account.get("iban"),
        "bank": bank,
    }


def _counterparty(doc):
    cp = frappe.db.get_value(
        "Counterparty", doc.counterparty, ["counterparty_name", "full_name", "edrpou"], as_dict=True
    ) or {}
    return {"name": cp.get("full_name") or cp.get("counterparty_name") or doc.counterparty, "code": cp.get("edrpou")}


def _contract(doc):
    if not doc.contract:
        return None
    values = frappe.db.get_value(
        "Counterparty Contract", doc.contract, ["contract_number", "contract_date"], as_dict=True
    )
    if not values:
        return None
    text = f"Договір № {values.contract_number or ''}"
    if values.contract_date:
        text += f" від {_date(values.contract_date)}"
    return text


def _item_name(r):
    if r.get("content"):
        return r.content
    name = frappe.db.get_value("Item", r.item, "item_name") or r.item
    variant = frappe.db.get_value("Item Variant", r.item_variant, "variant_name") if r.item_variant else None
    return f"{name} ({variant})" if variant else name


def _uom(r):
    if not r.get("uom"):
        return ""
    if r.get("uom_doctype") == "Item UOM":
        return frappe.db.get_value("Item UOM", r.uom, "uom_name") or r.uom
    return frappe.db.get_value("UOM", r.uom, "symbol") or r.uom


def _places_uom(r):
    """Назва одиниці місць рядка (одиниця номенклатури); порожня, якщо кількість місць не заповнена."""
    if not r.get("places_uom") or not flt(r.get("places_qty")):
        return ""
    return frappe.db.get_value("Item UOM", r.places_uom, "uom_name") or r.places_uom


def _vat_name(rate):
    return (frappe.db.get_value("VAT Rate", rate, "vat_name") or "") if rate else ""


def _row(index, r, taxable):
    vat = flt(r.vat_amount) if taxable else 0
    return {
        "no": index,
        "name": _item_name(r),
        "uom": _uom(r),
        "qty": flt(r.qty),
        "places_qty": flt(r.get("places_qty")),
        "places_uom": _places_uom(r),
        "price": flt(r.price),
        "discount_percent": flt(r.discount_percent),
        "discount_amount": flt(r.discount_amount),
        "amount": flt(r.total) - vat,
        "vat_rate": _vat_name(r.vat_rate),
        "vat_amount": vat,
        "total": flt(r.total),
        "mass": _mass_t(r),
    }


def _mass_t(r):
    """Маса рядка брутто в тоннах — як у «ТТН 2026» (вага одиниці номенклатури або картки товару × кількість)."""
    from beeone_app.inventory.storekeeper_prints import _mass_t as mass

    return mass(r)


def _asset(r, taxable):
    vat = flt(r.vat_amount) if taxable else 0
    name = r.get("content") or frappe.db.get_value("Fixed Asset", r.asset, "title") or r.asset
    return {
        "name": name,
        "amount": flt(r.total) - vat,
        "vat_rate": _vat_name(r.vat_rate),
        "vat_amount": vat,
        "total": flt(r.total),
    }


def _person(person):
    if not person:
        return ""
    return " ".join(x for x in (person.get("position_name"), person.get("person_name")) if x)


def _released_by(doc):
    if doc.responsible:
        title = frappe.db.get_value("Employee", doc.responsible, "title")
        if title:
            return title
    return _person(get_responsible(doc.organization, "head", doc.posting_date))


def _received_by(doc):
    person = frappe.db.get_value(
        "Contact Person", {"counterparty": doc.counterparty, "contact_role": "director", "deletion_mark": 0},
        ["contact_name", "position"], as_dict=True, order_by="is_main desc",
    )
    return " ".join(x for x in ((person or {}).get("position"), (person or {}).get("contact_name")) if x)
