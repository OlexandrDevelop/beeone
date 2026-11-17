# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Currency: server identity checks on save (KOM-032).

Source: docs/компанія/валюти.md (Код, Цифровий код, Найменування › Перевірки при записі).
"""

import re

import frappe
from frappe import _

ACCOUNTING_CODE = "UAH"
CODE_RE = re.compile(r"^[A-Z]{3}$")
NUMERIC_RE = re.compile(r"^[0-9]{3}$")


def _text(value):
    return (value or "").strip() if isinstance(value, str) else (value or "")


def is_used(currency):
    """Whether a rate record or any Link field of another record refers to the currency.

    KOM-034 confirms the full implementation; here only Currency Rate and Link fields count.
    """
    from frappe.model.rename_doc import get_link_fields

    for link in get_link_fields("Currency"):
        if link.issingle:
            continue
        filters = {link.fieldname: currency}
        if link.parent == "Currency":
            filters["name"] = ["!=", currency]
        if frappe.get_all(link.parent, filters=filters, limit=1):
            return True
    return False


def _check_required(doc):
    for fieldname, label in (
        ("currency_name", "Код"),
        ("numeric_code", "Цифровий код"),
        ("title", "Найменування"),
    ):
        if not _text(doc.get(fieldname)):
            frappe.throw(_("Не заповнено поле „{0}“").format(label))


def _check_format(doc):
    if not CODE_RE.match(doc.currency_name):
        frappe.throw(_("Код валюти має складатися з 3 латинських літер"))
    if not NUMERIC_RE.match(doc.numeric_code):
        frappe.throw(_("Цифровий код має складатися з 3 цифр"))


def _others(doc, fieldname, value):
    filters = {fieldname: value}
    if doc.name and not doc.is_new():
        filters["name"] = ["!=", doc.name]
    return frappe.get_all("Currency", filters=filters, fields=["name", "title"], limit=1)


def _check_unique(doc):
    if _others(doc, "currency_name", doc.currency_name):
        frappe.throw(_("Валюта з кодом „{0}“ уже існує").format(doc.currency_name))
    owner = _others(doc, "numeric_code", doc.numeric_code)
    if owner:
        frappe.throw(
            _("Цифровий код „{0}“ уже використовується валютою „{1}“").format(
                doc.numeric_code, owner[0].title
            )
        )
    if _others(doc, "title", doc.title):
        frappe.throw(_("Валюта „{0}“ уже існує").format(doc.title))


def _check_immutable(doc):
    if doc.is_new():
        return
    before = frappe.db.get_value(
        "Currency", doc.name, ["currency_name", "numeric_code"], as_dict=True
    )
    if not before:
        return
    code_changed = before.currency_name != doc.currency_name
    numeric_changed = before.numeric_code != doc.numeric_code
    if not (code_changed or numeric_changed):
        return
    if doc.name == ACCOUNTING_CODE or before.currency_name == ACCOUNTING_CODE:
        frappe.throw(_("Валюту обліку змінювати не можна"))
    if is_used(doc.name):
        frappe.throw(_("Код валюти не можна змінити: валюту використано"))


def validate(doc, method=None):
    """Order: required, format, uniqueness, immutability."""
    doc.currency_name = _text(doc.currency_name)
    doc.numeric_code = _text(doc.numeric_code)
    doc.title = _text(doc.title)
    _check_required(doc)
    _check_format(doc)
    _check_unique(doc)
    _check_immutable(doc)
