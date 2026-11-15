"""Shared company catalog helpers."""

import re

import frappe


def next_code(doctype, digits=8):
    """Return the next numeric code, ignoring nonnumeric imported codes."""
    codes = frappe.get_all(doctype, pluck="code")
    maximum = max((int(code) for code in codes if code and re.fullmatch(r"[0-9]+", code)), default=0)
    return str(maximum + 1).zfill(digits)


def used_in(doctype, name):
    """Return sorted DocTypes with Link references, excluding system history."""
    excluded = {"Version", "Comment", "DocShare", "Deleted Document", "ToDo"}
    result = set()
    for source in frappe.get_all("DocType", filters={"issingle": 0}, pluck="name"):
        if source in excluded:
            continue
        for field in frappe.get_meta(source).fields:
            if field.fieldtype != "Link" or field.options != doctype:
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
