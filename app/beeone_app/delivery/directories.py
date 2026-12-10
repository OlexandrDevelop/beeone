# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The cache of the places and offices of a delivery service and the type-ahead over it (docs/доставка/довідники-нової-пошти.md).

The user never waits for the service on a keystroke: `search_cities` / `search_warehouses` read the cache only. The only
call to the service is the reserve search over an EMPTY cache, once per session, never written to the cache.
"""

import json
import re

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, flt, now_datetime

from beeone_app.delivery import constants as k
from beeone_app.delivery.providers import ProviderError, get_provider

KIND_BY_TITLE = (("поштомат", "postomat"), ("вантаж", "cargo_office"), ("відділення", "branch"), ("пункт приймання", "branch"))
SEARCH_LIMIT = 20
MIN_QUERY = 2
EMPTY_TEXT = "Нічого не знайдено. Перевірте написання; довідник оновлюється щоночі (останнє оновлення: {0})."
TOO_OFTEN = "Довідники можна оновлювати не частіше разу на годину"


def normalize(text):
    """The search key: lower case, no apostrophes, hyphens and «м.», «с.», «смт»."""
    text = (text or "").lower()
    text = re.sub(r"[’'ʼ`´-]", "", text)
    text = re.sub(r"^(?:м\.|с\.|смт\.?)\s*", "", text.strip())
    text = re.sub(r"\s+(?:м\.|с\.)\s*", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def kind_of(title):
    low = (title or "").lower()
    for part, kind in KIND_BY_TITLE:
        if part in low:
            return kind
    return "other"


def _existing(doctype, provider):
    return {r.ref: r for r in frappe.get_all(doctype, filters={"provider": provider}, fields=["name", "ref", "is_active"], limit_page_length=0)}


def _insert(doctype, values):
    doc = frappe.get_doc({"doctype": doctype, **values})
    doc.name = frappe.generate_hash(length=10)
    doc.db_insert()


def sync_cities(setting, provider=None, stats=None):
    """The full traversal of the places: updates and creates, then — only when the traversal reached the end — the places
    missing in the answer become inactive. Returns the counters."""
    setting = frappe.get_doc(k.SETTING, setting) if isinstance(setting, str) else setting
    provider = provider or get_provider(setting)
    stats = stats if stats is not None else {"created": 0, "updated": 0, "deactivated": 0, "errors": 0}
    existing = _existing(k.CITY, setting.provider)
    seen = set()
    now = now_datetime()
    for page in provider.load_cities():
        for row in page:
            seen.add(row["ref"])
            values = {
                "title": row["title"], "settlement_type": row.get("settlement_type"), "area_title": row.get("area"),
                "region_title": row.get("region"), "search_key": normalize(row["title"]) or row["title"].lower(),
                "has_warehouses": cint(row.get("has_warehouses", 1)), "is_active": 1, "synced_at": now,
            }
            found = existing.get(row["ref"])
            if found:
                frappe.db.set_value(k.CITY, found.name, values, update_modified=False)
                stats["updated"] += 1
            else:
                _insert(k.CITY, {"provider": setting.provider, "ref": row["ref"], **values})
                stats["created"] += 1
        frappe.db.commit() if not frappe.flags.in_test else None
    for ref, row in existing.items():
        if ref not in seen and row.is_active:
            frappe.db.set_value(k.CITY, row.name, "is_active", 0, update_modified=False)
            stats["deactivated"] += 1
    return stats


def sync_warehouses(setting, provider=None, city_ref=None, stats=None):
    """The full traversal of the offices (or of one place after «office not found / closed»); a traversal that did not reach
    the end never deactivates an office."""
    setting = frappe.get_doc(k.SETTING, setting) if isinstance(setting, str) else setting
    provider = provider or get_provider(setting)
    stats = stats if stats is not None else {"created": 0, "updated": 0, "deactivated": 0, "errors": 0}
    cities = {r.ref: r.name for r in frappe.get_all(k.CITY, filters={"provider": setting.provider}, fields=["name", "ref"], limit_page_length=0)}
    existing = _existing(k.WAREHOUSE, setting.provider)
    seen = set()
    now = now_datetime()
    for page in provider.load_warehouses(city_ref):
        for row in page:
            city = cities.get(row["city_ref"])
            if not city:
                stats["errors"] += 1
                continue
            seen.add(row["ref"])
            kind = kind_of(row.get("kind") or row.get("kind_title") or row.get("title"))
            values = {
                "city": city, "number": cint(row.get("number")), "warehouse_kind": kind, "title": (row.get("title") or "")[:250],
                "address": (row.get("address") or "")[:250], "max_weight": flt(row.get("max_weight")),
                "max_seat_weight": flt(row.get("max_seat_weight")), "phone": (row.get("phone") or "")[:30], "schedule": row.get("schedule"),
                "latitude": flt(row.get("latitude")), "longitude": flt(row.get("longitude")),
                "is_active": 1 if (row.get("status") or "Working") == "Working" else 0,
                "search_key": normalize(f"{row.get('title')} {row.get('address')} {row.get('number')}")[:300] or str(row["ref"]),
                "synced_at": now,
            }
            found = existing.get(row["ref"])
            if found:
                frappe.db.set_value(k.WAREHOUSE, found.name, values, update_modified=False)
                stats["updated"] += 1
            else:
                _insert(k.WAREHOUSE, {"provider": setting.provider, "ref": row["ref"], **values})
                stats["created"] += 1
        frappe.db.commit() if not frappe.flags.in_test else None
    if not city_ref:
        for ref, row in existing.items():
            if ref not in seen and row.is_active:
                frappe.db.set_value(k.WAREHOUSE, row.name, "is_active", 0, update_modified=False)
                stats["deactivated"] += 1
    return stats


def refresh(setting, manual=False):
    """The whole refresh of a setting («Оновити довідники», the nightly job, the first fill); a note in the Exchange Log."""
    setting = frappe.get_doc(k.SETTING, setting) if isinstance(setting, str) else setting
    if manual and setting.directories_synced_at and setting.directories_synced_at > add_to_date(now_datetime(), minutes=-k.LIMITS["manual_refresh_minutes"]):
        frappe.throw(_(TOO_OFTEN))
    stats = {"created": 0, "updated": 0, "deactivated": 0, "errors": 0}
    status = "Success"
    try:
        provider = get_provider(setting)
        sync_cities(setting, provider, stats)
        sync_warehouses(setting, provider, stats=stats)
        frappe.db.set_value(k.SETTING, setting.name, "directories_synced_at", now_datetime(), update_modified=False)
    except ProviderError as exc:
        status = "Failed"
        stats["errors"] += 1
        frappe.db.set_value(k.SETTING, setting.name, "check_status", exc.text[:250], update_modified=False)
        _notify_admins(setting, exc.text)
    _log(setting, status, stats)
    return stats


def _log(setting, status, stats):
    if not frappe.db.exists("DocType", "Exchange Log"):
        return
    try:
        log = frappe.get_doc({
            "doctype": "Exchange Log", "handler": "delivery_directories", "direction": "Import", "status": status,
            "started": now_datetime(), "user": frappe.session.user, "reference": setting.name, "created": stats["created"],
            "updated": stats["updated"], "errors": stats["errors"],
            "details": json.dumps({"deactivated": stats["deactivated"]}),
        })
        log.flags.exchange_log = True
        log.insert(ignore_permissions=True)
    except Exception:
        frappe.log_error(title="Delivery directories: the Exchange Log was not written")


def _notify_admins(setting, text):
    from beeone_app.delivery.notify import notify_admins

    notify_admins(_("Служба доставки: не вдалося оновити довідники ({0})").format(setting.title or setting.name), text)


def nightly_refresh():
    """03:00: every active setting of a real service (the emulator is skipped)."""
    for name in frappe.get_all(k.SETTING, filters={"disabled": 0, "mode": "live"}, pluck="name"):
        try:
            refresh(name)
        except Exception:
            frappe.log_error(title="Delivery directories nightly refresh: " + name)


def cache_is_empty(provider_code):
    return not frappe.db.exists(k.CITY, {"provider": provider_code})


# ---------------------------------------------------------------- the type-ahead (the cache only)
def search_cities(provider, query, limit=SEARCH_LIMIT, setting=None):
    """Active places whose key starts with the query first, then those that contain it; the places with offices first."""
    key = normalize(query)
    if len(key) < MIN_QUERY:
        return {"rows": [], "message": None}
    rows = frappe.db.sql(
        """select name, title, settlement_type, area_title, region_title, has_warehouses,
            case when search_key like %(start)s then 0 else 1 end as rank
        from `tabDelivery City` where provider = %(provider)s and is_active = 1 and search_key like %(any)s
        order by rank, has_warehouses desc, length(title), title limit %(limit)s""",
        {"provider": provider, "start": key + "%", "any": "%" + key + "%", "limit": cint(limit)},
        as_dict=True,
    )
    for row in rows:
        row["label"] = city_label(row)
    message = None
    if not rows:
        message, rows = _reserve_or_message(provider, key, setting)
    return {"rows": rows, "message": message}


def _reserve_or_message(provider, key, setting):
    if cache_is_empty(provider) and setting and not frappe.flags.get("delivery_reserve_used_" + provider):
        # one reserve request per session over an empty cache; its result is shown, never written
        frappe.flags["delivery_reserve_used_" + provider] = True
        try:
            found = get_provider(setting).search_settlements(key, SEARCH_LIMIT)
            return None, [{"name": None, "ref": r["ref"], "title": r["title"], "label": r["title"], "area_title": r.get("area")} for r in found]
        except ProviderError:
            pass
    synced = frappe.db.get_value(k.SETTING, {"provider": provider}, "directories_synced_at")
    return _(EMPTY_TEXT).format(synced or "—"), []


def city_label(row):
    parts = [f"{row['settlement_type']} {row['title']}".strip() if row.get("settlement_type") else row["title"], row.get("region_title"), row.get("area_title")]
    return ", ".join(p for p in parts if p)


def search_warehouses(city, query="", kind="all", limit=SEARCH_LIMIT):
    """The offices of the chosen place: by number («12», «№12»), street or a part of the address; `kind` is «all», «warehouse»
    or «postomat». Without a place the field is unavailable."""
    if not city:
        return {"rows": [], "message": _("Спершу оберіть населений пункт")}
    filters = {"city": city, "is_active": 1}
    if kind == "postomat":
        filters["warehouse_kind"] = "postomat"
    elif kind == "warehouse":
        filters["warehouse_kind"] = ["in", ["branch", "cargo_office", "other"]]
    key = normalize((query or "").replace("№", ""))
    conditions, values = ["city = %(city)s", "is_active = 1"], {"city": city, "limit": cint(limit)}
    if kind == "postomat":
        conditions.append("warehouse_kind = 'postomat'")
    elif kind == "warehouse":
        conditions.append("warehouse_kind != 'postomat'")
    order = "number, title"
    if key:
        if key.isdigit():
            conditions.append("(cast(number as char) like %(start)s or search_key like %(any)s)")
            values["start"] = key + "%"
        else:
            conditions.append("search_key like %(any)s")
        values["any"] = "%" + key + "%"
    rows = frappe.db.sql(
        f"""select name, title, number, address, warehouse_kind, max_weight, max_seat_weight
        from `tabDelivery Warehouse` where {' and '.join(conditions)} order by {order} limit %(limit)s""",
        values,
        as_dict=True,
    )
    for row in rows:
        row["label"] = warehouse_label(row)
    return {"rows": rows, "message": None}


def warehouse_label(row):
    prefix = "Поштомат" if row.get("warehouse_kind") == "postomat" else "Відділення"
    return f"{prefix} №{row.get('number')}: {row.get('address') or row.get('title')}"


@frappe.whitelist()
def find_cities(provider, query, setting=None):
    frappe.has_permission(k.CITY, "read", throw=True)
    return search_cities(provider, query, setting=setting)


@frappe.whitelist()
def find_warehouses(city, query="", kind="all"):
    frappe.has_permission(k.WAREHOUSE, "read", throw=True)
    return search_warehouses(city, query, kind)
