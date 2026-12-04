# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Initial UOM data and predefined units according to DK 011-96."""

from typing import Any

import frappe

# DK 011-96 Initial units:
# шт — 796, пара — 715, комплект — 839, упаковка — 778
# кг — 166, г — 163, т — 168
# м — 006, см — 004, мм — 003, км — 008, м² — 055, м³ — 113
# л — 112
# год — 356, хв — 355, доба — 359
INITIAL_UNITS: list[dict[str, Any]] = [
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


PREDEFINED_IDS = {"штука": "piece", "година": "hour"}


def ensure_predefined() -> None:
    """Seed once, adopting unambiguous legacy rows without changing user data.

    Resolve all conflicts before writing. Existing links and document names are
    preserved; ambiguous legacy identities require an operator decision.
    """
    from beeone_app.products.platform import ensure_uom_catalog

    plans = []
    for item in INITIAL_UNITS:
        identifier = PREDEFINED_IDS.get(item["uom_name"])
        marked = (
            frappe.get_all("UOM", filters={"predefined_id": identifier}, pluck="name")
            if identifier
            else []
        )
        if len(marked) > 1:
            raise RuntimeError(f"Multiple UOM records have predefined ID {identifier}")
        if marked:
            continue
        candidates = set()
        for field in ("name", "uom_name", "symbol", "code"):
            value = item["uom_name"] if field == "name" else item[field]
            candidates.update(
                frappe.get_all("UOM", filters={field: value}, pluck="name")
            )
        if len(candidates) > 1:
            raise RuntimeError(f"Conflicting existing UOM records for {item['symbol']}")
        if candidates:
            name = candidates.pop()
            current = frappe.db.get_value(
                "UOM", name, ["predefined_id", "disabled"], as_dict=True
            )
            if identifier and (current.predefined_id or current.disabled):
                raise RuntimeError(
                    f"Cannot assign predefined ID {identifier} to UOM {name}"
                )
            # A code alone is not sufficient evidence of a legacy unit's identity.
            if (
                not frappe.db.exists("UOM", {"name": name, "symbol": item["symbol"]})
                and not frappe.db.exists(
                    "UOM", {"name": name, "uom_name": item["uom_name"]}
                )
                and name != item["uom_name"]
            ):
                raise RuntimeError(f"UOM code conflict for {item['symbol']}: {name}")
            if identifier:
                plans.append((name, identifier, None))
        else:
            plans.append((None, identifier, item))

    ensure_uom_catalog()
    for name, identifier, item in plans:
        if name:
            frappe.db.set_value(
                "UOM", name, "predefined_id", identifier, update_modified=False
            )
        else:
            frappe.get_doc(
                {
                    "doctype": "UOM",
                    **item,
                    "predefined_id": identifier,
                }
            ).insert(ignore_permissions=True)


def _predefined_name(identifier: str) -> str:
    name = frappe.db.get_value("UOM", {"predefined_id": identifier}, "name")
    if not name:
        ensure_predefined()
        name = frappe.db.get_value("UOM", {"predefined_id": identifier}, "name")
    if not name:
        raise RuntimeError(f"Missing predefined UOM {identifier}")
    return str(name)


def piece() -> str:
    """Return the persistent predefined piece record, even after user edits."""
    return _predefined_name("piece")


def hour() -> str:
    """Return the persistent predefined hour record, even after user edits."""
    return _predefined_name("hour")
