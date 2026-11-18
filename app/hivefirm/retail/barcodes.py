# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Barcode parsing for the POS Receipt (ROZ-072, А1).

Source of truth: docs/роздріб/чек.md, А1; docs/номенклатура/штрихкоди.md.
A weighed barcode is EAN-13 with the prefix 20–29: 7 digits identify the item (prefix + 5 digits of the code),
5 digits are the weight in grams, the last digit is the EAN-13 check digit.
"""

from decimal import Decimal

import frappe

NOT_FOUND = "Штрихкод {0} не знайдено"
WEIGHT_PREFIXES = tuple(str(n) for n in range(20, 30))
FIELDS = ["item", "item_variant", "uom", "batch"]


def _not_found(code):
    frappe.throw(NOT_FOUND.format(code))


def ean13_check_digit(first12):
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(first12))
    return (10 - total % 10) % 10


def is_weight_barcode(code):
    return len(code) == 13 and code.isdigit() and code.startswith(WEIGHT_PREFIXES)


def _find(code):
    return frappe.db.get_value("Item Barcode", {"barcode": code}, FIELDS, as_dict=True)


def parse_barcode(code):
    """{item, item_variant, uom, batch, qty, weighed} of a scanned code; throws «Штрихкод {к} не знайдено» when it is unknown."""
    code = (str(code) if code is not None else "").strip()
    found = _find(code) if code else None
    qty = Decimal(1)
    weighed = False
    if not found and is_weight_barcode(code):
        if ean13_check_digit(code[:12]) != int(code[12]):
            _not_found(code)
        found = _find(code[:7])
        qty = Decimal(int(code[7:12])) / Decimal(1000)
        weighed = True
    if not found:
        _not_found(code)
    return {
        "item": found.item,
        "item_variant": found.item_variant,
        "uom": found.uom,
        "batch": found.batch,
        "qty": qty,
        "weighed": weighed,
    }
