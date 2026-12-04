"""Read model shared by the asset statement and OZ-6 card.

Contracts: docs/майно/звіт-відомість-майна.md and звіт-інвентарна-картка.md.
Register resources already carry their sign; direction must not invert them again.
"""

from collections import defaultdict

import frappe
from frappe.utils import flt, getdate


def selection(filters, on):
    requested = filters.get("organization")
    requested = [requested] if isinstance(requested, str) else requested
    allowed = frappe.get_list("Organization", pluck="name", limit_page_length=0)
    if requested and set(requested) - set(allowed):
        frappe.throw(frappe._("Not permitted"), frappe.PermissionError)
    organizations = requested or allowed
    if not organizations:
        return {}, []
    assets = frappe.get_list("Fixed Asset", filters={"is_group": 0}, fields=[
        "name", "asset_group", "inventory_number", "serial_number", "manufacture_year",
        "manufacturer", "depreciation_method", "useful_life_months", "parent_asset",
    ], limit_page_length=0)
    wanted = filters.get("asset")
    wanted = [wanted] if isinstance(wanted, str) else wanted
    if wanted:
        # The catalog is a parent-link tree rather than a nested set.
        descendants = set(wanted)
        catalog = frappe.get_list("Fixed Asset", fields=["name", "parent_asset"], limit_page_length=0)
        while True:
            expanded = descendants | {a.name for a in catalog if a.parent_asset in descendants}
            if expanded == descendants:
                break
            descendants = expanded
        assets = [a for a in assets if a.name in descendants]
    if filters.get("asset_group"):
        assets = [a for a in assets if a.asset_group == filters.asset_group]
    by_name = {a.name: a for a in assets}
    if not by_name:
        return {}, []
    rows = frappe.get_list("Asset Balance", filters={
        "organization": ["in", organizations], "asset": ["in", list(by_name)],
        "posting_date": ["<=", on],
    }, fields=["organization", "asset", "department", "responsible", "cost", "depreciation", "qty",
               "posting_date", "posting_time", "registrar_type", "registrar", "line_no", "direction"],
        order_by="posting_date, posting_time, registrar, line_no", limit_page_length=0)
    return by_name, rows


def parameters(organization, asset, on):
    rows = frappe.get_list("Asset Depreciation Params", filters={
        "organization": organization, "asset": asset, "valid_from": ["<=", on],
    }, fields=["depreciation_method", "useful_life_months"],
        order_by="valid_from desc, creation desc", limit_page_length=1)
    return rows[0] if rows else {}


def by_asset(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[(row.organization, row.asset)].append(row)
    return grouped


def dimensions(rows):
    balances = defaultdict(float)
    for row in rows:
        balances[(row.department, row.responsible)] += flt(row.qty)
    return next((key for key, qty in balances.items() if qty > 0),
                (rows[-1].department, rows[-1].responsible))


def matches(filters, department, responsible):
    return (not filters.get("department") or filters.department == department) and (
        not filters.get("responsible") or filters.responsible == responsible)


def amounts(rows):
    return {key: flt(sum(flt(r.get(key)) for r in rows), 2) for key in ("cost", "depreciation")}


def statement(filters):
    end = getdate(filters.get("period_to"))
    start = getdate(filters.get("period_from") or end.replace(month=1, day=1))
    if start > end:
        frappe.throw(frappe._("Period From must not be after Period To"))
    assets, movements = selection(filters, end)
    result = []
    for (organization, asset), rows in by_asset(movements).items():
        department, responsible = dimensions(rows)
        if not matches(filters, department, responsible):
            continue
        state = "in_use" if sum(flt(r.qty) for r in rows) > 0 else "disposed"
        if filters.get("asset_state") and filters.asset_state != state:
            continue
        opening = amounts([r for r in rows if getdate(r.posting_date) < start])
        closing = amounts(rows)
        # Transfers relocate an existing asset; they are not additions/disposals.
        period = [r for r in rows if start <= getdate(r.posting_date) <= end and r.registrar_type != "Asset Transfer"]
        params = parameters(organization, asset, end)
        item = assets[asset]
        row = dict(organization=organization, asset=asset, asset_group=item.asset_group,
                   department=department, responsible=responsible, inventory_number=item.inventory_number,
                   cost_opening=opening["cost"], dep_opening=opening["depreciation"],
                   cost_closing=closing["cost"], dep_closing=closing["depreciation"],
                   residual_opening=flt(opening["cost"] - opening["depreciation"], 2),
                   residual_closing=flt(closing["cost"] - closing["depreciation"], 2))
        for resource, receipt, expense in (("cost", "cost_in", "cost_out"), ("depreciation", "dep_accrued", "dep_out")):
            row[receipt] = flt(sum(flt(r.get(resource)) for r in period if r.direction == "receipt"), 2)
            row[expense] = flt(-sum(flt(r.get(resource)) for r in period if r.direction == "expense"), 2)
        if filters.get("asset_state") == "disposed" and not row["cost_out"]:
            continue
        term = params.get("useful_life_months", item.useful_life_months)
        row["method_term"] = ", ".join(str(v) for v in (
            frappe._(params.get("depreciation_method") or item.depreciation_method or ""),
            f"{term} {frappe._('months')}" if term else "") if v)
        result.append(row)
    return sorted(result, key=lambda r: (r["asset_group"] or "", r["department"] or "", r["inventory_number"] or "", r["asset"]))
