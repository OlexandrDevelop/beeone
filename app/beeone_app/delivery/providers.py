# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The contract `DeliveryProvider` and the choice of the implementation (docs/доставка/служба-доставки.md).

The waybill and the workplace never know which delivery service they work with: every call goes through the provider
that `get_provider(setting)` returns. Nova Poshta is the first implementation, the emulator is the second one.
In the mode «Емулятор», in the tests and on the demo site the real implementation is never created
(docs/доставка/емулятор-нової-пошти.md): the guard raises before any network call.
"""

import frappe

NETWORK_FORBIDDEN = "Мережевий виклик до НП у режимі емулятора"

# human texts of the errors (docs/доставка/експрес-накладна.md, «Помилки»)
ERR_KEY = "Нова Пошта не прийняла ключ API. Адміністратору: замініть ключ у налаштуванні служби доставки."
ERR_PHONE = "Телефон одержувача відхилено службою доставки. Перевірте номер."
ERR_WAREHOUSE = "Відділення не приймає такий вантаж. Оберіть інше відділення."
ERR_WEIGHT = "Службою доставки відхилено вагу/габарити: {0}."
ERR_FUNDS = "У службі доставки недостатньо коштів/ліміту за договором."
ERR_NETWORK = "Не вдалося з'єднатися з Новою Поштою. Спробуйте ще раз, документ не змінено."
ERR_OTHER = "Нова Пошта повернула помилку: {0}"
ERR_CANCEL_LATE = "Скасувати можна лише до передачі відправлення"
ERR_LABEL = "Не вдалося отримати наклейку. Спробуйте пізніше або надрукуйте з кабінету НП."


class ProviderError(Exception):
    """An error of the delivery service: a code and the text for the user (never the JSON of the service, never a key)."""

    def __init__(self, text, code=None, retryable=False):
        super().__init__(text)
        self.text = text
        self.code = code
        self.retryable = retryable


def human_error(code, text=None, status=None):
    """The user text of an error answer of the service."""
    raw = str(text or "")
    low = raw.lower()
    if "api key" in low or "api_key" in low:
        return ERR_KEY
    if "recipientsphone" in low.replace(" ", "") or "phone" in low:
        return ERR_PHONE
    if "recipientaddress" in low.replace(" ", ""):
        return ERR_WAREHOUSE
    if "weight" in low or "volumetric" in low:
        return ERR_WEIGHT.format(raw[:200])
    if "limit" in low or "недостатньо" in low:
        return ERR_FUNDS
    return ERR_OTHER.format(raw[:250]) + (f" ({code})" if code else "")


class DeliveryProvider:
    """The contract. Every method returns neutral structures (dicts) and raises `ProviderError`."""

    code = ""
    supports_cod = True
    supports_registry = True

    def __init__(self, setting):
        self.setting = setting

    # credentials and directories
    def check_credentials(self):
        """-> {"senders": [{ref, title}], "contacts": [{ref, name, phone}]}"""
        raise NotImplementedError

    def load_cities(self):
        """-> iterator of pages: lists of {ref, title, settlement_type, area, region, has_warehouses}"""
        raise NotImplementedError

    def load_warehouses(self, city_ref=None):
        """-> iterator of pages: lists of {ref, city_ref, number, kind_title, title, address, ...}"""
        raise NotImplementedError

    def search_settlements(self, query, limit=20):
        """The reserve request of the type-ahead over an empty cache: -> list of {ref, title, area}; never cached."""
        raise NotImplementedError

    # recipient, price, documents
    def ensure_recipient(self, recipient):
        """-> {"ref", "contact_ref"}; idempotent."""
        raise NotImplementedError

    def estimate(self, waybill):
        """-> {"cost", "delivery_date"}"""
        raise NotImplementedError

    def create(self, waybill):
        """-> {"ref", "number", "estimated_cost", "scheduled_delivery_date"}"""
        raise NotImplementedError

    def find_existing(self, waybill):
        """The waybill created by an earlier request that timed out: -> {"ref", "number"...} or None."""
        return None

    def update(self, waybill):
        raise NotImplementedError

    def can_change(self, waybill):
        """The service still lets the waybill be changed or deleted (status «створено, не відправлено»)."""
        return True

    def delete(self, waybill):
        raise NotImplementedError

    def statuses(self, documents):
        """documents: [{"number", "phone"}] (up to 100) -> [{number, code, text, scheduled_delivery_date, recipient_datetime,
        document_cost, redelivery_sum, return_date}]"""
        raise NotImplementedError

    def label_url(self, waybills, fmt):
        raise NotImplementedError

    def fetch_label(self, waybills, fmt):
        """The PDF bytes of the labels (the key never reaches the browser)."""
        raise NotImplementedError

    def registry_add(self, refs, registry_ref=None, date=None):
        """-> {"ref", "number"}"""
        raise NotImplementedError

    def registry_remove(self, registry_ref, refs):
        raise NotImplementedError

    def registry_delete(self, registry_ref):
        raise NotImplementedError

    def registry_url(self, registry_ref):
        raise NotImplementedError

    def can_return(self, waybill):
        return True

    def create_return(self, waybill):
        """-> {"number"}"""
        raise NotImplementedError


_IMPLEMENTATIONS = {}


def register(mode, code, cls):
    _IMPLEMENTATIONS[(mode, code)] = cls


def _load():
    # imported late: the implementations import this module
    from beeone_app.delivery import emulator, nova_poshta  # noqa: F401


def network_allowed():
    """Real requests are allowed only on a working site: never in the tests and never on the demo site."""
    if frappe.flags.in_test:
        return False
    try:
        from frappe.beeone import demo_mode

        if demo_mode.enabled():
            return False
    except Exception:
        pass
    return True


def assert_network_allowed():
    if not network_allowed():
        raise ProviderError(NETWORK_FORBIDDEN)


def get_provider(setting):
    """The implementation of the service for the setting (a document or its name)."""
    setting = frappe.get_doc("Delivery Service Setting", setting) if isinstance(setting, str) else setting
    _load()
    code = setting.provider
    mode = "emulator" if setting.mode == "emulator" else "live"
    if mode == "live" and not network_allowed():
        # the real implementation is not created on a test or demo site
        raise ProviderError(NETWORK_FORBIDDEN)
    cls = _IMPLEMENTATIONS.get((mode, code))
    if not cls:
        raise ProviderError(f"Служба доставки {code} не підтримується")
    return cls(setting)
