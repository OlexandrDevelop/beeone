# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import json
from typing import Any

import frappe
from frappe import _

ALLOWED_ROLES = {
    "Administrator",
    "System Manager",
    "Адміністратор",
    "Видалення позначених об'єктів",
}

IGNORED_DOCTYPES = {
    "Communication",
    "ToDo",
    "Activity Log",
    "Version",
    "Deleted Document",
    "Comment",
    "Notification Log",
    "Prepared Report",
    "Email Queue",
    "Email Queue Recipient",
    "DocShare",
    "View Log",
}

def _check_permission():
    if not frappe:
        return
    user = frappe.session.user if hasattr(frappe, "session") and frappe.session else None
    if user == "Administrator":
        return
    user_roles = set(frappe.get_roles(user) if user else [])
    if not user_roles.intersection(ALLOWED_ROLES):
        frappe.throw(
            _("Немає прав на операцію з позначеними на видалення об'єктами"),
            exc=frappe.PermissionError,
        )


def _is_predefined(doctype: str, docname: str) -> bool:
    try:
        from frappe.beeone import catalog_meta

        cat = catalog_meta.get_catalog(doctype)
        field = getattr(cat, "predefined_field", None) if cat else None
        if field and frappe.db.get_value(doctype, docname, field):
            return True
    except Exception:
        pass
    for col in ("is_predefined", "predefined_id"):
        try:
            if frappe.db.has_column(doctype, col) and frappe.db.get_value(doctype, docname, col):
                return True
        except Exception:
            pass
    return False


def _get_ignored_doctypes() -> set[str]:
    ignored = set(IGNORED_DOCTYPES)
    if frappe and hasattr(frappe, "get_hooks"):
        try:
            extra = frappe.get_hooks("ignore_links_on_delete") or []
            ignored.update(extra)
        except Exception:
            pass
    return ignored


def get_all_doctypes_with_deletion_mark() -> list[str]:
    if not frappe or not hasattr(frappe, "db") or not frappe.db:
        return []

    doctypes: set[str] = set()
    try:
        df_parents = frappe.get_all(
            "DocField",
            filters={"fieldname": "deletion_mark"},
            pluck="parent",
            distinct=True,
        )
        doctypes.update(df_parents)
    except Exception:
        pass

    try:
        cf_dts = frappe.get_all(
            "Custom Field",
            filters={"fieldname": "deletion_mark"},
            pluck="dt",
            distinct=True,
        )
        doctypes.update(cf_dts)
    except Exception:
        pass

    valid_dts: list[str] = []
    for dt in sorted(doctypes):
        try:
            if not frappe.db.table_exists(dt):
                continue
            meta = frappe.get_meta(dt)
            if meta.issingle or meta.istable or meta.is_virtual:
                continue
            if not frappe.db.has_column(dt, "deletion_mark"):
                continue
            valid_dts.append(dt)
        except Exception:
            continue
    return valid_dts


def get_blocking_references(
    doctype: str,
    docname: str,
    allowed_marked_set: set[tuple[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Find all references to (doctype, docname) from records not marked for deletion."""
    if not frappe or not hasattr(frappe, "db") or not frappe.db:
        return []

    from frappe.model.delete_doc import get_dynamic_link_map
    from frappe.model.rename_doc import get_link_fields

    ignored = _get_ignored_doctypes()
    blocking_refs: list[dict[str, Any]] = []

    # Check predefined element protection
    if _is_predefined(doctype, docname):
        blocking_refs.append({
            "reference_doctype": doctype,
            "reference_docname": docname,
            "reason": _("Предвизначений елемент не можна видалити"),
        })

    # Check submitted status for submittable documents
    try:
        meta = frappe.get_meta(doctype)
        if meta.is_submittable:
            docstatus = frappe.db.get_value(doctype, docname, "docstatus")
            if docstatus == 1:
                blocking_refs.append({
                    "reference_doctype": doctype,
                    "reference_docname": docname,
                    "reason": _("Документ проведений (необхідно спочатку скасувати проведення)"),
                })
    except Exception:
        pass

    # 1. Static Link Fields
    try:
        link_fields = get_link_fields(doctype)
    except Exception:
        link_fields = []

    for lf in link_fields:
        ref_dt = lf.get("parent")
        ref_field = lf.get("fieldname")
        issingle = lf.get("issingle")

        if not ref_dt or not ref_field or ref_dt in ignored:
            continue

        if issingle:
            try:
                val = frappe.db.get_single_value(ref_dt, ref_field)
                if val == docname:
                    blocking_refs.append({
                        "reference_doctype": ref_dt,
                        "reference_docname": ref_dt,
                        "fieldname": ref_field,
                    })
            except Exception:
                pass
            continue

        try:
            if not frappe.db.table_exists(ref_dt):
                continue
            ref_meta = frappe.get_meta(ref_dt)
            if ref_meta.is_virtual:
                continue

            if ref_meta.istable:
                rows = frappe.db.get_values(
                    ref_dt,
                    {ref_field: docname},
                    ["name", "parent", "parenttype"],
                    as_dict=True,
                ) or []
                for row in rows:
                    p_dt = row.get("parenttype")
                    p_dn = row.get("parent")
                    if not p_dt or not p_dn or p_dt in ignored:
                        continue
                    if p_dt == doctype and p_dn == docname:
                        continue
                    if allowed_marked_set and (p_dt, p_dn) in allowed_marked_set:
                        continue
                    if frappe.db.has_column(p_dt, "deletion_mark"):
                        del_mark = frappe.db.get_value(p_dt, p_dn, "deletion_mark")
                        if del_mark == 1:
                            continue
                    blocking_refs.append({
                        "reference_doctype": p_dt,
                        "reference_docname": p_dn,
                        "fieldname": ref_field,
                    })
            else:
                rows = frappe.db.get_values(
                    ref_dt,
                    {ref_field: docname},
                    ["name"],
                    as_dict=True,
                ) or []
                for row in rows:
                    r_dn = row.get("name")
                    if not r_dn or (ref_dt == doctype and r_dn == docname):
                        continue
                    if allowed_marked_set and (ref_dt, r_dn) in allowed_marked_set:
                        continue
                    if frappe.db.has_column(ref_dt, "deletion_mark"):
                        del_mark = frappe.db.get_value(ref_dt, r_dn, "deletion_mark")
                        if del_mark == 1:
                            continue
                    blocking_refs.append({
                        "reference_doctype": ref_dt,
                        "reference_docname": r_dn,
                        "fieldname": ref_field,
                    })
        except Exception:
            continue

    # 2. Dynamic Link Fields
    try:
        dyn_map = get_dynamic_link_map()
        dyn_fields = dyn_map.get(doctype, [])
    except Exception:
        dyn_fields = []

    for df in dyn_fields:
        ref_dt = df.parent
        if not ref_dt or ref_dt in ignored:
            continue
        try:
            ref_meta = frappe.get_meta(ref_dt)
            if ref_meta.is_virtual:
                continue

            if ref_meta.issingle:
                refdoc = frappe.db.get_singles_dict(ref_dt)
                if (
                    refdoc.get(df.options) == doctype
                    and refdoc.get(df.fieldname) == docname
                ):
                    blocking_refs.append({
                        "reference_doctype": ref_dt,
                        "reference_docname": ref_dt,
                        "fieldname": df.fieldname,
                    })
                continue

            if not frappe.db.table_exists(ref_dt):
                continue

            if ref_meta.istable:
                rows = frappe.db.get_values(
                    ref_dt,
                    {df.options: doctype, df.fieldname: docname},
                    ["name", "parent", "parenttype"],
                    as_dict=True,
                ) or []
                for row in rows:
                    p_dt = row.get("parenttype")
                    p_dn = row.get("parent")
                    if not p_dt or not p_dn or p_dt in ignored:
                        continue
                    if p_dt == doctype and p_dn == docname:
                        continue
                    if allowed_marked_set and (p_dt, p_dn) in allowed_marked_set:
                        continue
                    if frappe.db.has_column(p_dt, "deletion_mark"):
                        del_mark = frappe.db.get_value(p_dt, p_dn, "deletion_mark")
                        if del_mark == 1:
                            continue
                    blocking_refs.append({
                        "reference_doctype": p_dt,
                        "reference_docname": p_dn,
                        "fieldname": df.fieldname,
                    })
            else:
                rows = frappe.db.get_values(
                    ref_dt,
                    {df.options: doctype, df.fieldname: docname},
                    ["name"],
                    as_dict=True,
                ) or []
                for row in rows:
                    r_dn = row.get("name")
                    if not r_dn or (ref_dt == doctype and r_dn == docname):
                        continue
                    if allowed_marked_set and (ref_dt, r_dn) in allowed_marked_set:
                        continue
                    if frappe.db.has_column(ref_dt, "deletion_mark"):
                        del_mark = frappe.db.get_value(ref_dt, r_dn, "deletion_mark")
                        if del_mark == 1:
                            continue
                    blocking_refs.append({
                        "reference_doctype": ref_dt,
                        "reference_docname": r_dn,
                        "fieldname": df.fieldname,
                    })
        except Exception:
            continue

    return blocking_refs


@frappe.whitelist()
def get_marked_items(object_types: Any = None) -> list[dict[str, Any]]:
    """Search for marked items (deletion_mark=1) and calculate reference integrity."""
    _check_permission()

    if isinstance(object_types, str):
        try:
            object_types = json.loads(object_types)
        except Exception:
            object_types = [object_types]

    if object_types:
        dts = [
            dt for dt in object_types
            if frappe.db.table_exists(dt) and frappe.db.has_column(dt, "deletion_mark")
        ]
    else:
        dts = get_all_doctypes_with_deletion_mark()

    results: list[dict[str, Any]] = []
    idx = 1
    for dt in dts:
        records = frappe.get_all(
            dt,
            filters={"deletion_mark": 1},
            fields=["name"],
            order_by="name asc",
        )
        for rec in records:
            name = rec.name
            blocking = get_blocking_references(dt, name)
            blocking_count = len(blocking)
            results.append({
                "idx": idx,
                "object_type": dt,
                "object_name": name,
                "blocking_refs": blocking_count,
                "delete_flag": 1 if blocking_count == 0 else 0,
                "references": blocking,
            })
            idx += 1

    return results


@frappe.whitelist()
def delete_marked_items(
    items: Any = None,
    mode: str = "all",
    stop_on_error: bool = False,
    object_types: Any = None,
) -> dict[str, Any]:
    """Safely delete marked items with reference integrity check and iterative ordering."""
    _check_permission()

    stop_on_error = bool(stop_on_error)
    mode = str(mode or "all").lower()

    if isinstance(items, str):
        try:
            items = json.loads(items)
        except Exception:
            items = []

    if items is None or (mode == "all" and not items):
        all_marked = get_marked_items(object_types=object_types)
        candidates = [it for it in all_marked if it.get("delete_flag")]
        blocked = [it for it in all_marked if not it.get("delete_flag")]
    else:
        blocked = []
        candidates = []
        for it in items:
            if not isinstance(it, dict):
                continue
            if "delete_flag" in it and not it.get("delete_flag"):
                continue
            ot = it.get("object_type")
            on = it.get("object_name")
            if ot and on:
                candidates.append({"object_type": ot, "object_name": on})

    if not candidates and not blocked:
        return {
            "success_count": 0,
            "failed_count": 0,
            "total_count": 0,
            "deleted": [],
            "failed": [],
            "message": _("Не вибрано жодного об'єкта для видалення"),
        }

    from beeone_app.administration.audit import log_event

    log_event(
        _("Видалення позначених: початок"),
        _("Режим: {0}; об'єктів до видалення: {1}; заблоковано посиланнями: {2}").format(mode, len(candidates), len(blocked)),
    )
    result = _delete_candidates(candidates, blocked, stop_on_error)
    log_event(
        _("Видалення позначених: результат"),
        result["message"] + f" ({_('помилок')}: {result['failed_count']})",
        status="Failed" if result["failed_count"] else "Success",
    )
    return result


def _detach_batch_references(ot: str, on: str, batch_set: set[tuple[str, str]]) -> bool:
    """Clear the optional links to (ot, on) kept by other objects of the same batch (they are deleted together).

    A counterparty and its contract point at each other (the main contract of the counterparty, the counterparty of
    the contract): neither can be deleted first until one of the links is cleared. Returns True when a link was cleared.
    """
    from frappe.model.rename_doc import get_link_fields

    cleared = False
    for lf in get_link_fields(ot):
        ref_dt, field = lf.get("parent"), lf.get("fieldname")
        if not ref_dt or not field or lf.get("issingle") or (ref_dt, "") == (ot, ""):
            continue
        meta = frappe.get_meta(ref_dt)
        if meta.istable or meta.is_virtual or not frappe.db.table_exists(ref_dt):
            continue
        df = meta.get_field(field)
        if not df or df.reqd:
            continue
        for ref_name in frappe.get_all(ref_dt, filters={field: on}, pluck="name"):
            if (ref_dt, ref_name) in batch_set and (ref_dt, ref_name) != (ot, on):
                frappe.db.set_value(ref_dt, ref_name, field, None, update_modified=False)
                cleared = True
    return cleared


def _delete_candidates(candidates, blocked, stop_on_error):
    batch_set = {(c["object_type"], c["object_name"]) for c in candidates}
    deleted: list[dict[str, str]] = []
    failed: list[dict[str, str]] = [
        {
            "object_type": b["object_type"],
            "object_name": b["object_name"],
            "reason": _("Посилається непозначених об'єктів ({0})").format(b.get("blocking_refs") or 0),
        }
        for b in blocked
    ]
    total = len(candidates) + len(blocked)
    to_delete: list[dict[str, str]] = []

    for c in candidates:
        ot = c["object_type"]
        on = c["object_name"]

        if not frappe.db.exists(ot, on):
            continue

        if frappe.db.has_column(ot, "deletion_mark"):
            val = frappe.db.get_value(ot, on, "deletion_mark")
            if val != 1:
                failed.append({
                    "object_type": ot,
                    "object_name": on,
                    "reason": _("Об'єкт не позначено на видалення"),
                })
                if stop_on_error:
                    break
                continue

        if _is_predefined(ot, on):
            failed.append({
                "object_type": ot,
                "object_name": on,
                "reason": _("Предвизначений елемент не можна видалити"),
            })
            if stop_on_error:
                break
            continue

        blocking = get_blocking_references(ot, on, allowed_marked_set=batch_set)
        if blocking:
            failed.append({
                "object_type": ot,
                "object_name": on,
                "reason": _("Посилається непозначених об'єктів ({0})").format(len(blocking)),
            })
            if stop_on_error:
                break
            continue

        to_delete.append(c)

    if stop_on_error and len(failed) > len(blocked):
        return {
            "success_count": len(deleted),
            "failed_count": len(failed),
            "total_count": total,
            "deleted": deleted,
            "failed": failed,
            "message": _("Видалення зупинено через помилку"),
        }

    def _sort_key(c: dict[str, str]):
        ot = c["object_type"]
        on = c["object_name"]
        meta = frappe.get_meta(ot)
        is_doc = 1 if (meta.is_submittable or meta.has_field("docstatus")) else 2
        is_group = 0
        if frappe.db.has_column(ot, "is_group"):
            is_group = frappe.db.get_value(ot, on, "is_group") or 0
        return (is_doc, is_group, ot, on)

    to_delete.sort(key=_sort_key)

    remaining = list(to_delete)
    max_passes = max(len(remaining) + 1, 3) + 3
    detached_once = False

    for _pass in range(max_passes):
        if not remaining:
            break
        progress = False
        next_remaining: list[dict[str, str]] = []

        for c in remaining:
            ot = c["object_type"]
            on = c["object_name"]

            if not frappe.db.exists(ot, on):
                progress = True
                continue

            savepoint_name = f"del_{_pass}_{len(deleted)}"
            frappe.db.savepoint(savepoint_name)
            try:
                frappe.delete_doc(ot, on, ignore_permissions=True, force=False)
                deleted.append({"object_type": ot, "object_name": on})
                progress = True
            except frappe.LinkExistsError:
                frappe.db.rollback(save_point=savepoint_name)
                next_remaining.append(c)
            except Exception as exc:
                frappe.db.rollback(save_point=savepoint_name)
                failed.append({
                    "object_type": ot,
                    "object_name": on,
                    "reason": str(exc),
                })
                if stop_on_error:
                    remaining = []
                    next_remaining = []
                    break

        if not progress and next_remaining and not detached_once:
            detached_once = True
            if any(_detach_batch_references(c["object_type"], c["object_name"], batch_set) for c in next_remaining):
                progress = True
        elif progress:
            detached_once = False
        if not progress and next_remaining:
            for c in next_remaining:
                failed.append({
                    "object_type": c["object_type"],
                    "object_name": c["object_name"],
                    "reason": _("Неможливо видалити через блокуючі або циклічні посилання"),
                })
            break

        remaining = next_remaining

    return {
        "success_count": len(deleted),
        "failed_count": len(failed),
        "total_count": total,
        "deleted": deleted,
        "failed": failed,
        "message": _("Видалено {0} з {1}").format(len(deleted), total),
    }
