# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The server of the page «Відправки» (docs/доставка/робоче-місце-відправки.md). The page keeps no data of its own: it reads the
shipments, the express waybills and the registries, and every command is a service of this package. The rights are applied here
again: a «Менеджер з продажу» sees only his shipments, whatever the browser sends."""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, date_diff, flt, getdate, now_datetime, nowdate

from beeone_app.delivery import constants as k
from beeone_app.delivery import orders, registry, statuses
from beeone_app.delivery import waybill as service

MAX_PERIOD = 92
MSG_NO_SETTING = "Для організації {0} служба доставки не налаштована"
MSG_PERIOD = "Кінець періоду раніше за початок"
MSG_PERIOD_LONG = "Період не може бути довшим за 92 дні"
MSG_STALE = "Статуси не оновлювалися з {0}. Перевірте зв'язок із Новою Поштою"
COMMAND_ROLES = ("Менеджер доставки", "Менеджер з продажу", "Комірник", "Адміністратор")


def _check_option():
    from beeone_app.company.settings import is_enabled

    if not is_enabled(k.OPTION):
        frappe.throw(_("Доставка вимкнена"))


def _scope(user=None):
    """The employees whose shipments the user may see; None = all."""
    from beeone_app.sales.doctype.express_waybill.express_waybill import _employees, _own_only

    user = user or frappe.session.user
    if user == "Administrator" or not _own_only(user):
        return None
    return _employees(user) or ["-"]


def _filters(args):
    args = frappe._dict(frappe.parse_json(args) if isinstance(args, str) else (args or {}))
    organization = args.organization or frappe.defaults.get_user_default("Organization")
    if not organization:
        rows = frappe.get_all("Organization", pluck="name", limit=1)
        organization = rows[0] if rows else None
    args.organization = organization
    args.date_to = args.date_to or nowdate()
    args.date_from = args.date_from or add_days(args.date_to, -14)
    if getdate(args.date_from) > getdate(args.date_to):
        frappe.throw(_(MSG_PERIOD))
    if date_diff(args.date_to, args.date_from) > MAX_PERIOD:
        frappe.throw(_(MSG_PERIOD_LONG))
    scope = _scope()
    if scope is not None:
        args.responsible_scope = scope
    return args


def settings(organization):
    return frappe.get_all(k.SETTING, filters={"organization": organization, "disabled": 0}, fields=["name", "title", "mode", "statuses_synced_at", "provider"])


# ---------------------------------------------------------------- tab 1: «До відправки»
def to_send(args):
    f = _filters(args)
    conditions = ["s.docstatus = 1", "s.operation_kind = 'sale'", "s.organization = %(organization)s", "s.posting_date between %(date_from)s and %(date_to)s",
                  "coalesce(s.no_delivery, 0) = 0" if frappe.db.has_column(k.SHIPMENT, "no_delivery") else "1=1"]
    values = {"organization": f.organization, "date_from": f.date_from, "date_to": f.date_to}
    if f.get("counterparty"):
        conditions.append("s.counterparty = %(counterparty)s")
        values["counterparty"] = f.counterparty
    if f.get("responsible"):
        conditions.append("s.responsible = %(responsible)s")
        values["responsible"] = f.responsible
    if f.get("warehouse"):
        conditions.append("s.warehouse = %(warehouse)s")
        values["warehouse"] = f.warehouse
    if f.get("responsible_scope") is not None:
        conditions.append("s.responsible in %(scope)s")
        values["scope"] = tuple(f.responsible_scope)
    if cint(f.get("only_delivery", 1)) and not cint(f.get("include_without_order", 1)):
        conditions.append("s.customer_order is not null")
    shipments = frappe.db.sql(
        f"""select s.name, s.number, s.posting_date, s.counterparty, s.document_amount, s.customer_order, s.responsible, s.contract
        from `tabSales Shipment` s where {' and '.join(conditions)} order by s.posting_date desc, s.name limit 500""",
        values, as_dict=True)
    result = []
    for row in shipments:
        active = frappe.get_all(k.WAYBILL, filters={"sales_shipment": row.name, "docstatus": ["<", 2], "state": ["in", list(k.ACTIVE_FOR_ORDER)]}, pluck="state")
        if active and (any(s in (k.REFUSED, k.RETURNED) for s in active) or not _has_remainder(row.name)):
            continue
        result.append(_to_send_row(row, f.organization))
    return {"rows": result, "count": len(result)}


def _has_remainder(shipment):
    try:
        return any(r["left"] > 0 for r in service.base_remainder(k.SHIPMENT, shipment))
    except Exception:
        return False


def _to_send_row(row, organization):
    contact = service.contact_values(row.counterparty)
    recipient = service.find_recipient(k.PROVIDER_NP, row.counterparty, contact.get("recipient_phone"), contact.get("recipient_last_name"))
    city = warehouse = None
    if recipient:
        city = recipient.last_city
        warehouse = recipient.last_warehouse if recipient.last_warehouse and frappe.db.get_value(k.WAREHOUSE, recipient.last_warehouse, "is_active") else None
    remainder = []
    try:
        remainder = service.base_remainder(k.SHIPMENT, row.name)
    except Exception:
        pass
    weight = round(sum(r["weight"] for r in remainder), 3)
    unpaid = service.unpaid_amount(k.SHIPMENT, row.name)
    missing = not (contact.get("recipient_phone") and warehouse)
    return {
        "shipment": row.name, "number": row.number, "date": str(row.posting_date), "counterparty": row.counterparty,
        "recipient": " ".join(p for p in (contact.get("recipient_last_name"), contact.get("recipient_first_name")) if p), "phone": contact.get("recipient_phone"),
        "city": frappe.db.get_value(k.CITY, city, "title") if city else None, "warehouse": frappe.db.get_value(k.WAREHOUSE, warehouse, "title") if warehouse else None,
        "amount": flt(row.document_amount), "cod": unpaid > 0, "cod_amount": unpaid, "weight": weight, "customer_order": row.customer_order,
        "responsible": row.responsible, "missing_data": missing, "no_weight": bool(remainder) and not all(r["has_weight"] for r in remainder),
    }


# ---------------------------------------------------------------- tab 2: «ЕН»
def waybills(args):
    f = _filters(args)
    conditions = ["w.organization = %(organization)s", "w.docstatus < 2", "w.posting_date between %(date_from)s and %(date_to)s"]
    values = {"organization": f.organization, "date_from": f.date_from, "date_to": f.date_to}
    states = f.get("states")
    if states:
        conditions.append("w.state in %(states)s")
        values["states"] = tuple(states)
    if f.get("setting"):
        conditions.append("w.setting = %(setting)s")
        values["setting"] = f.setting
    if f.get("counterparty"):
        conditions.append("w.counterparty = %(counterparty)s")
        values["counterparty"] = f.counterparty
    if cint(f.get("cod")):
        conditions.append("w.cod_enabled = 1")
    if f.get("number"):
        conditions.append("w.number like %(number)s")
        values["number"] = "%" + f.number + "%"
    if f.get("responsible_scope") is not None:
        conditions.append("w.responsible in %(scope)s")
        values["scope"] = tuple(f.responsible_scope)
    quick = f.get("quick")
    stuck = cint(f.get("stuck_days") or k.LIMITS["stuck_days"])
    if quick == "refused":
        conditions.append("(w.state = 'refused' or (w.state = 'returned' and w.customer_return is null))")
    elif quick == "stuck":
        conditions.append("w.state = 'arrived' and w.arrived_at <= %(stuck_limit)s")
        values["stuck_limit"] = add_days(now_datetime(), -stuck)
    elif quick == "unpaid_cod":
        conditions.append("w.cod_enabled = 1 and w.state = 'received' and coalesce(w.transferred_amount, 0) = 0")
    elif quick == "no_registry":
        conditions.append("w.state = 'created' and w.registry is null")
    rows = frappe.db.sql(
        f"""select w.name, w.number, w.posting_date, w.state, w.provider_status_code, w.provider_status_text, w.recipient_last_name, w.recipient_first_name,
        w.recipient_city, w.recipient_warehouse, w.cod_enabled, w.cod_amount, w.estimated_cost, w.actual_cost, w.scheduled_delivery_date, w.arrived_at,
        w.registry, w.base_doctype, w.base_name, w.responsible, w.transferred_amount, w.customer_return, w.docstatus
        from `tabExpress Waybill` w where {' and '.join(conditions)} order by w.posting_date desc, w.creation desc limit 1000""",
        values, as_dict=True)
    today = getdate(nowdate())
    cities = {r.name: r.title for r in frappe.get_all(k.CITY, fields=["name", "title"], filters={"name": ["in", [r.recipient_city for r in rows if r.recipient_city] or [""]]})}
    warehouses = {r.name: r.title for r in frappe.get_all(k.WAREHOUSE, fields=["name", "title"], filters={"name": ["in", [r.recipient_warehouse for r in rows if r.recipient_warehouse] or [""]]})}
    out, totals = [], {"count": 0, "estimated": 0.0, "cod_pending": 0.0, "cod_in_transit": 0.0}
    for r in rows:
        days = date_diff(today, getdate(r.arrived_at)) if r.state == k.ARRIVED and r.arrived_at else None
        r["days_at_warehouse"] = days
        r["stuck"] = bool(days is not None and days >= stuck)
        r["recipient"] = f"{r.recipient_last_name or ''} {r.recipient_first_name or ''}".strip()
        r["city"], r["warehouse"] = cities.get(r.recipient_city), warehouses.get(r.recipient_warehouse)
        out.append(r)
        totals["count"] += 1
        totals["estimated"] += flt(r.actual_cost) or flt(r.estimated_cost)
        if r.cod_enabled and r.state in (k.CREATED, k.IN_TRANSIT, k.ARRIVED):
            totals["cod_pending"] += flt(r.cod_amount)
        if r.cod_enabled and r.state == k.RECEIVED and not flt(r.transferred_amount):
            totals["cod_in_transit"] += flt(r.cod_amount)
    return {"rows": out, "totals": {k_: round(v, 2) if isinstance(v, float) else v for k_, v in totals.items()}}


def stale_warning(organization):
    """The warning when the statuses of a setting are older than 2 hours on a working day."""
    now = now_datetime()
    if now.weekday() >= 5:
        return None
    for s in settings(organization):
        if s.mode != "emulator" and s.statuses_synced_at and (now - s.statuses_synced_at).total_seconds() > 7200:
            return _(MSG_STALE).format(s.statuses_synced_at.strftime("%H:%M"))
    return None


@frappe.whitelist()
def get_state(args=None):
    """The whole state of the page: the settings, both tabs, the counters, the warnings."""
    _check_option()
    f = _filters(args)
    if not f.organization:
        return {"settings": [], "message": _("Організацію не вибрано")}
    available = settings(f.organization)
    if not available:
        return {"settings": [], "message": _(MSG_NO_SETTING).format(f.organization), "configure": True}
    send = to_send(args)
    ways = waybills(args)
    last = max((s.statuses_synced_at for s in available if s.statuses_synced_at), default=None)
    return {"settings": available, "to_send": send, "waybills": ways, "last_poll": str(last) if last else None, "warning": stale_warning(f.organization),
            "filters": {"organization": f.organization, "date_from": str(f.date_from), "date_to": str(f.date_to)}}


# ---------------------------------------------------------------- commands
def _need_roles(user=None, roles=None):
    user = user or frappe.session.user
    if user != "Administrator" and not set(COMMAND_ROLES) & set(roles if roles is not None else frappe.get_roles(user)):
        frappe.throw(_("Недостатньо прав"), frappe.PermissionError)


def _names(value):
    return list(dict.fromkeys(frappe.parse_json(value) if isinstance(value, str) else (value or [])))


def _own_shipment(name):
    scope = _scope()
    if scope is not None and frappe.db.get_value(k.SHIPMENT, name, "responsible") not in scope:
        frappe.throw(_("Недостатньо прав"), frappe.PermissionError)


@frappe.whitelist()
def bulk_create(shipments, as_drafts=0, cod=None, organization=None):
    """«Створити ЕН»: one waybill per shipment and at once «Створити в НП»; the error of one shipment does not stop the others.
    `cod` — a list of the shipments whose waybill has cash on delivery. Returns the rows «відвантаження — результат/причина»."""
    _check_option()
    _need_roles()
    shipments = _names(shipments)
    if len(shipments) > k.LIMITS["bulk_create_max"]:
        frappe.throw(_("За одну дію — не більше {0} відвантажень").format(k.LIMITS["bulk_create_max"]))
    cod_set = set(_names(cod))
    results = []
    for name in shipments:
        point = "delivery_bulk_" + frappe.generate_hash(length=6)
        frappe.db.savepoint(point)
        try:
            _own_shipment(name)
            doc = service.build_from_base(k.SHIPMENT, name, cod=name in cod_set)
            doc.insert()
            if cint(as_drafts):
                results.append({"shipment": name, "ok": True, "waybill": doc.name, "number": None})
                continue
            outcome = service.create_in_provider(doc.name)
            if outcome["ok"]:
                results.append({"shipment": name, "ok": True, "waybill": doc.name, "number": outcome.get("number")})
            else:
                # the draft stays for a correction; the reason is the human text of the service
                results.append({"shipment": name, "ok": False, "waybill": doc.name, "reason": outcome["message"]})
        except Exception as exc:
            frappe.db.rollback(save_point=point)
            results.append({"shipment": name, "ok": False, "reason": _reason(exc)})
    created = sum(1 for r in results if r["ok"])
    return {"created": created, "failed": len(results) - created, "rows": results}


def _reason(exc):
    text = getattr(exc, "text", None) or str(exc)
    return frappe.utils.strip_html(text)[:250]


def _each(names, function, *args):
    results = []
    for name in _names(names):
        try:
            outcome = function(name, *args)
        except Exception as exc:
            outcome = {"ok": False, "message": _reason(exc)}
        results.append({"waybill": name, **outcome})
    ok = sum(1 for r in results if r.get("ok"))
    return {"done": ok, "failed": len(results) - ok, "rows": results}


@frappe.whitelist()
def cancel_in_provider(names):
    _need_roles()
    return _each(names, service.cancel_in_provider)


@frappe.whitelist()
def create_customer_returns(names):
    _need_roles()
    return _each(names, orders.create_customer_return)


@frappe.whitelist()
def copy_waybills(names):
    _need_roles()
    created = []
    for name in _names(names):
        doc = service.copy_waybill(name)
        doc.insert()
        created.append(doc.name)
    return {"created": created}


@frappe.whitelist()
def refresh_statuses(names=None, args=None):
    """«Оновити статуси» of the selected waybills, or of every active one of the tab when nothing is selected."""
    _check_option()
    selected = _names(names)
    if not selected:
        selected = [r["name"] for r in waybills(args)["rows"] if r["state"] in k.POLLED]
    outcome = statuses.refresh(selected)
    return outcome


@frappe.whitelist()
def build_registry(names, registry_name=None):
    _need_roles()
    return registry.build(_names(names), registry_name)


@frappe.whitelist()
def mark_no_delivery(shipments, value=1):
    _need_roles()
    for name in _names(shipments):
        _own_shipment(name)
        frappe.db.set_value(k.SHIPMENT, name, "no_delivery", cint(value), update_modified=False)
    return {"ok": True}


@frappe.whitelist()
def label_url(names, fmt="a4"):
    """The URLs of the download of the PDF of the selected waybills: one file per 50 waybills (the key never reaches the browser)."""
    from urllib.parse import quote

    names = _names(names)
    size = k.LIMITS["label_batch_max"]
    return {"urls": [f"/api/method/beeone_app.delivery.waybill.download_labels?names={quote(json.dumps(names[i:i + size]))}&fmt={fmt}"
                     for i in range(0, len(names), size)]}
