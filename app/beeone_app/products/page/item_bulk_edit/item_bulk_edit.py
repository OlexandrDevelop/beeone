# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Item Bulk Edit page according to docs/номенклатура/групова-обробка.md (NOM-021)."""

from __future__ import annotations

import json
from typing import Any

import frappe
from frappe import _

ALLOWED_ROLES = {"Administrator", "System Manager", "Адміністратор", "Керівник", "Закупівельник"}
BACKGROUND_THRESHOLD = 500
EMPTY_ATTRIBUTES = ("category", "vat_rate", "customs_code", "default_supplier", "default_bom")
SEARCH_MAX_LENGTH = 100

# field -> item types the field is available for (None: any element)
CHANGEABLE_FIELDS: dict[str, tuple[str, ...] | None] = {
    "category": None,
    "parent_item": None,
    "vat_rate": None,
    "customs_code": ("stock", "bundle"),
    "replenishment_method": ("stock",),
    "write_off_method": ("stock",),
    "default_supplier": ("stock", "service"),
    "use_variants": ("stock", "service"),
    "use_batches": ("stock",),
    "use_serial_numbers": ("stock",),
    "description": None,
    "comment": None,
    "disabled": None,
}
GROUP_FIELDS = {"parent_item", "disabled"}
CLEARABLE = {
    "category",
    "parent_item",
    "vat_rate",
    "customs_code",
    "default_supplier",
    "replenishment_method",
    "write_off_method",
    "description",
    "comment",
}
SUPPLIER_FIELDS = {"default_supplier", "vat_rate", "customs_code"}
FOUND_FIELDS = ["name", "item_code", "item_name", "item_type", "category", "vat_rate", "customs_code", "parent_item", "is_group", "disabled"]


def _check_permission() -> None:
    user = frappe.session.user
    if user == "Administrator":
        return
    if not set(frappe.get_roles(user)).intersection(ALLOWED_ROLES):
        frappe.throw(_("Немає прав на групову зміну номенклатури"), exc=frappe.PermissionError)


