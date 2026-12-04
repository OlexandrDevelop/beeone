"""Dossier section «Закупівлі» (KNT-058): turnovers of the Purchases Register by period and the ten largest items."""

from decimal import Decimal

from beeone_app.counterparties import dossier
from beeone_app.counterparties.dossier_sections._common import column
from beeone_app.counterparties.dossier_sections.sales import _d, _money, top_items, turnovers_by_period

SECTION_ID = "purchases"
REGISTER = "Purchases Register"
GROUPING_KEY = "purchases_grouping"
ZERO = Decimal(0)


def build(filters):
    grouping = dossier.grouping_of(filters, GROUPING_KEY)
    periods = turnovers_by_period(REGISTER, filters, grouping, ("amount", "vat_amount"))

    rows = [
        {"pu_period": period, "pu_amount": _money(values["amount"]), "pu_vat": _money(values["vat_amount"])}
        for period, values in sorted(periods.items())
    ]
    totals = {}
    if rows:
        totals = {
            "pu_amount": _money(sum((_d(r["pu_amount"]) for r in rows), ZERO)),
            "pu_vat": _money(sum((_d(r["pu_vat"]) for r in rows), ZERO)),
        }

    return {
        "id": SECTION_ID,
        "title": dossier.SECTION_TITLES[SECTION_ID],
        "columns": [
            column("pu_period", "Період"),
            column("pu_amount", "Сума закупівель", "Currency", total="sum"),
            column("pu_vat", "ПДВ", "Currency", total="sum"),
        ],
        "rows": rows,
        "totals": totals,
        "grouping": grouping,
        "subtable": top_items(REGISTER, filters, "pu"),
    }


dossier.SECTION_BUILDERS[SECTION_ID] = build
