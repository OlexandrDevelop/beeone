# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Writes of the form handlers that work on a Frappe document and on the plain document the form sends (a dict)."""


def set_value(target, key, value):
    """`target.set(key, value)` for a Document or a row of it, `target[key] = value` for a dict."""
    if isinstance(target, dict):
        target[key] = value
    else:
        target.set(key, value)


def append_row(doc, table, values):
    """`doc.append(table, values)` for a Document; a dict gets the row as a dict with its `idx`."""
    if not isinstance(doc, dict):
        return doc.append(table, values)
    from beeone_app.core.api import _attr_form

    rows = doc.setdefault(table, [])
    row = _attr_form(dict(values))
    row["idx"] = len(rows) + 1
    row.setdefault("doctype", None)
    rows.append(row)
    return row
