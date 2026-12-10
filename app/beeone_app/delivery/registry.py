# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The registry of the shipments handed to the courier (docs/доставка/робоче-місце-відправки.md, «Реєстр відправок»)."""

import frappe
from frappe import _
from frappe.utils import flt, nowdate

from beeone_app.delivery import constants as k
from beeone_app.delivery.providers import ProviderError, get_provider
from beeone_app.delivery.waybill import add_event

MSG_HANDED = "Реєстр передано кур'єру"


def recount(name):
    rows = frappe.db.sql(
        """select count(*), coalesce(sum(seats_amount), 0), coalesce(sum(weight), 0) from `tabExpress Waybill`
        where registry = %s and docstatus < 2 and state != 'cancelled'""",
        (name,),
    )[0]
    frappe.db.set_value(k.REGISTRY, name, {"waybills_count": rows[0], "seats_count": rows[1], "weight": flt(rows[2])}, update_modified=False)


def _fill_rows(registry, waybills):
    existing = {r.waybill for r in registry.waybills}
    for w in waybills:
        if w.name in existing:
            continue
        registry.append("waybills", {
            "waybill": w.name, "number": w.number, "recipient": f"{w.recipient_last_name} {w.recipient_first_name}",
            "seats": w.seats_amount, "weight": w.weight, "cod_amount": w.cod_amount if w.cod_enabled else 0, "state": w.state,
        })


def build(names, registry=None):
    """«Сформувати реєстр» / «Додати в наявний»: ЕН in the state «Створена в НП» without a registry, of one setting; more than 100
    are split into several registries. Returns {"ok", "registries": [...], "skipped": [{waybill, reason}]}"""
    waybills = [frappe.get_doc(k.WAYBILL, n) for n in dict.fromkeys(names)]
    skipped, good = [], []
    for w in waybills:
        if w.state == k.CANCELLED:
            skipped.append({"waybill": w.name, "reason": _("ЕН у стані „Скасована“ в реєстр не додається")})
        elif w.state != k.CREATED:
            skipped.append({"waybill": w.name, "reason": _("До реєстру додаються лише ЕН у стані „Створена в НП“")})
        elif w.registry:
            skipped.append({"waybill": w.name, "reason": _("ЕН {0} уже в реєстрі {1}").format(w.number, w.registry)})
        else:
            good.append(w)
    if len({w.setting for w in good}) > 1:
        return {"ok": False, "message": _("Реєстр містить ЕН іншого налаштування служби"), "registries": [], "skipped": skipped}
    if not good:
        return {"ok": False, "message": _("Немає ЕН для реєстру"), "registries": [], "skipped": skipped}
    setting = frappe.get_doc(k.SETTING, good[0].setting)
    provider = get_provider(setting)
    limit = k.LIMITS["registry_max"]
    chunks = [good[i:i + limit] for i in range(0, len(good), limit)]
    result = []
    for index, chunk in enumerate(chunks):
        target = frappe.get_doc(k.REGISTRY, registry) if registry and index == 0 else None
        if target and target.state == "handed_over":
            return {"ok": False, "message": _(MSG_HANDED), "registries": result, "skipped": skipped}
        if target and len(target.waybills) + len(chunk) > limit:
            return {"ok": False, "message": _("У реєстрі може бути не більше {0} ЕН").format(limit), "registries": result, "skipped": skipped}
        try:
            answer = provider.registry_add([w.provider_ref for w in chunk], target.provider_ref if target else None)
        except ProviderError as exc:
            return {"ok": False, "message": exc.text, "registries": result, "skipped": skipped}
        if target is None:
            target = frappe.get_doc({"doctype": k.REGISTRY, "organization": setting.organization, "setting": setting.name,
                                     "posting_date": nowdate(), "state": "created", "provider_ref": answer["ref"], "number": answer.get("number")})
        else:
            target.state = "created"
        _fill_rows(target, chunk)
        target.save(ignore_permissions=True) if target.get("creation") else target.insert(ignore_permissions=True)
        for w in chunk:
            w.registry = target.name
            add_event(w, "registry", _("Додано в реєстр {0}").format(target.number or target.name))
            w.flags.system_update = True
            w.save(ignore_permissions=True)
        recount(target.name)
        result.append(target.name)
    return {"ok": True, "registries": result, "skipped": skipped}


def remove(registry, waybill):
    """Take a waybill out of a registry; the waybill stays «Створена в НП»."""
    doc = frappe.get_doc(k.REGISTRY, registry)
    if doc.state == "handed_over":
        frappe.throw(_(MSG_HANDED))
    w = frappe.get_doc(k.WAYBILL, waybill)
    try:
        get_provider(doc.setting).registry_remove(doc.provider_ref, [w.provider_ref])
    except ProviderError as exc:
        return {"ok": False, "message": exc.text}
    doc.set("waybills", [r for r in doc.waybills if r.waybill != waybill])
    doc.save(ignore_permissions=True)
    w.registry = None
    w.flags.system_update = True
    w.save(ignore_permissions=True)
    recount(registry)
    return {"ok": True}


def delete_registry(registry):
    doc = frappe.get_doc(k.REGISTRY, registry)
    if doc.state == "handed_over":
        frappe.throw(_(MSG_HANDED))
    try:
        get_provider(doc.setting).registry_delete(doc.provider_ref)
    except ProviderError as exc:
        return {"ok": False, "message": exc.text}
    for row in doc.waybills:
        frappe.db.set_value(k.WAYBILL, row.waybill, "registry", None, update_modified=False)
    doc.state = "deleted"
    doc.save(ignore_permissions=True)
    recount(registry)
    return {"ok": True}


def mark_handed_over(registry):
    frappe.db.set_value(k.REGISTRY, registry, "state", "handed_over")
    return {"ok": True}


def after_in_transit(waybill):
    """The registry becomes «Передано» when every waybill of it is on the way (status 4 / 41 of the service)."""
    if not waybill.registry:
        return
    states = frappe.get_all(k.WAYBILL, filters={"registry": waybill.registry, "docstatus": ["<", 2]}, pluck="state")
    if states and all(s not in (k.DRAFT, k.CREATED) for s in states):
        if frappe.db.get_value(k.REGISTRY, waybill.registry, "state") == "created":
            frappe.db.set_value(k.REGISTRY, waybill.registry, "state", "handed_over")


def print_url(registry):
    doc = frappe.get_doc(k.REGISTRY, registry)
    return get_provider(doc.setting).registry_url(doc.provider_ref)
