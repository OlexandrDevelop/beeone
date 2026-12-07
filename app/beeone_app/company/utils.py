"""Shared company catalog helpers."""

import re

import frappe
from frappe.utils import getdate


def next_code(doctype, digits=8):
    """Return the next numeric code, ignoring nonnumeric imported codes."""
    codes = frappe.get_all(doctype, pluck="code")
    maximum = max((int(code) for code in codes if code and re.fullmatch(r"[0-9]+", code)), default=0)
    return str(maximum + 1).zfill(digits)


def used_in(doctype, name):
    """Return sorted DocTypes with Link references, excluding system history."""
    excluded = {"Version", "Comment", "DocShare", "Deleted Document", "ToDo"}
    result = set()
    for source in frappe.get_all("DocType", filters={"issingle": 0, "is_virtual": 0}, pluck="name"):
        if source in excluded:
            continue
        for field in frappe.get_meta(source).fields:
            # a virtual field has no column (e.g. Counterparty.own_organization is computed)
            if field.fieldtype != "Link" or field.options != doctype or field.get("is_virtual"):
                continue
            filters = {field.fieldname: name}
            if source == doctype:
                filters["name"] = ["!=", name]
            if frappe.db.exists(source, filters):
                result.add(source)
                break
    return sorted(result)


def is_used(doctype, name, ignore=()):
    """Whether another record refers to this catalog entry."""
    return bool(set(used_in(doctype, name)) - set(ignore))


def first_document_date(organization):
    """Earliest posting_date among documents of the organization, or None."""
    dates = []
    for source in frappe.get_all("DocType", filters={"issingle": 0, "istable": 0, "is_virtual": 0}, pluck="name"):
        meta = frappe.get_meta(source)
        if not (meta.has_field("organization") and meta.has_field("posting_date")):
            continue
        if not frappe.db.table_exists(source):
            continue
        value = frappe.db.sql(
            f"select min(posting_date) from `tab{source}` where organization = %s", organization
        )[0][0]
        if value:
            dates.append(getdate(value))
    return min(dates) if dates else None


def get_predefined(predefined: str) -> str | None:
    """Name of the predefined Business Unit with the given identifier, or None."""
    return frappe.db.get_value("Business Unit", {"predefined": predefined}, "name")


def organization_prefix(organization) -> str:
    """Document number prefix of the organization, or an empty string."""
    if not organization:
        return ""
    return frappe.db.get_value("Organization", organization, "document_prefix") or ""


def has_cash_movements(cash_kind, account) -> bool:
    """Whether the register Cash Balance has a record of the cash account (cash_kind: cash or bank)."""
    if not account:
        return False
    return bool(frappe.db.exists("Cash Balance", {"cash_kind": cash_kind, "cash_account": account}))


def cash_balance(cash_kind, account) -> dict:
    """Current balance of the cash account in the register Cash Balance."""
    row = frappe.db.sql(
        """select coalesce(sum(amount_currency), 0), coalesce(sum(amount), 0) from `tabCash Balance`
        where cash_kind = %s and cash_account = %s""",
        (cash_kind, account),
    )[0]
    return {"amount_currency": row[0], "amount": row[1]}


def last_cash_movement_date(cash_kind, account):
    """Date of the last record of the cash account in the register Cash Balance, or None."""
    if not account:
        return None
    return frappe.db.sql(
        "select max(posting_date) from `tabCash Balance` where cash_kind = %s and cash_account = %s",
        (cash_kind, account),
    )[0][0]
