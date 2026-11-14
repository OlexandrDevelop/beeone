# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Фабрики тестових даних для підсистеми «компанія»."""

import builtins
import string
from typing import Optional

import frappe

from hivefirm.tests.factories import make_tag
from hivefirm.company.enums import ENUMS


def make_enum_value(name: str, value: Optional[str] = None) -> str:
    """Повертає ідентифікатор значення для переліку підсистеми компанія.

    Якщо value не вказано, повертає перше значення переліку.
    Якщо value вказано, перевіряє його належність переліку і повертає його.
    Якщо name не існує в ENUMS, викликає KeyError.
    Якщо value вказано, але відсутнє в переліку, викликає ValueError.
    """
    if name not in ENUMS:
        raise KeyError(f"Unknown enum '{name}'")

    valid_ids = [ident for ident, _ in ENUMS[name]]
    if value is None:
        return valid_ids[0]

    if value not in valid_ids:
        raise ValueError(f"Invalid value '{value}' for enum '{name}'. Valid values: {valid_ids}")

    return value


def _currency_code_from_tag(tag: str) -> str:
    """Convert a unique random tag into a three-letter uppercase identifier."""
    letters = []
    for char in tag.upper():
        if char.isdigit():
            letters.append(chr(ord("A") + int(char)))
        else:
            letters.append(char)
    return "".join(letters)[-3:].rjust(3, "A")


def make_currency(code: Optional[str] = None, **values):
    """Create a Currency using unique, valid defaults and return the saved doc."""
    if code:
        code = code.upper()
        existing = frappe.db.exists("Currency", code)
        if existing:
            doc = frappe.get_doc("Currency", code)
            while True:
                tag = make_tag(6)
                title = f"Currency {tag}"
                if not frappe.db.exists("Currency", {"title": title}):
                    break
            while True:
                numeric_code = make_tag(3, alphabet=string.digits)
                if not frappe.db.exists("Currency", {"numeric_code": numeric_code}):
                    break
            defaults = {
                "currency_name": code,
                "numeric_code": numeric_code,
                "title": title,
                "rate_method": "manual",
                "fraction_digits": 2,
                "words_main_forms": "одиниця, одиниці, одиниць",
                "words_main_gender": "feminine",
                "words_fraction_forms": "соту, соті, сотих",
                "words_fraction_gender": "feminine",
                "deletion_mark": 0,
            }
            defaults.update(values)
            for fieldname, value in defaults.items():
                if fieldname in values or not doc.get(fieldname):
                    doc.set(fieldname, value)
            doc.save(ignore_permissions=True)
            return doc

    while True:
        tag = make_tag(6)
        currency_code = code or _currency_code_from_tag(tag)
        numeric_code = make_tag(3, alphabet=string.digits)
        title = f"Currency {tag}"
        code_exists = not code and frappe.db.exists("Currency", currency_code)
        numeric_exists = frappe.db.exists("Currency", {"numeric_code": numeric_code})
        title_exists = frappe.db.exists("Currency", {"title": title})
        if not code_exists and not numeric_exists and not title_exists:
            break

    defaults = {
        "doctype": "Currency",
        "name": currency_code,
        "currency_name": currency_code,
        "numeric_code": numeric_code,
        "title": title,
        "rate_method": "manual",
        "fraction_digits": 2,
        "words_main_forms": "одиниця, одиниці, одиниць",
        "words_main_gender": "feminine",
        "words_fraction_forms": "соту, соті, сотих",
        "words_fraction_gender": "feminine",
        "deletion_mark": 0,
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    if not frappe.has_permission("Currency", "create"):
        raise builtins.PermissionError("Not permitted to create Currency")
    doc.insert(ignore_permissions=True)
    return doc


def make_economic_activity(code: Optional[str] = None, **values):
    """Створює елемент або групу КВЕД (Economic Activity) і повертає збережений документ."""
    if not frappe.has_permission("Economic Activity", "create"):
        raise builtins.PermissionError("Not permitted to create Economic Activity")

    is_group = values.get("is_group", 0)
    parent_req = values.pop("parent", False)

    parent_kved = values.get("parent_kved")
    if parent_req and not parent_kved:
        parent_group = make_economic_activity(is_group=1)
        parent_kved = parent_group.name

    if code is None:
        while True:
            tag = make_tag(4, alphabet=string.digits)
            if is_group:
                # NN.N format for groups
                cand = f"{tag[:2]}.{tag[2]}"
            else:
                # NN.NN format for classes
                cand = f"{tag[:2]}.{tag[2:]}"
            if not frappe.db.exists("Economic Activity", cand):
                code = cand
                break

    defaults = {
        "doctype": "Economic Activity",
        "code": code,
        "title": values.get("title") or f"Economic Activity {code}",
        "is_group": is_group,
        "is_active": values.get("is_active", 1),
        "deletion_mark": values.get("deletion_mark", 0),
    }
    if parent_kved:
        defaults["parent_kved"] = parent_kved

    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_additional_attribute_kind(code: Optional[str] = None, **values):
    """Створює вид додаткового реквізиту (Additional Attribute Kind) і повертає збережений документ."""
    if not frappe.has_permission("Additional Attribute Kind", "create"):
        raise builtins.PermissionError("Not permitted to create Additional Attribute Kind")

    try:
        from hivefirm.company.doctype.additional_attribute_kind.additional_attribute_kind import (
            ensure_characteristic_chart,
        )

        ensure_characteristic_chart()
    except Exception:
        pass

    defaults = {
        "doctype": "Additional Attribute Kind",
        "scope": "item",
        "title": values.get("title") or f"Attribute {make_tag(6)}",
        "value_types": [{"value_type": "Data"}],
    }
    if code:
        defaults["code"] = code
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc

