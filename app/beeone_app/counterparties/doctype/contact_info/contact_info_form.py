# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Form behavior of the Contact Info row (KNT-036, FND-004).

Source of truth: docs/контрагенти/контактна-інформація.md, "Форма запису".
"""

import frappe

from beeone_app.core.forms import confirm, on_change, on_copy, on_create
from beeone_app.counterparties import contact_info as ci
from beeone_app.counterparties import enums

CONFIRM_TEXT = "Складові (адреса/телефон) буде очищено. Продовжити?"
_CLEAR_ON_TYPE_CHANGE = {
    "address": ("country", *ci.ADDRESS_FIELDS),
    "phone": ("phone_country_code", *ci.PHONE_FIELDS, "phone_digits"),
}


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _set(doc, field, value):
    if isinstance(doc, dict):
        doc[field] = value
    else:
        doc.set(field, value)


def _create_context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _has_components(doc, type_):
    if type_ == "address":
        return ci.has_address_components(doc)
    if type_ == "phone":
        return ci.has_phone_components(doc)
    return False


@on_create("Contact Info")
def on_create_contact_info(doc):
    _set(doc, "country", ci.DEFAULT_COUNTRY)
    _set(doc, "phone_country_code", ci.DEFAULT_PHONE_CODE)
    _set(doc, "comment", "")
    context = _create_context(doc)
    owner_type, owner = context.get("owner_type"), context.get("owner")
    if not owner_type:
        return
    existing = []
    if owner:
        existing = frappe.get_all(
            "Contact Info", filters={"owner_type": owner_type, "owner": owner}, pluck="kind"
        )
    _set(doc, "owner_type", owner_type)
    _set(doc, "line_no", ci.next_line_no(owner_type, owner) if owner else 1)
    _set(doc, "kind", ci.default_kind(owner_type, existing))
    _set(doc, "type", enums.CONTACT_INFO_KIND_TYPE[_get(doc, "kind")])


@on_copy("Contact Info")
def on_copy_contact_info(doc, source):
    for field in (
        "kind", "type", "presentation", "country", "comment", "phone_digits",
        *ci.ADDRESS_FIELDS, "phone_country_code", *ci.PHONE_FIELDS,
    ):
        _set(doc, field, _get(source, field, ""))


@on_change("Contact Info", "kind")
def on_change_kind(doc, row=None):
    new_type = enums.CONTACT_INFO_KIND_TYPE.get(_get(doc, "kind"))
    old_type = _get(doc, "type")
    if not new_type:
        return
    if new_type != old_type:
        if _has_components(doc, old_type):
            confirm(CONFIRM_TEXT)
        for field in _CLEAR_ON_TYPE_CHANGE.get(old_type, ()):
            _set(doc, field, "")
        if new_type == "address":
            _set(doc, "country", ci.DEFAULT_COUNTRY)
        if new_type == "phone":
            _set(doc, "phone_country_code", ci.DEFAULT_PHONE_CODE)
        _set(doc, "presentation", "")
        _set(doc, "phone_digits", "")
    _set(doc, "type", new_type)


def _rebuild_address(doc):
    if _get(doc, "type") == "address":
        _set(doc, "presentation", ci.address_presentation(doc))


def _rebuild_phone(doc):
    if _get(doc, "type") == "phone":
        _set(doc, "presentation", ci.phone_presentation(doc))
        _set(doc, "phone_digits", ci.phone_digits(doc))


def _address_changed(doc, row=None):
    _rebuild_address(doc)


def _phone_changed(doc, row=None):
    _rebuild_phone(doc)


for _field in ("country", *ci.ADDRESS_FIELDS):
    on_change("Contact Info", _field)(_address_changed)
for _field in ("phone_country_code", *ci.PHONE_FIELDS):
    on_change("Contact Info", _field)(_phone_changed)


@on_change("Contact Info", "presentation")
def on_change_presentation(doc, row=None):
    type_ = _get(doc, "type")
    value = _get(doc, "presentation", "")
    if type_ == "email":
        _set(doc, "presentation", str(value).strip().lower())
    elif type_ == "address" and ci.has_address_components(doc):
        # Manual edit of an address is a free-form address: components are cleared.
        for field in ci.ADDRESS_FIELDS:
            _set(doc, field, "")
        _set(doc, "country", ci.DEFAULT_COUNTRY)
    elif type_ == "phone":
        if ci.has_phone_components(doc):
            return
        _set(doc, "phone_digits", ci.phone_digits(doc))


def read_only_fields(doc) -> set:
    fields = {"line_no", "type"}
    type_ = _get(doc, "type")
    if _has_components(doc, type_):
        fields.add("presentation")
    return fields
