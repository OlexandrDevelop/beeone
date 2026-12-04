# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Any

import frappe
from frappe import _

ALLOWED_ROLES = {
    "Administrator",
    "System Manager",
    "Адміністратор",
    "Заміна дублів контрагентів",
}

DOCTYPE = "Counterparty"
LOCK_KEY = "merge-counterparties"
BACKGROUND_THRESHOLD = 100

CRITERIA = ("edrpou", "itn", "name", "all")
REASONS = {"edrpou": "ЄДРПОУ/РНОКПП", "itn": "ІПН", "name": "Найменування"}

_LEGAL_FORMS = re.compile(r"\b(тов|фоп|пп|пат|зат|ат|тзов|тдв)\b", re.IGNORECASE)
_NOISE = re.compile(r"[\"'«»„“”`’.,;:()\-]")
_SPACES = re.compile(r"\s+")

# Fields of the main record that are completed from a duplicate when empty.
FILL_FIELDS = ("edrpou", "itn", "main_phone", "main_email", "comment", "full_name", "legal_address")


def _check_permission():
    user = frappe.session.user
    if user == "Administrator":
        return
    if not set(frappe.get_roles(user)).intersection(ALLOWED_ROLES):
        frappe.throw(
            _("Немає прав на заміну дублів контрагентів"),
            exc=frappe.PermissionError,
        )


def normalize_name(value: str | None) -> str:
    """Name without case, quotes, legal form and extra spaces."""
    text = _NOISE.sub(" ", (value or "").lower())
    text = _LEGAL_FORMS.sub(" ", text)
    return _SPACES.sub(" ", text).strip()


def _key(value: str | None) -> str:
    return _SPACES.sub("", (value or "")).upper()


def _count_references(name: str) -> int:
    from frappe.model.rename_doc import get_link_fields

    total = 0
    for lf in get_link_fields(DOCTYPE):
        ref_dt, field = lf.get("parent"), lf.get("fieldname")
        if not ref_dt or not field or lf.get("issingle"):
            continue
        try:
            if frappe.db.table_exists(ref_dt):
                total += frappe.db.count(ref_dt, {field: name})
        except Exception:
            continue
    return total


def _candidates(group: str | None) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {"deletion_mark": 0, "is_group": 0}
    if group:
        grp = frappe.db.get_value(DOCTYPE, group, ["lft", "rgt"], as_dict=True)
        if grp and grp.lft is not None:
            filters["lft"] = [">=", grp.lft]
            filters["rgt"] = ["<=", grp.rgt]
        else:
            filters["parent_counterparty"] = group
    # get_list applies the user's permission/access-group restrictions.
    return frappe.get_list(
        DOCTYPE,
        filters=filters,
        fields=[
            "name", "counterparty_name", "counterparty_kind", "edrpou", "itn", "creation",
        ],
        order_by="creation asc",
        limit_page_length=0,
    )


