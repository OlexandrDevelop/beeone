"""Dossier section «Оплати» (KNT-059): posted money documents of the counterparty in the period, newest first.

Receipts: Cash Receipt, Bank Receipt, Card Payment; expenses: Cash Payment, Bank Payment. The amount is the
`document_amount` in the currency of the document (no conversion); the contract is that of the first detail row.
"""

from decimal import Decimal

import frappe
from frappe.utils import getdate

from beeone_app.counterparties import dossier
from beeone_app.counterparties.dossier_sections._common import column, title
from beeone_app.counterparties.dossier_sections.settlements import MONEY_DOCUMENTS

SECTION_ID = "payments"
RECEIPT_DOCUMENTS = ("Cash Receipt", "Bank Receipt", "Card Payment")
DIRECTION_LABELS = {"receipt": "Надходження", "expense": "Видаток"}
ZERO = Decimal(0)


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value) -> float:
    return float(round(value, 2))


def _rows(filters, date_from, date_to):
    rows = []
    for parent, child in MONEY_DOCUMENTS:
        conditions = {
            "docstatus": 1,
            "counterparty": filters.get("counterparty"),
            "posting_date": ["between", [date_from, date_to]],
        }
        if filters.get("organization"):
            conditions["organization"] = filters["organization"]
        documents = frappe.get_list(
            parent,
            filters=conditions,
            fields=["name", "posting_date", "posting_time", "currency", "document_amount"],
            limit_page_length=0,
        )
        if not documents:
            continue
        details = frappe.get_all(
            child,
            filters={"parent": ["in", [d.name for d in documents]], "parenttype": parent},
            fields=["parent", "contract", "idx"],
            order_by="idx asc",
        )
        contracts = {}
        for detail in details:
            contracts.setdefault(detail.parent, []).append(detail.contract)
        for doc in documents:
            doc_contracts = contracts.get(doc.name, [])
            if filters.get("contract") and filters["contract"] not in doc_contracts:
                continue
            contract = doc_contracts[0] if doc_contracts else None
            rows.append(
                {
                    "p_date": doc.posting_date,
                    "p_doc": doc.name,
                    "p_doctype": parent,
                    "p_direction": DIRECTION_LABELS["receipt" if parent in RECEIPT_DOCUMENTS else "expense"],
                    "p_contract": contract,
                    "p_contract_title": title("Counterparty Contract", contract),
                    "p_amount": _money(_d(doc.document_amount)),
                    "p_currency": doc.currency,
                    "_time": str(doc.posting_time or ""),
                }
            )
    rows.sort(key=lambda r: (getdate(r["p_date"]), r["_time"], r["p_doc"]), reverse=True)
    for row in rows:
        row.pop("_time")
    return rows


def build(filters):
    date_from = getdate(filters.get("date_from")) if filters.get("date_from") else getdate("1900-01-01")
    date_to = getdate(filters.get("date_to")) if filters.get("date_to") else getdate()
    rows = _rows(filters, date_from, date_to)

    totals = {}
    if rows:
        for key, label in DIRECTION_LABELS.items():
            amounts = [_d(r["p_amount"]) for r in rows if r["p_direction"] == label]
            totals[key] = _money(sum(amounts, ZERO))  # per direction, never mixed
        currencies = {r["p_currency"] for r in rows}
        totals["p_currency"] = currencies.pop() if len(currencies) == 1 else None

    return {
        "id": SECTION_ID,
        "title": dossier.SECTION_TITLES[SECTION_ID],
        "columns": [
            column("p_date", "Дата", "Date"),
            column("p_doc", "Документ", "Link"),
            column("p_direction", "Напрям"),
            column("p_contract", "Договір", "Link"),
            column("p_amount", "Сума", "Currency", total="sum"),
            column("p_currency", "Валюта"),
        ],
        "rows": rows,
        "totals": totals,
        "totals_by": "p_direction",
    }


dossier.SECTION_BUILDERS[SECTION_ID] = build
