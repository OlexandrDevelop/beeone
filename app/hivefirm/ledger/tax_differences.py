# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-252: registry of tax difference kinds (docs/бухоблік/звіт-податкові-різниці.md › Види різниць).

A kind has the PKU article and three functions over (organization, date_from, date_to): `book_amount`, `tax_amount`
and `adjustment(book, tax)` (+ increases, − decreases the financial result). `components` lists the rows under the
kind (asset, provision, counterparty). The amounts are calculated by the following tasks of the report; until then
every kind returns zero amounts and no components.
"""

from frappe.utils import flt


def _zero(organization, date_from, date_to):
    return 0.0


def _no_components(organization, date_from, date_to):
    return []


def _book_minus_tax(book, tax):
    return flt(book - tax, 2)


def _minus_tax(book, tax):
    return flt(-tax, 2)


def _manual(book, tax):
    return 0.0


TAX_DIFFERENCE_KINDS = [
    {
        "kind": "Амортизація необоротних активів",
        "article": "ст. 138.1, 138.2",
        "book_amount": _zero,
        "tax_amount": _zero,
        "adjustment": _book_minus_tax,
        "components": _no_components,
    },
    {
        "kind": "Резерви і забезпечення",
        "article": "ст. 139.1",
        "book_amount": _zero,
        "tax_amount": _zero,
        "adjustment": _book_minus_tax,
        "components": _no_components,
    },
    {
        "kind": "Сумнівні та безнадійні борги",
        "article": "ст. 139.2",
        "book_amount": _zero,
        "tax_amount": _zero,
        "adjustment": _book_minus_tax,
        "components": _no_components,
    },
    {
        "kind": "Збитки минулих років",
        "article": "ст. 140.4.2",
        "book_amount": _zero,
        "tax_amount": _zero,
        "adjustment": _minus_tax,
        "components": _no_components,
    },
    {
        "kind": "Трансфертне ціноутворення, платежі нерезидентам, у юрисдикції з низьким рівнем оподаткування",
        "article": "ст. 39, 140.5.4, 140.5.7",
        "book_amount": _zero,
        "tax_amount": _zero,
        "adjustment": _manual,
        "components": _no_components,
    },
]

AMORTIZATION_KIND = TAX_DIFFERENCE_KINDS[0]["kind"]


def kind_rows(organization, date_from, date_to, only_kind=None):
    """Report rows: a row per kind (`indent` 0) followed by its components (`indent` 1)."""
    rows = []
    for entry in TAX_DIFFERENCE_KINDS:
        if only_kind and entry["kind"] != only_kind:
            continue
        book = flt(entry["book_amount"](organization, date_from, date_to), 2)
        tax = flt(entry["tax_amount"](organization, date_from, date_to), 2)
        rows.append(
            {
                "kind": entry["kind"],
                "article": entry["article"],
                "book_amount": book,
                "tax_amount": tax,
                "adjustment": entry["adjustment"](book, tax),
                "indent": 0,
            }
        )
        for part in entry["components"](organization, date_from, date_to):
            rows.append(
                {
                    "kind": part["component"],
                    "article": entry["article"],
                    "book_amount": flt(part.get("book_amount"), 2),
                    "tax_amount": flt(part.get("tax_amount"), 2),
                    "adjustment": entry["adjustment"](flt(part.get("book_amount"), 2), flt(part.get("tax_amount"), 2)),
                    "indent": 1,
                }
            )
    return rows