def _parse(value: Any, default: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:
            return default
    return default if value is None else value


def _descendant_groups(group: str) -> list[str]:
    result, queue = [group], [group]
    while queue:
        children = frappe.get_all("Item", filters={"parent_item": ["in", queue], "is_group": 1}, pluck="name")
        queue = [c for c in children if c not in result]
        result.extend(queue)
    return result


def _fields_present() -> list[str]:
    meta = frappe.get_meta("Item")
    return [f for f in FOUND_FIELDS if meta.has_field(f) or f in ("name", "disabled")]


@frappe.whitelist()
def find_items(
    item_group=None,
    category=None,
    item_type=None,
    supplier=None,
    empty_attribute=None,
    search=None,
    include_disabled=0,
    selected_items=None,
) -> list[dict[str, Any]]:
    """Build the «Знайдено» table; non-empty selected_items replaces the conditions."""
    _check_permission()
    meta = frappe.get_meta("Item")
    fields = _fields_present()
    selected = [r.get("item") if isinstance(r, dict) else r for r in _parse(selected_items, [])]
    selected = [s for s in selected if s]
    if len(set(selected)) != len(selected):
        frappe.throw(_("Номенклатура в списку вибраних елементів не повинна повторюватися"))

    filters: dict[str, Any] = {}
    or_filters = None
    if not int(include_disabled or 0):
        filters["disabled"] = 0
    if selected:
        filters["name"] = ["in", selected]
    else:
        if item_group:
            if not frappe.db.exists("Item", {"name": item_group, "is_group": 1}):
                frappe.throw(_("Група «{0}» не існує").format(item_group))
            filters["parent_item"] = ["in", _descendant_groups(item_group)]
        if category:
            filters["category"] = category
        if item_type:
            filters["item_type"] = item_type
        if supplier and meta.has_field("default_supplier"):
            filters["default_supplier"] = supplier
        if empty_attribute:
            if empty_attribute not in EMPTY_ATTRIBUTES:
                frappe.throw(_("Недопустиме значення параметра «Лише з порожнім реквізитом»"))
            if meta.has_field(empty_attribute):
                filters[empty_attribute] = ["in", ["", None]]
        if search:
            search = str(search).strip()[:SEARCH_MAX_LENGTH]
            like = f"%{search}%"
            or_filters = {"item_code": ["like", like], "item_name": ["like", like], "full_name": ["like", like]}
    return frappe.get_list("Item", filters=filters, or_filters=or_filters, fields=fields, order_by="item_name asc", limit_page_length=0)


def _normalize_changes(changes: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """changes: {field: {"change": 1, "value": ..., "clear": 0}} -> only enabled ones."""
    enabled = {}
    for field, spec in (changes or {}).items():
        if isinstance(spec, dict):
            if not int(spec.get("change") or 0):
                continue
            enabled[field] = {"value": spec.get("value"), "clear": int(spec.get("clear") or 0)}
        else:
            enabled[field] = {"value": spec, "clear": 0}
    if not enabled:
        frappe.throw(_("Виберіть реквізити для зміни"))
    for field in enabled:
        if field not in CHANGEABLE_FIELDS:
            frappe.throw(_("Реквізит «{0}» не входить до групової зміни").format(field))
    return enabled


def _unavailable(field: str, item) -> str | None:
    if item.is_group:
        if field not in GROUP_FIELDS:
            return _("Для групи реквізит «{0}» недоступний").format(field)
        return None
    types = CHANGEABLE_FIELDS[field]
    if types is not None and item.item_type not in types:
        return _("Для типу «{0}» реквізит «{1}» недоступний").format(item.item_type, field)
    return None


def _validate_values(enabled: dict[str, dict[str, Any]]) -> None:
    for field, spec in enabled.items():
        if spec["clear"]:
            if field not in CLEARABLE:
                frappe.throw(_("Реквізит «{0}» не можна очистити").format(field))
            spec["value"] = None
        elif spec["value"] in (None, "") and field in ("use_variants", "use_batches", "use_serial_numbers", "disabled"):
            spec["value"] = 0
        elif spec["value"] in (None, "") and field not in CLEARABLE:
            frappe.throw(_("Не заповнено нове значення реквізиту «{0}»").format(field))
    if "parent_item" in enabled and enabled["parent_item"]["value"]:
        parent = enabled["parent_item"]["value"]
        row = frappe.db.get_value("Item", parent, ["is_group", "disabled"], as_dict=True)
        if not row or not row.is_group or row.disabled:
            frappe.throw(_("Батьківська група «{0}» недоступна").format(parent))
    if "vat_rate" in enabled and enabled["vat_rate"]["value"]:
        if frappe.db.get_value("VAT Rate", enabled["vat_rate"]["value"], "disabled"):
            frappe.throw(_("Ставка ПДВ позначена на видалення"))
    if "category" in enabled and enabled["category"]["value"]:
        if frappe.db.get_value("Item Category", enabled["category"]["value"], "disabled"):
            frappe.throw(_("Категорія позначена на видалення"))
    for field in SUPPLIER_FIELDS & set(enabled):
        if not frappe.has_permission("Item", "write"):
            frappe.throw(_("Немає права зміни реквізиту «{0}»").format(field), exc=frappe.PermissionError)


def _apply_one(name: str, enabled: dict[str, dict[str, Any]]) -> tuple[str, str]:
    """Returns (status, message); status: changed / skipped / error."""
    item = frappe.get_doc("Item", name)
    if not frappe.has_permission("Item", "write", item):
        return "error", _("Немає права на запис елемента")
    meta = item.meta
    skipped = []
    for field, spec in enabled.items():
        reason = _unavailable(field, item)
        if reason or not meta.has_field(field):
            skipped.append(reason or _("Реквізит «{0}» відсутній у номенклатурі").format(field))
            continue
        if field == "parent_item" and spec["value"]:
            if spec["value"] == item.name or spec["value"] in _descendant_groups(item.name):
                skipped.append(_("Група не може бути власним нащадком"))
                continue
        item.set(field, spec["value"])
    if skipped and len(skipped) == len(enabled):
        return "skipped", "; ".join(skipped)
    item.save()
    return "changed", "; ".join(skipped)


def _run(names: list[str], enabled: dict[str, dict[str, Any]], user: str) -> dict[str, Any]:
    protocol = {"processed": [], "skipped": [], "errors": []}
    for name in names:
        savepoint = "bulk_edit_item"
        frappe.db.savepoint(savepoint)
        try:
            status, message = _apply_one(name, enabled)
        except Exception as exc:
            frappe.db.rollback(save_point=savepoint)
            protocol["errors"].append({"item": name, "message": str(exc)})
            continue
        if status == "changed":
            protocol["processed"].append({"item": name, "message": message})
        elif status == "skipped":
            protocol["skipped"].append({"item": name, "message": message})
        else:
            protocol["errors"].append({"item": name, "message": message})
    return protocol


def _run_in_background(names, enabled, user) -> None:
    frappe.set_user(user)
    result = _run(names, enabled, user)
    frappe.db.commit()
    frappe.publish_realtime("item_bulk_edit_done", result, user=user)


@frappe.whitelist()
def preview_changes(items=None, changes=None) -> list[dict[str, Any]]:
    """Old and new value per row; rows where the change is impossible carry a reason."""
    _check_permission()
    enabled = _normalize_changes(_parse(changes, {}))
    _validate_values(enabled)
    rows = []
    for name in _parse(items, []):
        item = frappe.get_doc("Item", name)
        for field, spec in enabled.items():
            reason = _unavailable(field, item)
            rows.append(
                {
                    "item": name,
                    "field": field,
                    "old": item.get(field),
                    "new": spec["value"],
                    "error": reason,
                }
            )
    return rows


@frappe.whitelist()
def apply_changes(items=None, changes=None, background=None) -> dict[str, Any]:
    """Each item is a separate transaction; an item error does not stop the others."""
    _check_permission()
    enabled = _normalize_changes(_parse(changes, {}))
    _validate_values(enabled)
    names = list(dict.fromkeys(_parse(items, [])))
    if not names:
        frappe.throw(_("Не вибрано жодного елемента"))
    use_background = bool(int(background)) if background is not None else len(names) > BACKGROUND_THRESHOLD
    if use_background:
        frappe.enqueue(
            "beeone_app.products.page.item_bulk_edit.item_bulk_edit._run_in_background",
            queue="long",
            names=names,
            enabled=enabled,
            user=frappe.session.user,
        )
        return {"queued": True, "total": len(names)}
    return _run(names, enabled, frappe.session.user)
