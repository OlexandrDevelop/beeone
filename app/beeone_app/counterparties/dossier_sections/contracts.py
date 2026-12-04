"""Dossier section «Договори» (KNT-056): main contract first, then by contract_date descending."""

import frappe
from frappe.utils import getdate

from beeone_app.counterparties import dossier, enums
from beeone_app.counterparties.dossier_sections._common import column, title

SECTION_ID = "contracts"


def build(filters):
    counterparty = filters.get("counterparty")
    conditions = {"counterparty": counterparty}
    if filters.get("organization"):
        conditions["organization"] = filters["organization"]
    contracts = frappe.get_all(
        "Counterparty Contract",
        filters=conditions,
        fields=[
            "name",
            "contract_name",
            "organization",
            "contract_kind",
            "settlement_currency",
            "valid_until",
            "contract_date",
            "deletion_mark",
        ],
        order_by="contract_date desc, creation desc",
    )
    main = frappe.db.get_value("Counterparty", counterparty, "main_contract")
    contracts.sort(key=lambda row: row.name != main)  # stable: the date order is kept within the groups

    as_of = getdate(filters.get("date_to")) if filters.get("date_to") else getdate()
    rows = []
    for contract in contracts:
        expired = bool(contract.valid_until) and getdate(contract.valid_until) < as_of
        rows.append(
            {
                "k_name": contract.name,
                "k_name_title": contract.contract_name,
                "k_org": contract.organization,
                "k_org_title": title("Organization", contract.organization),
                "k_kind": enums.label("contract_kind", contract.contract_kind) if contract.contract_kind else "",
                "k_currency": contract.settlement_currency,
                "k_valid_until": contract.valid_until,
                "k_is_main": contract.name == main,
                "row_class": "muted" if expired or contract.deletion_mark else "",
            }
        )
    dates = [row["k_valid_until"] for row in rows if row["k_valid_until"]]
    return {
        "id": SECTION_ID,
        "title": dossier.SECTION_TITLES[SECTION_ID],
        "columns": [
            column("k_name", "Договір", "Link"),
            column("k_org", "Організація", "Link"),
            column("k_kind", "Вид"),
            column("k_currency", "Валюта"),
            column("k_valid_until", "Дійсний до", "Date", total="min"),
            column("k_is_main", "Основний", "Check"),
        ],
        "rows": rows,
        "totals": {"k_valid_until": min(dates) if dates else None},
    }


dossier.SECTION_BUILDERS[SECTION_ID] = build
