# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Delivery Service Setting: the connection of an organization to a delivery service (docs/доставка/служба-доставки.md).

The API key is a Password: stored encrypted, never returned by the API, the form, the journal or the export.
In the mode «Емулятор» no key is needed and nothing is sent; the mode exists only on a test base and on the demo site.
"""

import frappe
from frappe import _
from frappe.model.document import Document

from beeone_app.delivery import constants as k

LIVE_REQUIRED = ("api_key", "sender_ref", "sender_contact_ref", "sender_phone", "sender_city", "sender_warehouse")
LABELS = {"api_key": "API-ключ", "sender_ref": "Відправник", "sender_contact_ref": "Контактна особа відправника",
          "sender_phone": "Телефон відправника", "sender_city": "Місто відправлення", "sender_warehouse": "Адреса відправлення"}
MSG_EMULATOR = "Емулятор у робочій базі заборонений"


def emulator_allowed():
    if frappe.conf.developer_mode or frappe.flags.in_test:
        return True
    try:
        from frappe.beeone import demo_mode

        return bool(demo_mode.enabled())
    except Exception:
        return False


class DeliveryServiceSetting(Document):
    def validate(self):
        self.title = f"{self.organization} — {self.provider}"
        self.fill_defaults()
        if frappe.db.exists(k.SETTING, {"organization": self.organization, "provider": self.provider, "name": ["!=", self.name or ""]}):
            frappe.throw(_("Для організації {0} служба {1} уже налаштована").format(self.organization, self.provider))
        if self.mode == "emulator":
            if not emulator_allowed():
                frappe.throw(_(MSG_EMULATOR))
        else:
            if not self.disabled:
                for field in LIVE_REQUIRED:
                    value = self.get_password("api_key", raise_exception=False) if field == "api_key" and not self.is_new() else self.get(field)
                    if field == "api_key":
                        value = value or self.api_key
                    if not value:
                        frappe.throw(_("Не заповнено поле „{0}“").format(_(LABELS[field])), frappe.MandatoryError)
        if self.sender_phone and self.mode != "emulator":
            from beeone_app.delivery.waybill import normalize_phone

            if not normalize_phone(self.sender_phone):
                frappe.throw(_("Телефон має бути у форматі 380XXXXXXXXX"))
        if flt_(self.default_weight) <= 0:
            frappe.throw(_("Вага за замовчуванням має бути більше нуля"))
        if self.sender_city and self.sender_warehouse:
            city, kind = frappe.db.get_value(k.WAREHOUSE, self.sender_warehouse, ["city", "warehouse_kind"])
            if city != self.sender_city:
                frappe.throw(_("Адреса відправлення має належати місту відправлення"))
            if kind == "postomat":
                frappe.throw(_("Відправлення з поштомата не підтримується"))
        if self.default_payment_method == "non_cash" and not self.contract:
            frappe.throw(_("Для безготівкової оплати вкажіть договір служби доставки"))
        if self.default_payer == "third_party":
            frappe.throw(_("Платник «Третя особа» недоступний у налаштуванні"))
        if self.has_value_changed("api_key"):
            self.check_status = None

    def fill_defaults(self):
        """The predefined items of the settlement (docs: «Надходження від покупців», «Транспортні послуги», «Комісія за грошовий переказ»)."""
        from beeone_app.money.data.cash_flow_items import get_predefined

        if not self.cash_flow_item:
            try:
                self.cash_flow_item = get_predefined("customer_receipts")
            except KeyError:
                pass
        for field, predefined_id in (("delivery_expense_item", "delivery_transport"), ("commission_expense_item", "transfer_commission")):
            if not self.get(field):
                name = frappe.db.get_value("Income Expense Item", {"predefined_id": predefined_id})
                if name:
                    self.set(field, name)

    def on_trash(self):
        if frappe.db.exists(k.WAYBILL, {"setting": self.name, "state": ["not in", [k.DRAFT, k.CANCELLED]]}):
            frappe.throw(_("Є експрес-накладні за цим налаштуванням"))

    def onload(self):
        # the key is never sent to the browser: only a mask and whether it is set
        self.set_onload("has_api_key", bool(self.get_password("api_key", raise_exception=False)))


def flt_(value):
    return float(value or 0)


@frappe.whitelist()
def connect(name):
    """«Підключити» / «Перевірити зв'язок»: checks the key, fills the sender from the answer, loads the directories."""
    from beeone_app.delivery import setup_connection

    frappe.has_permission(k.SETTING, "write", name, throw=True)
    return setup_connection.connect(name)


@frappe.whitelist()
def refresh_directories(name):
    from beeone_app.delivery import directories

    frappe.has_permission(k.SETTING, "write", name, throw=True)
    return directories.refresh(name, manual=True)
