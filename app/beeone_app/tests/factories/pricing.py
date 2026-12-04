# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Фабрики тестових даних для підсистеми «ціноутворення» (pricing)."""

import string
from beeone_app.tests.factories import make_tag

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_discount_type(**values):
    """Фабрика для створення запису Discount Type з унікальною назвою."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    title = values.pop("title", f"Discount {tag}")
    percent = values.pop("percent", 10.0)
    nature = values.pop("nature", "discount")
    disabled = values.pop("disabled", 0)

    defaults = {
        "doctype": "Discount Type",
        "name": title,
        "title": title,
        "nature": nature,
        "percent": percent,
        "comment": None,
        "disabled": disabled,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from beeone_app.pricing.doctype.discount_type.discount_type import DiscountType
    doc = DiscountType(defaults)
    return doc


def make_price_type(**values):
    """Фабрика для створення запису Price Type з унікальною назвою та валютою."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    defaults = {"doctype": "Price Type", "title": f"Price type {tag}"}
    defaults.update(values)
    if not defaults.get("currency"):
        from beeone_app.tests.factories.company import make_currency

        defaults["currency"] = make_currency().name
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_discount_card_type(**values):
    """Фабрика для створення виду дисконтної картки (за замовчуванням фіксований, 5 %)."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    defaults = {"doctype": "Discount Card Type", "title": f"Discount card type {tag}", "card_kind": "fixed", "fixed_percent": 5}
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_discount_card(**values):
    """Фабрика для створення дисконтної картки (вид за замовчуванням — новий фіксований, без власника)."""
    from frappe.utils import nowdate

    card_type = values.pop("card_type", None) or make_discount_card_type().name
    card_code = values.pop("card_code", None) or f"CARD{make_tag(8)}"
    type_title = frappe.db.get_value("Discount Card Type", card_type, "title")
    defaults = {"doctype": "Discount Card", "card_type": card_type, "card_code": card_code,
                "title": f"{type_title} {card_code}", "issue_date": nowdate()}
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_automatic_discount(**values):
    """Фабрика для створення автоматичної знижки (за замовчуванням −5 % на всі товари без умов)."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    defaults = {"doctype": "Automatic Discount", "title": f"Automatic discount {tag}", "assignment": "percent",
                "percent": 5, "scope_kind": "all_items"}
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_item_price(**values):
    """Фабрика для запису регістра Item Price (діюча ціна; за замовчуванням нова номенклатура, вид цін, без характеристики)."""
    from frappe.utils import now_datetime

    defaults = dict(values)
    defaults["doctype"] = "Item Price"
    if not defaults.get("item"):
        from beeone_app.tests.factories.products import make_item

        defaults["item"] = make_item().name
    if not defaults.get("price_type"):
        defaults["price_type"] = make_price_type().name
    defaults.setdefault("price", 10)
    defaults.setdefault("period", now_datetime())
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_counterparty_price_type(**values):
    """Фабрика Counterparty Price Type: постачальник, валюта й унікальна назва за замовчуванням."""
    defaults = {"doctype": "Counterparty Price Type", "title": f"Price type {make_tag(6, alphabet=string.ascii_lowercase + string.digits)}"}
    defaults.update(values)
    if not defaults.get("counterparty"):
        from beeone_app.tests.factories.counterparties import make_counterparty

        defaults["counterparty"] = make_counterparty(is_supplier=1).name
    if not defaults.get("currency"):
        from beeone_app.tests.factories.company import make_currency

        defaults["currency"] = make_currency().name
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_counterparty_item_price(**values):
    """Фабрика запису регістра Counterparty Item Price (за замовчуванням новий вид цін контрагента й номенклатура)."""
    from frappe.utils import now_datetime

    defaults = dict(values)
    defaults["doctype"] = "Counterparty Item Price"
    if not defaults.get("counterparty_price_type"):
        defaults["counterparty_price_type"] = make_counterparty_price_type().name
    if not defaults.get("counterparty"):
        defaults["counterparty"] = frappe.db.get_value("Counterparty Price Type", defaults["counterparty_price_type"], "counterparty")
    if not defaults.get("item"):
        from beeone_app.tests.factories.products import make_item

        defaults["item"] = make_item().name
    defaults.setdefault("price", 10)
    defaults.setdefault("period", now_datetime())
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc
