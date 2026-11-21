# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

from typing import Any

import frappe
from frappe import _

# docs/адміністрування/завантаження-з-файлу.md — «Параметри» / «Перерахування»
TARGETS: dict[str, dict[str, Any]] = {
    "item": {
        "doctype": "Item",
        "label": "Номенклатура",
        "match_by": ["code", "article", "barcode", "name"],
        "default_match_by": "article",
        "group_doctype": "Item Category",
    },
    "counterparty": {
        "doctype": "Counterparty",
        "label": "Контрагенти",
        "match_by": ["tax_id", "code", "name"],
        "default_match_by": "tax_id",
        "group_doctype": None,
    },
    "item_price": {
        "doctype": "Price Setting",
        "label": "Ціни номенклатури",
        "match_by": ["code", "article", "barcode"],
        "default_match_by": "article",
        "group_doctype": None,
    },
}

IMPORT_MODES = ("insert", "update", "upsert")
ERROR_POLICIES = ("skip", "abort")
ENCODINGS = ("UTF-8", "UTF-8-BOM", "Windows-1251")
DELIMITERS = (",", ";", "\t")
FILE_EXTENSIONS = (".xlsx", ".csv")
DEFAULT_MAX_FILE_MB = 10
MAX_ROWS = 20000
PREVIEW_ROWS = 50


def _target(target: str) -> dict[str, Any]:
    cfg = TARGETS.get(target)
    if not cfg:
        frappe.throw(_("Невідомий об'єкт завантаження „{0}“").format(target))
    return cfg


def _check_target_permission(target: str, import_mode: str = "upsert") -> None:
    """The user must be allowed to create and/or write the selected object."""
    cfg = _target(target)
    if frappe.session.user == "Administrator":
        return
    ptypes = []
    if import_mode in ("insert", "upsert"):
        ptypes.append("create")
    if import_mode in ("update", "upsert"):
        ptypes.append("write")
    for ptype in ptypes:
        if not frappe.has_permission(cfg["doctype"], ptype):
            frappe.throw(
                _("Немає права завантажувати об'єкт „{0}“").format(_(cfg["label"])),
                exc=frappe.PermissionError,
            )


@frappe.whitelist()
def get_targets() -> list[dict[str, Any]]:
    """Objects the current user may import: only those with create or write rights."""
    out: list[dict[str, Any]] = []
    for key, cfg in TARGETS.items():
        try:
            allowed = frappe.session.user == "Administrator" or (
                frappe.db.exists("DocType", cfg["doctype"])
                and (
                    frappe.has_permission(cfg["doctype"], "create")
                    or frappe.has_permission(cfg["doctype"], "write")
                )
            )
        except Exception:
            allowed = False
        if allowed:
            out.append(
                {
                    "target": key,
                    "doctype": cfg["doctype"],
                    "label": _(cfg["label"]),
                    "match_by": cfg["match_by"],
                    "default_match_by": cfg["default_match_by"],
                }
            )
    return out


@frappe.whitelist()
def get_defaults(target: str = "item") -> dict[str, Any]:
    """Initial parameter values of the page (docs: «Заповнення при відкритті»)."""
    cfg = _target(target)
    is_price = target == "item_price"
    return {
        "target": target,
        "doctype": cfg["doctype"],
        "import_mode": "upsert",
        "match_by": cfg["default_match_by"],
        "match_by_options": cfg["match_by"],
        "encoding": "auto",
        "delimiter": "auto",
        "header_row": 1,
        "first_data_row": 2,
        "error_policy": "abort" if is_price else "skip",
        "check_only": 1,
        "post_after_import": 0,
        "price_date": frappe.utils.nowdate() if is_price else None,
        "parent_group": None,
        "max_file_size_mb": _max_file_size_mb(),
        "max_rows": MAX_ROWS,
        "preview_rows": PREVIEW_ROWS,
        "extensions": list(FILE_EXTENSIONS),
    }


def _max_file_size_mb() -> int:
    try:
        value = frappe.db.get_single_value("System Settings", "max_file_size_mb")
    except Exception:
        value = None
    return int(value) if value else DEFAULT_MAX_FILE_MB


@frappe.whitelist()
def get_importable_fields(target: str = "item") -> list[dict[str, Any]]:
    """Fields allowed for import: flagged in metadata, not read-only or calculated."""
    cfg = _target(target)
    _check_target_permission(target)
    if not frappe.db.exists("DocType", cfg["doctype"]):
        return []
    meta = frappe.get_meta(cfg["doctype"])
    skip_types = {
        "Section Break", "Column Break", "Tab Break", "HTML", "Button", "Table",
        "Table MultiSelect", "Image", "Attach", "Attach Image", "Heading",
    }
    fields = []
    for df in meta.fields:
        if df.fieldtype in skip_types or df.read_only or df.hidden or df.get("is_virtual"):
            continue
        if df.get("allow_import") is not None and not df.get("allow_import"):
            continue
        fields.append(
            {
                "fieldname": df.fieldname,
                "label": _(df.label or df.fieldname),
                "fieldtype": df.fieldtype,
                "reqd": int(bool(df.reqd)),
            }
        )
    return fields


def _import_doc(target: str, data_import: str):
    """The platform «Data Import» document of the page run, checked against the chosen object and the user rights."""
    cfg = _target(target)
    di = frappe.get_doc("Data Import", data_import)
    if di.reference_doctype != cfg["doctype"]:
        frappe.throw(_("Файл завантаження не належить об'єкту „{0}“").format(_(cfg["label"])))
    di.check_permission("write")
    return di


@frappe.whitelist()
def check_import(target: str, data_import: str) -> dict[str, Any]:
    """Preview and checks of the file (nothing is written): the first rows, the columns and the warnings."""
    _check_target_permission(target)
    di = _import_doc(target, data_import)
    preview = di.get_preview_from_template(di.import_file, di.google_sheets_url)
    data = preview.get("data") or []
    return {
        "columns": [c.get("header_title") or c.get("label") for c in (preview.get("columns") or [])],
        "rows": data[:PREVIEW_ROWS],
        "row_count": len(data),
        "warnings": preview.get("warnings") or [],
        "too_many_rows": len(data) > MAX_ROWS,
    }


@frappe.whitelist()
def run_import(target: str, data_import: str) -> dict[str, Any]:
    """Writes the file rows (the platform importer, in this request): created/updated rows and the rows with errors."""
    from frappe.core.doctype.data_import.data_import import start_import

    _check_target_permission(target)
    di = _import_doc(target, data_import)
    checked = check_import(target, data_import)
    if checked["too_many_rows"]:
        frappe.throw(_("У файлі понад {0} рядків: використовуйте масове завантаження").format(MAX_ROWS))
    start_import(di.name)
    di.reload()
    logs = frappe.get_all(
        "Data Import Log",
        filters={"data_import": di.name},
        fields=["success", "docname", "messages", "log_index"],
        order_by="log_index asc",
        limit_page_length=MAX_ROWS,
    )
    return {
        "status": di.status,
        "imported": sum(1 for log in logs if log.success),
        "errors": [
            {"row": log.log_index, "messages": log.messages} for log in logs if not log.success
        ],
    }
