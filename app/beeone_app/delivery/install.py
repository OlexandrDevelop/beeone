# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Idempotent setup of the delivery section on migrate: the predefined service, the role, the defaults of the new fields."""

import frappe

from beeone_app.delivery import constants as k

ROLE = "Менеджер доставки"


def ensure_role():
    if not frappe.db.exists("Role", ROLE):
        frappe.get_doc({"doctype": "Role", "role_name": ROLE, "desk_access": 1}).insert(ignore_permissions=True)


def ensure_provider():
    """«Нова Пошта» (`nova_poshta`) — predefined; the other services are added with their implementation of the contract."""
    if not frappe.db.exists("DocType", k.PROVIDER):
        return
    values = {"title": "Нова Пошта", "implementation": "beeone_app.delivery.nova_poshta.NovaPoshtaProvider", "supports_cod": 1,
              "supports_registry": 1, "enabled": 1}
    if frappe.db.exists(k.PROVIDER, k.PROVIDER_NP):
        frappe.db.set_value(k.PROVIDER, k.PROVIDER_NP, values, update_modified=False)
    else:
        frappe.get_doc({"doctype": k.PROVIDER, "code": k.PROVIDER_NP, **values}).insert(ignore_permissions=True)


def ensure_fields_defaults():
    """The data of the existing rows survives the new fields: `delivery_state` of the orders is «none», `no_delivery` of the
    shipments is 0. Idempotent: only the empty values are written."""
    if frappe.db.has_column(k.ORDER, "delivery_state"):
        frappe.db.sql(f"update `tab{k.ORDER}` set delivery_state = 'no_waybill' where delivery_state is null or delivery_state = ''")
    if frappe.db.has_column(k.SHIPMENT, "no_delivery"):
        frappe.db.sql(f"update `tab{k.SHIPMENT}` set no_delivery = 0 where no_delivery is null")


def ensure_items():
    """The predefined items «Транспортні послуги (доставка покупцям)» and «Комісія за грошовий переказ» (docs М4, М5)."""
    if frappe.db.table_exists("Income Expense Item"):
        from beeone_app.finance.patches.create_predefined_items import ensure_predefined_items

        ensure_predefined_items()  # creates only the predefined ids that are missing; the commit is left to the caller


def execute():
    ensure_role()
    ensure_provider()
    ensure_items()
    ensure_fields_defaults()
