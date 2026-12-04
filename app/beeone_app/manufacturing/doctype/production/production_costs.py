# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Production: totals and the cost of the output (docs/виробництво/виробництво.md, «Підсумки документа», А5).

Assembly: `materials.amount` = cost of the write-off (average of the balance before the document), `materials_cost` = Σ,
`labour_cost` by `labour_source`, `total_cost` = `materials_cost` + `labour_cost`, `products.amount` = `total_cost` by
`cost_share`, the last kopeck goes to the last row. Disassembly: `total_cost` = cost of the disassembled item + `labour_cost`
and is split between the components (`materials`) by their `cost_share`.
"""

from decimal import Decimal

from beeone_app.manufacturing.doctype.production import production_movements as movements

_dec = movements._dec
_money = movements._money


def _split(total: Decimal, rows) -> None:
    """Amounts of `rows` by `cost_share` of `total`; the last row takes the rounding rest."""
    rows = [row for row in rows if row.get("item")]
    given = Decimal(0)
    for number, row in enumerate(rows, start=1):
        if number == len(rows):
            amount = total - given
        else:
            amount = _dec(_money(total * _dec(row.get("cost_share")) / movements.HUNDRED))
        row.amount = _money(amount)
        given += _dec(row.amount)


def _labour(doc) -> Decimal:
    if doc.get("labour_source") == "wip":
        return sum(movements._released_wip(doc).values(), Decimal(0))
    return sum((_dec(row.get("amount")) for row in doc.get("operations") or []), Decimal(0))


def calculate(doc) -> None:
    labour = _labour(doc)
    doc.labour_cost = _money(labour)
    costs = movements.expense_costs(doc)
    if movements._assembly(doc):
        for number, row in enumerate(doc.get("materials") or [], start=1):
            row.amount = _money(costs.get(number, Decimal(0)))
        materials = sum(costs.values(), Decimal(0))
        doc.materials_cost = _money(materials)
        doc.total_cost = _money(_dec(doc.materials_cost) + labour)
        _split(_dec(doc.total_cost), doc.get("products") or [])
    else:
        materials = sum(costs.values(), Decimal(0))
        doc.materials_cost = _money(materials)
        doc.total_cost = _money(_dec(doc.materials_cost) + labour)
        _split(_dec(doc.total_cost), doc.get("materials") or [])
