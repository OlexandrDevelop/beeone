# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Server-side form handlers for DocType UOM (NOM-004, FND-004).

Source of truth: docs/номенклатура/класифікатор-одиниць.md
"""

import re

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None

from beeone_app.core.forms import on_change, on_copy, on_create


def _get_val(doc, field: str, default=None):
    if isinstance(doc, dict):
        return doc.get(field, default)
    val = getattr(doc, field, None)
    return val if val is not None else default


def _set_val(doc, field: str, value):
    if isinstance(doc, dict):
        doc[field] = value
    elif hasattr(doc, "set") and callable(doc.set):
        doc.set(field, value)
    else:
        setattr(doc, field, value)


def _get_copy_uom_name(source_name: str) -> str:
    """Generate the next unique name for a copied UOM appending lowest free number."""
    source_name = (source_name or "").strip()
    if not source_name:
        return ""

    match = re.match(r"^(.*?)\s+(\d+)$", source_name)
    if match and match.group(1).strip():
        base = match.group(1).strip()
    else:
        base = source_name

    n = 2
    while True:
        candidate = f"{base} {n}"
        if candidate != source_name:
            exists = False
            if frappe and hasattr(frappe, "db") and frappe.db:
                try:
                    exists = bool(frappe.db.exists("UOM", candidate))
                except Exception:
                    exists = False
            if not exists:
                return candidate
        n += 1


@on_create("UOM")
def on_create_uom(doc):
    """Initialize defaults for a new UOM document."""
    _set_val(doc, "code", "")
    _set_val(doc, "uom_name", "")
    _set_val(doc, "symbol", "")
    _set_val(doc, "intl_symbol", "")
    _set_val(doc, "comment", "")
    _set_val(doc, "is_integer", 0)
    _set_val(doc, "disabled", 0)


@on_copy("UOM")
def on_copy_uom(doc, source):
    """Handle copying of an existing UOM document."""
    _set_val(doc, "code", "")
    _set_val(doc, "symbol", "")
    _set_val(doc, "disabled", 0)

    source_name = _get_val(source, "uom_name") or ""
    _set_val(doc, "uom_name", _get_copy_uom_name(source_name))

    _set_val(doc, "intl_symbol", _get_val(source, "intl_symbol") or "")
    _set_val(doc, "is_integer", int(_get_val(source, "is_integer") or 0))
    _set_val(doc, "comment", _get_val(source, "comment") or "")


@on_change("UOM", "uom_name")
def on_change_uom_name(doc, row=None):
    """Propose first 10 characters of uom_name as symbol if symbol is empty."""
    symbol = _get_val(doc, "symbol")
    if not (symbol or "").strip():
        uom_name = _get_val(doc, "uom_name") or ""
        _set_val(doc, "symbol", uom_name[:10])