def _components(pairs: list[tuple[str, str]]) -> list[tuple[list[str], set[str]]]:
    """Union records that share a key; returns (members, reasons) per component."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_key: dict[tuple[str, str], list[str]] = defaultdict(list)
    for name, (crit, key) in pairs:
        by_key[(crit, key)].append(name)
    for members in by_key.values():
        if len(members) > 1:
            root = find(members[0])
            for m in members[1:]:
                parent[find(m)] = root
    groups: dict[str, list[str]] = defaultdict(list)
    reasons: dict[str, set[str]] = defaultdict(set)
    for (crit, _key_value), members in by_key.items():
        if len(members) > 1:
            reasons[find(members[0])].add(crit)
    for name in list(parent):
        groups[find(name)].append(name)
    return [(m, reasons[r]) for r, m in groups.items() if len(m) > 1]


@frappe.whitelist()
def find_duplicates(criteria: str = "edrpou", group: str | None = None) -> dict[str, Any]:
    """Build groups of duplicate counterparties; nothing is written."""
    _check_permission()
    criteria = criteria or "edrpou"
    if criteria not in CRITERIA:
        frappe.throw(_("Невідомий критерій пошуку дублів: {0}").format(criteria))

    records = _candidates(group)
    by_name = {r.name: r for r in records}
    crits = ("edrpou", "itn", "name") if criteria == "all" else (criteria,)

    pairs: list[tuple[str, tuple[str, str]]] = []
    for r in records:
        for crit in crits:
            if crit == "name":
                # Different kinds (legal / natural person) are never grouped by name.
                value = normalize_name(r.counterparty_name)
                value = f"{r.counterparty_kind}|{value}" if value else ""
            else:
                value = _key(r.get(crit))
            if value:  # empty values are never a match
                pairs.append((r.name, (crit, value)))

    rows: list[dict[str, Any]] = []
    for no, (members, reasons) in enumerate(
        sorted(_components(pairs), key=lambda c: min(by_name[m].creation for m in c[0])), start=1
    ):
        counts = {m: _count_references(m) for m in members}
        main = sorted(members, key=lambda m: (-counts[m], by_name[m].creation))[0]
        reason = ", ".join(REASONS[c] for c in crits if c in reasons)
        for m in sorted(members, key=lambda m: (m != main, by_name[m].creation)):
            rows.append({
                "group_no": no,
                "counterparty": m,
                "is_main": 1 if m == main else 0,
                "match_reason": reason[:100],
                "ref_count": counts[m],
            })

    group_count = len({r["group_no"] for r in rows})
    return {
        "duplicate_groups": rows,
        "group_count": group_count,
        "background": 1 if group_count > BACKGROUND_THRESHOLD else 0,
    }


def _validate_groups(rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    groups: dict[int, dict[str, Any]] = {}
    seen: dict[str, int] = {}
    for row in rows:
        no = int(row.get("group_no") or 0)
        g = groups.setdefault(no, {"main": [], "dups": []})
        cp = row.get("counterparty")
        if not cp:
            continue
        if row.get("is_main"):
            g["main"].append(cp)
        else:
            g["dups"].append(cp)
        if cp in seen and seen[cp] != no:
            frappe.throw(_("Контрагент „{0}“ входить до кількох груп").format(cp))
        seen[cp] = no

    result = {}
    for no, g in groups.items():
        if len(g["main"]) != 1:
            frappe.throw(_("У групі {0} не вибрано основного контрагента").format(no))
        if not g["dups"]:
            continue  # a group with a single record is dropped
        if frappe.db.get_value(DOCTYPE, g["main"][0], "deletion_mark"):
            frappe.throw(_("Основний контрагент групи {0} позначений на видалення").format(no))
        result[no] = {"main": g["main"][0], "dups": g["dups"]}
    return result


def _closed_period_documents(duplicate: str) -> int:
    """Count submitted documents of a closed period that refer to the duplicate."""
    try:
        from beeone_app.core.periods import count_closed_period_references  # type: ignore
    except Exception:
        return 0
    return int(count_closed_period_references(DOCTYPE, duplicate) or 0)


def _record_change(name: str, changes: dict[str, Any]) -> None:
    """Write the direct set_value changes of a counterparty to the change log (the set_value itself bypasses it)."""
    from frappe.beeone.change_log import record_change

    old = frappe.db.get_value(DOCTYPE, name, list(changes), as_dict=True)
    rows = [
        {"field": f, "old_value": "" if old[f] is None else str(old[f]), "new_value": "" if v is None else str(v)}
        for f, v in changes.items()
        if old[f] != v
    ]
    if rows:
        record_change(frappe.get_doc(DOCTYPE, name), rows)


def _merge_one(main: str, dup: str, fill_empty: bool, merge_children: bool, criteria: str) -> dict[str, int]:
    from frappe.model.rename_doc import get_link_fields

    replaced: dict[str, int] = defaultdict(int)
    for lf in get_link_fields(DOCTYPE):
        ref_dt, field = lf.get("parent"), lf.get("fieldname")
        if not ref_dt or not field or lf.get("issingle") or ref_dt == DOCTYPE:
            continue
        if not merge_children and ref_dt in {"Counterparty Contract", "Contact", "Bank Account"}:
            continue
        if not frappe.db.table_exists(ref_dt):
            continue
        count = frappe.db.count(ref_dt, {field: dup})
        if count:
            frappe.db.set_value(ref_dt, {field: dup}, field, main, update_modified=False)
            replaced[ref_dt] += count

    if fill_empty:
        main_vals = frappe.db.get_value(DOCTYPE, main, list(FILL_FIELDS), as_dict=True)
        dup_vals = frappe.db.get_value(DOCTYPE, dup, list(FILL_FIELDS), as_dict=True)
        updates = {f: dup_vals[f] for f in FILL_FIELDS if not main_vals[f] and dup_vals[f]}
        if updates:
            _record_change(main, updates)
            frappe.db.set_value(DOCTYPE, main, updates)

    if merge_children:
        comment = _("Обʼєднано з {0} {1}").format(main, frappe.utils.today())
        marks = {"deletion_mark": 1, "comment": comment}
        _record_change(dup, marks)
        frappe.db.set_value(DOCTYPE, dup, marks)
    return dict(replaced)


@frappe.whitelist()
def merge_duplicates(
    duplicate_groups: Any,
    criteria: str = "edrpou",
    fill_empty: Any = 1,
    merge_children: Any = 1,
) -> dict[str, Any]:
    """Re-point references from duplicates to the main record and mark duplicates for deletion."""
    _check_permission()
    if isinstance(duplicate_groups, str):
        duplicate_groups = json.loads(duplicate_groups or "[]")
    fill_empty, merge_children = bool(int(fill_empty or 0)), bool(int(merge_children or 0))
    groups = _validate_groups(duplicate_groups or [])
    if not groups:
        frappe.throw(_("Немає груп дублів для заміни"))

    if frappe.cache().get_value(LOCK_KEY):
        frappe.throw(_("Заміна дублів контрагентів уже виконується"))
    frappe.cache().set_value(LOCK_KEY, frappe.session.user, expires_in_sec=3600)

    from beeone_app.administration.audit import log_event

    merged = 0
    replaced: dict[str, int] = defaultdict(int)
    errors: list[dict[str, str]] = []
    log_event(
        _("Заміна дублів контрагентів: початок"),
        _("Груп дублів: {0}; критерій: {1}").format(len(groups), criteria),
        reference_doctype=DOCTYPE,
    )
    try:
        for g in groups.values():
            for dup in g["dups"]:
                closed = _closed_period_documents(dup)
                if closed:
                    errors.append({
                        "counterparty": dup,
                        "reason": _("Є документи закритого періоду ({0})").format(closed),
                    })
                    continue
                savepoint = f"merge_{merged}_{len(errors)}"
                frappe.db.savepoint(savepoint)
                try:
                    for dt, n in _merge_one(g["main"], dup, fill_empty, merge_children, criteria).items():
                        replaced[dt] += n
                    merged += 1
                except Exception as exc:
                    frappe.db.rollback(save_point=savepoint)
                    errors.append({"counterparty": dup, "reason": str(exc)})
        log_event(
            _("Заміна дублів контрагентів: результат"),
            _("Обʼєднано {0} дублів у {1} групах, помилок: {2}").format(merged, len(groups), len(errors))
            + "".join(f"\n{e['counterparty']}: {e['reason']}" for e in errors[:50]),
            status="Failed" if errors else "Success",
            reference_doctype=DOCTYPE,
        )
        frappe.db.commit()
    finally:
        frappe.cache().delete_value(LOCK_KEY)

    return {
        "groups": len(groups),
        "merged": merged,
        "replaced": dict(replaced),
        "failed_count": len(errors),
        "errors": errors,
        "message": _("Обʼєднано {0} дублів у {1} групах").format(merged, len(groups)),
    }
