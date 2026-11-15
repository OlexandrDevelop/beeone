# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Initial UOM data and predefined units according to DK 011-96."""

from typing import Any, Dict, List
import frappe

# DK 011-96 Initial units:
# шт — 796, пара — 715, комплект — 839, упаковка — 778
# кг — 166, г — 163, т — 168
# м — 006, см — 004, мм — 003, км — 008, м² — 055, м³ — 113
# л — 112
# год — 356, хв — 355, доба — 359
INITIAL_UNITS: List[Dict[str, Any]] = [
    {
        "uom_name": "штука",
        "symbol": "шт",
        "code": "796",
        "is_integer": 1,
        "intl_symbol": "PCE",
    },
    {
        "uom_name": "пара",
        "symbol": "пара",
        "code": "715",
        "is_integer": 1,
        "intl_symbol": None,
    },
    {
        "uom_name": "комплект",
        "symbol": "комплект",
        "code": "839",
        "is_integer": 1,
        "intl_symbol": None,
    },
    {
        "uom_name": "упаковка",
        "symbol": "упаковка",
        "code": "778",
        "is_integer": 1,
        "intl_symbol": None,
    },
    {
        "uom_name": "кілограм",
        "symbol": "кг",
        "code": "166",
        "is_integer": 0,
        "intl_symbol": "KGM",
    },
    {
        "uom_name": "грам",
        "symbol": "г",
        "code": "163",
        "is_integer": 0,
        "intl_symbol": None,
    },
    {
        "uom_name": "тонна",
        "symbol": "т",
        "code": "168",
        "is_integer": 0,
        "intl_symbol": None,
    },
    {
        "uom_name": "метр",
        "symbol": "м",
        "code": "006",
        "is_integer": 0,
        "intl_symbol": "MTR",
    },
    {
        "uom_name": "сантиметр",
        "symbol": "см",
        "code": "004",
        "is_integer": 0,
        "intl_symbol": None,
    },
    {
        "uom_name": "міліметр",
        "symbol": "мм",
        "code": "003",
        "is_integer": 0,
        "intl_symbol": None,
    },
    {
        "uom_name": "кілометр",
        "symbol": "км",
        "code": "008",
        "is_integer": 0,
        "intl_symbol": None,
    },
    {
        "uom_name": "квадратний метр",
        "symbol": "м²",
        "code": "055",
        "is_integer": 0,
        "intl_symbol": None,
    },
    {
        "uom_name": "кубічний метр",
        "symbol": "м³",
        "code": "113",
        "is_integer": 0,
        "intl_symbol": None,
    },
    {
        "uom_name": "літр",
        "symbol": "л",
        "code": "112",
        "is_integer": 0,
        "intl_symbol": "LTR",
    },
    {
        "uom_name": "година",
        "symbol": "год",
        "code": "356",
        "is_integer": 0,
        "intl_symbol": "HUR",
    },
    {
        "uom_name": "хвилина",
        "symbol": "хв",
        "code": "355",
        "is_integer": 0,
        "intl_symbol": None,
    },
    {
        "uom_name": "доба",
        "symbol": "доба",
        "code": "359",
        "is_integer": 0,
        "intl_symbol": None,
    },
]


def ensure_predefined() -> None:
    """Create initial and predefined UOM catalog records if they do not exist.

    Idempotent: does not duplicate or overwrite existing records.
    """
    for item in INITIAL_UNITS:
        uom_name = item["uom_name"]
        symbol = item["symbol"]

        if frappe.db.exists("UOM", uom_name):
            continue

        if frappe.db.exists("UOM", {"symbol": symbol}):
            continue

        doc_data = {
            "doctype": "UOM",
            "uom_name": uom_name,
            "symbol": symbol,
            "code": item["code"],
            "is_integer": item["is_integer"],
        }
        if item.get("intl_symbol"):
            doc_data["intl_symbol"] = item["intl_symbol"]

        doc = frappe.get_doc(doc_data)
        doc.insert(ignore_permissions=True)


def piece() -> str:
    """Return the name of the predefined 'piece' ('шт') UOM."""
    name = (
        frappe.db.get_value("UOM", {"symbol": "шт"}, "name")
        or frappe.db.get_value("UOM", {"uom_name": "штука"}, "name")
    )
    if not name:
        ensure_predefined()
        name = (
            frappe.db.get_value("UOM", {"symbol": "шт"}, "name")
            or frappe.db.get_value("UOM", {"uom_name": "штука"}, "name")
            or "штука"
        )
    return str(name)


def hour() -> str:
    """Return the name of the predefined 'hour' ('год') UOM."""
    name = (
        frappe.db.get_value("UOM", {"symbol": "год"}, "name")
        or frappe.db.get_value("UOM", {"uom_name": "година"}, "name")
    )
    if not name:
        ensure_predefined()
        name = (
            frappe.db.get_value("UOM", {"symbol": "год"}, "name")
            or frappe.db.get_value("UOM", {"uom_name": "година"}, "name")
            or "година"
        )
    return str(name)


after_migrate = ensure_predefined
after_install = ensure_predefined
