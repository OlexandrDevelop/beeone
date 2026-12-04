# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Write-time checks of a Contact Info row set (KNT-037).

Source of truth: docs/контрагенти/контактна-інформація.md, "Форма запису", "Контроль".
Messages are verbatim Ukrainian texts from the document.
"""

import re

import frappe

from beeone_app.counterparties import enums
from beeone_app.counterparties.contact_info import (
    DEFAULT_COUNTRY,
    address_presentation,
    allowed_kinds,
    has_address_components,
    has_phone_components,
    phone_digits,
    phone_presentation,
)
from beeone_app.counterparties.contact_info_meta import OWNER_DOCTYPE

OWNER_GENITIVE = {
    "counterparty": "контрагента",
    "contact_person": "контактної особи",
    "organization": "організації",
    "business_unit": "структурної одиниці",
    "individual": "фізичної особи",
    "lead": "ліда",
}

SINGLE_KINDS = ("legal_address", "actual_address", "postal_address")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
WEB_RE = re.compile(r"^([a-z0-9-]+\.)+[a-z]{2,}(/\S*)?$", re.IGNORECASE)
POSTAL_RE = re.compile(r"^\d{5}$")

MIN_PHONE_DIGITS = 7
MAX_PHONE_DIGITS = 15


def _text(row, field):
    value = row.get(field) if hasattr(row, "get") else getattr(row, field, None)
    return str(value).strip() if value is not None else ""


def _kind_label(kind):
    return enums.label("contact_info_kind", kind)


def _fail(message):
    frappe.throw(message, frappe.ValidationError)


def check_owner(owner_type, owner):
    if owner_type not in OWNER_DOCTYPE:
        _fail("Невідомий тип власника контактної інформації")
    if not owner or not frappe.db.exists(OWNER_DOCTYPE[owner_type], owner):
        _fail("Власник контактної інформації не знайдений")
    if owner_type == "counterparty" and frappe.db.get_value("Counterparty", owner, "is_group"):
        _fail("Для групи контактну інформацію вводити не можна")


def check_kinds(owner_type, rows):
    allowed = allowed_kinds(owner_type)
    seen = set()
    for row in rows:
        kind = _text(row, "kind")
        if kind not in enums.CONTACT_INFO_KIND_TYPE or kind not in allowed:
            label = _kind_label(kind) if kind in enums.CONTACT_INFO_KIND_TYPE else kind
            _fail(f"Вид „{label}“ недоступний для {OWNER_GENITIVE[owner_type]}")
        if kind in SINGLE_KINDS:
            if kind in seen:
                _fail(f"Вид „{_kind_label(kind)}“ може бути лише один")
            seen.add(kind)


def _check_phone_components(row):
    code = _text(row, "phone_country_code")
    if code.startswith("+"):
        code = code[1:]
    parts = (code, _text(row, "phone_area_code"), _text(row, "phone_number"), _text(row, "phone_extension"))
    if any(part and not part.isdigit() for part in parts):
        _fail("Телефон може містити лише цифри")


def _check_row(row, number):
    kind = _text(row, "kind")
    type_ = enums.CONTACT_INFO_KIND_TYPE[kind]
    presentation = _text(row, "presentation")
    if not presentation:
        if type_ == "address" and has_address_components(row):
            presentation = address_presentation(row)
        elif type_ == "phone" and has_phone_components(row):
            presentation = phone_presentation(row)
    if not presentation:
        _fail(f"Не заповнено поле „Подання“ у рядку {number}")

    if type_ == "email":
        if not EMAIL_RE.match(presentation):
            _fail(f"Некоректна адреса електронної пошти „{presentation}“")
    elif type_ == "web":
        if not (re.match(r"^https?://", presentation, re.IGNORECASE) or WEB_RE.match(presentation)):
            _fail("Некоректна веб-адреса")
    elif type_ == "phone":
        _check_phone_components(row)
        digits = _text(row, "phone_digits") or phone_digits(row)
        if not (MIN_PHONE_DIGITS <= len(digits) <= MAX_PHONE_DIGITS and digits.isdigit()):
            _fail(f"Некоректний номер телефону „{digits}“")
    elif type_ == "address":
        postal = _text(row, "postal_code")
        country = _text(row, "country")
        if postal and country in ("", DEFAULT_COUNTRY) and not POSTAL_RE.match(postal):
            _fail("Поштовий індекс має складатися з 5 цифр")


def _duplicate_warnings(owner_type, owner, rows):
    warnings = []
    seen = set()
    for row in rows:
        type_ = enums.CONTACT_INFO_KIND_TYPE[_text(row, "kind")]
        if type_ == "phone":
            digits = _text(row, "phone_digits") or phone_digits(row)
            if not digits:
                continue
            condition, value, template = "phone_digits", digits, "Такий телефон уже вказано в „{0}“"
        elif type_ == "email":
            value = _text(row, "presentation").lower()
            if not value:
                continue
            condition, template = "lower(presentation)", "Такий e-mail уже вказано в „{0}“"
        else:
            continue
        found = frappe.db.sql(
            f"select distinct owner from `tabContact Info` where owner_type = 'counterparty' "
            f"and type = %s and {condition} = %s",
            (type_, value),
        )
        for (other,) in found:
            if owner_type == "counterparty" and other == owner:
                continue
            title = frappe.db.get_value("Counterparty", other, "full_name") or other
            message = template.format(title)
            if message not in seen:
                seen.add(message)
                warnings.append(message)
    return warnings


def check_rows(owner_type, owner, rows):
    """Validate the whole row set of one owner; raise ValidationError on an error.

    Returns the list of non-blocking warnings (duplicate phone/e-mail of another counterparty).
    """
    rows = list(rows or [])
    check_owner(owner_type, owner)
    check_kinds(owner_type, rows)
    for number, row in enumerate(rows, start=1):
        _check_row(row, number)
    return _duplicate_warnings(owner_type, owner, rows)
