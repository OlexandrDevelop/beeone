# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BUH-134: behaviour of the «Account» parameter of the report «Ledger Account Card» (docs/бухоблік/звіт-картка-рахунку.md)."""

import json

import frappe

from beeone_app.core.choice import choice

REPORT = "Ledger Account Card"


def _get(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) or hasattr(obj, "get") else getattr(obj, key, default)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _filter_rows(filters):
    rows = _get(filters, "subconto_filters") or []
    if isinstance(rows, str):
        rows = json.loads(rows) if rows.strip() else []
    return list(rows)


def on_account_change(filters, account):
    """Adjust the subconto filters, quantity and currency to the newly chosen account; the correspondent account stays."""
    values = (
        frappe.db.get_value("Ledger Account", account, ["quantity_accounting", "currency_accounting"], as_dict=True)
        if account
        else None
    )
    kinds = (
        {row.subconto_kind for row in frappe.get_all("Ledger Account Subconto", filters={"parent": account, "parenttype": "Ledger Account"}, fields=["subconto_kind"])}
        if account
        else set()
    )
    _set(filters, "subconto_filters", [row for row in _filter_rows(filters) if _get(row, "kind") in kinds])
    _set(filters, "with_quantity", 1 if values and int(values.quantity_accounting or 0) else 0)
    if not (values and int(values.currency_accounting or 0)):
        _set(filters, "currency", None)
    if not (_get(filters, "with_quantity") or _get(filters, "currency")):
        _set(filters, "with_amount", 1)  # the amount is the only indicator the account has
    return filters


@frappe.whitelist()
def account_changed(filters, account=None):
    """Server side of the client's «Account» change: returns the adjusted filter values."""
    filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})
    filters = frappe._dict(filters)
    on_account_change(filters, account)
    return {key: filters.get(key) for key in ("subconto_filters", "with_quantity", "currency", "with_amount")}


def _value_doctypes(kind):
    data = frappe.db.get_value("Subconto Kind", kind, ["reference_doctype", "is_dynamic", "allowed_doctypes"], as_dict=True)
    if not data:
        return []
    if int(data.is_dynamic or 0):
        raw = data.allowed_doctypes or ""
        return [name.strip() for name in raw.replace(",", "\n").splitlines() if name.strip()]
    return [data.reference_doctype] if data.reference_doctype else []


def subconto_value_choices(kind, txt=""):
    """Values offered for a subconto filter: records of the kind's type that are not marked for deletion."""
    result = []
    for doctype in _value_doctypes(kind):
        meta = frappe.get_meta(doctype)
        filters = {"deletion_mark": 0} if meta.has_field("deletion_mark") else {}
        result += [
            {"value": name, "description": doctype}
            for name in frappe.get_all(doctype, filters=filters, pluck="name", limit_page_length=50, or_filters=[["name", "like", f"%{txt}%"]] if txt else None)
        ]
    return result


@frappe.whitelist()
def get_subconto_value_choices(kind, txt=""):
    return subconto_value_choices(kind, txt)


@choice(REPORT, "subconto_filters.value", message="Значення «{значення}» не підходить для відбору")
def subconto_filter_value_choice(doc, row=None):
    """Condition for the value of a subconto filter row: by the type of its kind, without records marked for deletion."""
    kind = _get(row, "kind") if row else None
    doctypes = _value_doctypes(kind) if kind else []
    if not doctypes:
        return {"name": ["in", []]}
    result = {"doctype": doctypes[0] if len(doctypes) == 1 else doctypes}
    if frappe.get_meta(doctypes[0]).has_field("deletion_mark"):
        result["deletion_mark"] = 0
    return result
