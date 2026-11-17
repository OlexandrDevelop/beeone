# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: «При зміні» and choices of the «Майно» table — sale of fixed assets (PRD-064).

Source of truth: docs/продажі/видаткова-накладна.md (sections «Табличні частини › Майно», «Поведінка полів › ТЧ «Майно»»).
The quantity of an asset row is always 1: `amount` is entered, `vat_amount` and `total` follow the rate and
`amount_includes_vat` (A2 step 4 of `customer_order/pricing.py`). The save checks are in `sales_shipment_assets_checks.py`.
"""

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import on_change
from hivefirm.sales.doctype.customer_order import pricing
from hivefirm.sales.doctype.sales_shipment.sales_shipment_header2_form import (
    ASSETS,
    _document_date,
    _exempt_vat_rate,
    _setting,
)

DOCTYPE = "Sales Shipment"
IN_USE = "in_use"


def _asset_rows(doc):
    return list(pricing._get(doc, ASSETS, []))


def residual_value(organization, asset, date):
    """Residual value of an asset on a date: cost minus depreciation by the register «Майно» (receipts minus expenses)."""
    values = {"organization": organization, "asset": asset, "date": date}
    result = frappe.db.sql(
        "select coalesce(sum(case when direction = 'receipt' then cost - depreciation "
        "else -(cost - depreciation) end), 0) from `tabAsset Balance` "
        "where organization = %(organization)s and asset = %(asset)s and posting_date <= %(date)s",
        values,
    )
    return float(result[0][0]) if result else 0.0


def organization_assets(organization):
    """Assets that are on the books of the organization (positive balance of the register «Майно»)."""
    return frappe.db.sql_list(
        "select asset from `tabAsset Balance` where organization = %s "
        "group by asset having sum(case when direction = 'receipt' then qty else -qty end) > 0",
        (organization,),
    )


def assets_in_other_documents(doc):
    """Assets already used by another shipment (not cancelled) or by a posted «Списання майна»."""
    used = set(
        frappe.db.sql_list(
            "select a.asset from `tabSales Shipment Asset` a join `tabSales Shipment` s on s.name = a.parent "
            "where s.docstatus < 2 and s.name != %s",
            (pricing._get(doc, "name") or "",),
        )
    )
    if frappe.db.exists("DocType", "Asset Write Off Item"):
        used |= set(
            frappe.db.sql_list(
                "select i.asset from `tabAsset Write Off Item` i join `tabAsset Write Off` w on w.name = i.parent "
                "where w.docstatus = 1"
            )
        )
    return used


def _vat_rate_for_row(doc):
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        return _exempt_vat_rate()
    return _setting("default_vat_rate")


@on_change(DOCTYPE, "assets.asset")
def on_change_asset(doc, row=None):
    if row is None or not pricing._get(row, "asset"):
        return
    pricing._set(row, "vat_rate", _vat_rate_for_row(doc))
    pricing._set(
        row,
        "amount",
        residual_value(pricing._get(doc, "organization"), pricing._get(row, "asset"), _document_date(doc)),
    )
    pricing._set(row, "content", None)
    pricing._count_vat(doc, row)
    pricing.recalc_totals(doc, (pricing.TABLE, ASSETS))


@on_change(DOCTYPE, "assets.amount")
@on_change(DOCTYPE, "assets.vat_rate")
def on_change_asset_amount(doc, row=None):
    if row is None:
        return
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        pricing._set(row, "vat_rate", _exempt_vat_rate())
    pricing._count_vat(doc, row)
    pricing.recalc_totals(doc, (pricing.TABLE, ASSETS))


@on_change(DOCTYPE, "assets.vat_amount")
def on_change_asset_vat_amount(doc, row=None):
    if row is None:
        return
    pricing.recalc_from_vat_amount(row, doc)
    pricing.recalc_totals(doc, (pricing.TABLE, ASSETS))


@choice(DOCTYPE, "assets.asset")
def asset_choice(doc, row=None):
    used = assets_in_other_documents(doc)
    own = {pricing._get(r, "asset") for r in _asset_rows(doc) if r is not row}
    filters = {"asset_state": IN_USE, "deletion_mark": 0, "is_group": 0}
    organization = pricing._get(doc, "organization")
    names = organization_assets(organization) if organization else []
    names = [n for n in names if n not in used and n not in own]
    filters["name"] = ["in", names or [""]]
    return filters
