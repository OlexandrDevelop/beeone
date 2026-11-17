# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Pure behavior of the Contact Info row (KNT-036).

Source of truth: docs/контрагенти/контактна-інформація.md, "Форма запису", А1, А2.
"""

import re

import frappe

from hivefirm.counterparties import enums

DEFAULT_COUNTRY = "Україна"
DEFAULT_PHONE_CODE = "+380"

# Only legal_address is restricted; every other kind is allowed for all owners.
KIND_OWNERS = {"legal_address": ("counterparty", "organization")}

_DEFAULT_KINDS = {
    "counterparty": ("work_phone", "email", "legal_address", "other"),
    "contact_person": ("mobile_phone", "email", "other"),
}
_OTHER_KINDS = ("work_phone", "email", "other")

ADDRESS_FIELDS = ("postal_code", "region", "district", "city", "street", "building", "apartment")
PHONE_FIELDS = ("phone_area_code", "phone_number", "phone_extension")


def _get(row, field):
    value = row.get(field) if hasattr(row, "get") else getattr(row, field, None)
    return value if value is not None else ""


def _text(row, field):
    return str(_get(row, field)).strip()


def allowed_kinds(owner_type):
    return [
        kind
        for kind in enums.CONTACT_INFO_KIND_TYPE
        if kind not in KIND_OWNERS or owner_type in KIND_OWNERS[kind]
    ]


def default_kind(owner_type, existing_kinds):
    existing = set(existing_kinds or [])
    sequence = _DEFAULT_KINDS.get(owner_type, _OTHER_KINDS)
    for kind in sequence:
        if kind not in existing:
            return kind
    return sequence[-1]


def next_line_no(owner_type, owner):
    last = frappe.db.sql(
        "select max(line_no) from `tabContact Info` where owner_type = %s and owner = %s",
        (owner_type, owner),
    )[0][0]
    return int(last or 0) + 1


def renumber(owner_type, owner):
    """Close gaps in line_no from 1, keeping the order."""
    names = frappe.get_all(
        "Contact Info",
        filters={"owner_type": owner_type, "owner": owner},
        fields=["name", "line_no"],
        order_by="line_no asc, creation asc",
    )
    for number, item in enumerate(names, start=1):
        if item.line_no != number:
            frappe.db.set_value("Contact Info", item.name, "line_no", number, update_modified=False)


def address_presentation(row):
    parts = []
    for field, prefix in (
        ("postal_code", ""),
        ("country", ""),
        ("region", ""),
        ("district", ""),
        ("city", "м. "),
        ("street", "вул. "),
        ("building", "буд. "),
        ("apartment", "оф. "),
    ):
        value = _text(row, field)
        if not value or (field == "country" and value == DEFAULT_COUNTRY):
            continue
        parts.append(prefix + value)
    return ", ".join(parts)


def _group_number(number):
    digits = re.sub(r"\D", "", number)
    if len(digits) < 7:
        return number
    tail = digits[-7:]
    head = digits[:-7] + "-" if len(digits) > 7 else ""
    return f"{head}{tail[:3]}-{tail[3:5]}-{tail[5:]}"


def phone_presentation(row):
    code = _text(row, "phone_country_code")
    area = _text(row, "phone_area_code")
    number = _group_number(_text(row, "phone_number"))
    extension = _text(row, "phone_extension")
    head = " ".join(part for part in (code, f"({area})" if area else "", number) if part)
    return f"{head}, доб. {extension}" if extension and head else head


def phone_digits(row):
    if _text(row, "type") not in ("", "phone"):
        return ""
    components = "".join(_text(row, f) for f in ("phone_country_code", "phone_area_code", "phone_number"))
    digits = re.sub(r"\D", "", components)
    if digits and (_text(row, "phone_area_code") or _text(row, "phone_number")):
        return digits
    presentation = re.split(r"доб\.", _text(row, "presentation"))[0]
    return re.sub(r"\D", "", presentation)


def has_address_components(row):
    country = _text(row, "country")
    return any(_text(row, f) for f in ADDRESS_FIELDS) or bool(country and country != DEFAULT_COUNTRY)


def has_phone_components(row):
    code = _text(row, "phone_country_code")
    return any(_text(row, f) for f in PHONE_FIELDS) or bool(code and code != DEFAULT_PHONE_CODE)
