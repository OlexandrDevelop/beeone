# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Підключити» / «Перевірити зв'язок» of a delivery service setting: the check of the key, the sender, the first fill of the
directories (docs/доставка/служба-доставки.md, «Команди»)."""

import frappe
from frappe import _

from beeone_app.delivery import constants as k
from beeone_app.delivery import directories
from beeone_app.delivery.providers import ERR_KEY, ProviderError, get_provider
from beeone_app.delivery.waybill import normalize_phone


def connect(name):
    setting = frappe.get_doc(k.SETTING, name)
    try:
        provider = get_provider(setting)
        answer = provider.check_credentials()
    except ProviderError as exc:
        text = ERR_KEY if exc.text == ERR_KEY else exc.text
        frappe.db.set_value(k.SETTING, name, "check_status", text[:250], update_modified=False)
        return {"ok": False, "message": text}
    senders, contacts = answer.get("senders") or [], answer.get("contacts") or []
    values = {}
    if senders:
        values.update(sender_ref=senders[0]["ref"], sender_title=(senders[0].get("title") or "")[:250])
    if contacts:
        values.update(sender_contact_ref=contacts[0]["ref"], sender_contact_name=(contacts[0].get("name") or "")[:250],
                      sender_phone=normalize_phone(contacts[0].get("phone")) or setting.sender_phone)
    values["check_status"] = (_("Підключено: {0}").format(values.get("sender_title") or ""))[:250]
    frappe.db.set_value(k.SETTING, name, values, update_modified=False)
    setting.reload()
    stats = None
    if directories.cache_is_empty(setting.provider) or setting.mode == "emulator":
        stats = directories.refresh(setting)
    _default_address(setting)
    return {"ok": True, "message": values["check_status"], "directories": stats}


def _default_address(setting):
    """The place of the organization (by its name) and its first working office, when the address is not set yet."""
    if setting.sender_city and setting.sender_warehouse:
        return
    organization_city = (frappe.db.get_value("Organization", setting.organization, "actual_address") or "").lower()
    cities = frappe.get_all(k.CITY, filters={"provider": setting.provider, "is_active": 1}, fields=["name", "title"], order_by="title")
    city = next((c for c in cities if c.title.lower() in organization_city), None) or next((c for c in cities if c.title == "Київ"), None)
    if not city:
        return
    warehouse = frappe.db.get_value(k.WAREHOUSE, {"city": city.name, "is_active": 1, "warehouse_kind": "branch"}, "name", order_by="number")
    if warehouse:
        frappe.db.set_value(k.SETTING, setting.name, {"sender_city": city.name, "sender_warehouse": warehouse}, update_modified=False)
