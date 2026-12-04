"""Dossier section «Взаєморозрахунки» (KNT-057): debt, advance, net, overdue and last payment per contract on `date_to`.

Sources: balances of «Розрахунки з покупцями» and «Розрахунки з постачальниками» by contract and settlement type;
overdue — algorithm А1 of взаєморозрахунки/звіт-дебіторка-за-термінами.md; last payment — posted money documents.
"""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

import frappe
from frappe.utils import getdate

from beeone_app.counterparties import dossier
from beeone_app.counterparties.dossier_sections._common import column, title

SECTION_ID = "settlements"
CUSTOMER_REGISTER = "Customer Settlements"
SUPPLIER_REGISTER = "Supplier Settlements"
OPENING = "Opening Balance Entry"
OPENING_ROWS = "Opening Balance Customer Settlement"

# money documents and their payment-detail tables (the contract is in the detail row)
MONEY_DOCUMENTS = (
    ("Cash Receipt", "Cash Receipt Payment Detail"),
    ("Bank Receipt", "Bank Receipt Payment Detail"),
    ("Card Payment", "Card Payment Detail"),
    ("Cash Payment", "Cash Payment Detail"),
    ("Bank Payment", "Bank Payment Detail"),
)

AMOUNT_FIELDS = ("s_cust_debt", "s_cust_advance", "s_supp_debt", "s_supp_advance")
ZERO = Decimal(0)


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value) -> float:
    return float(round(value, 2))


def _accounting_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency")


def _register_filters(register, filters, date_to):
    conditions = [
        [register, "counterparty", "=", filters.get("counterparty")],
        [register, "posting_date", "<=", date_to],
    ]
    for field in ("organization", "contract"):
        if filters.get(field):
            conditions.append([register, field, "=", filters[field]])
    return conditions


def _balances(register, filters, date_to, amount_field):
    """{(organization, contract): {"debt": x, "advance": y}} on `date_to`."""
    rows = frappe.get_list(
        register,
        filters=_register_filters(register, filters, date_to),
        fields=["organization", "contract", "settlement_type", {"SUM": amount_field, "as": "total"}],
        group_by="organization, contract, settlement_type",
        limit_page_length=0,
    )
    result = defaultdict(lambda: {"debt": ZERO, "advance": ZERO})
    for row in rows:
        key = (row.get("organization"), row.get("contract"))
        if row.get("settlement_type") == "advance":
            result[key]["advance"] += abs(_d(row.get("total")))  # an advance is shown as a positive amount
        else:
            result[key]["debt"] += _d(row.get("total"))
    return result


def _opening_due_dates(registrars):
    """{(registrar, contract, settlement_document): payment_due_date} of the opening-balance debt rows."""
    if not registrars:
        return {}
    rows = frappe.get_all(
        OPENING_ROWS,
        filters={"parent": ["in", list(registrars)], "settlement_type": "debt"},
        fields=["parent", "contract", "settlement_document", "payment_due_date"],
    )
    return {(r.parent, r.contract, r.settlement_document or None): r.payment_due_date for r in rows if r.payment_due_date}


def _overdue_by_contract(filters, date_to, amount_field, terms):
    """{(organization, contract): overdue part of the customer debt} by the registers rows (А1)."""
    rows = frappe.get_list(
        CUSTOMER_REGISTER,
        filters=_register_filters(CUSTOMER_REGISTER, filters, date_to) + [[CUSTOMER_REGISTER, "settlement_type", "=", "debt"]],
        fields=[
            "organization",
            "contract",
            "settlement_document_type",
            "settlement_document",
            "registrar_type",
            "registrar",
            "direction",
            "posting_date",
            amount_field,
        ],
        order_by="posting_date asc, posting_time asc, creation asc",
        limit_page_length=0,
    )
    opening = _opening_due_dates({r.registrar for r in rows if r.get("registrar_type") == OPENING})
    result = defaultdict(lambda: ZERO)
    per_contract = defaultdict(list)
    for row in rows:
        per_contract[(row.get("organization"), row.get("contract"))].append(row)

    for key, items in per_contract.items():
        contract = key[1]
        mode, term = terms.get(contract, ("by_contract", 0))

        def due_of(row):
            if row.get("registrar_type") == OPENING:
                found = opening.get((row.registrar, contract, row.get("settlement_document") or None))
                if not found:
                    found = opening.get((row.registrar, contract, None))
                if found:
                    return getdate(found)
            return getdate(row.posting_date) + timedelta(days=term)

        if mode == "by_documents":
            documents = {}
            for row in items:
                doc_key = (row.get("settlement_document_type"), row.get("settlement_document"))
                entry = documents.setdefault(doc_key, {"balance": ZERO, "due": None})
                entry["balance"] += _d(row.get(amount_field))
                if _d(row.get(amount_field)) > 0:
                    due = due_of(row)
                    entry["due"] = due if entry["due"] is None else min(entry["due"], due)
            for entry in documents.values():
                if entry["balance"] > 0 and entry["due"] and entry["due"] < date_to:
                    result[key] += entry["balance"]
        else:
            balance = sum((_d(r.get(amount_field)) for r in items), ZERO)
            if balance <= 0:
                continue
            # FIFO: repayments cover the oldest receipts, so what is left is the newest receipts up to the balance
            left = balance
            for row in reversed(items):
                amount = _d(row.get(amount_field))
                if amount <= 0 or left <= 0:
                    continue
                part = min(amount, left)
                left -= part
                if due_of(row) < date_to:
                    result[key] += part
    return result


def _contract_terms(contracts):
    """{contract: (settlement_mode, payment_term_days)}"""
    if not contracts:
        return {}
    rows = frappe.get_all(
        "Counterparty Contract",
        filters={"name": ["in", list(contracts)]},
        fields=["name", "settlement_mode", "payment_term_days"],
    )
    return {r.name: (r.settlement_mode or "by_contract", int(r.payment_term_days or 0)) for r in rows}


def _contract_currencies(contracts):
    if not contracts:
        return {}
    rows = frappe.get_all(
        "Counterparty Contract", filters={"name": ["in", list(contracts)]}, fields=["name", "settlement_currency"]
    )
    return {r.name: r.settlement_currency for r in rows}


def _last_payments(filters, date_to):
    """{contract: date of the last posted money document of the counterparty by the contract}"""
    result = {}
    for parent, child in MONEY_DOCUMENTS:
        conditions = {"docstatus": 1, "counterparty": filters.get("counterparty"), "posting_date": ["<=", date_to]}
        if filters.get("organization"):
            conditions["organization"] = filters["organization"]
        documents = frappe.get_list(parent, filters=conditions, fields=["name", "posting_date"], limit_page_length=0)
        dates = {d.name: d.posting_date for d in documents}
        if not dates:
            continue
        details = frappe.get_all(
            child,
            filters={"parent": ["in", list(dates)], "parenttype": parent},
            fields=["parent", "contract"],
        )
        for detail in details:
            if not detail.contract:
                continue
            moment = getdate(dates[detail.parent])
            if detail.contract not in result or moment > result[detail.contract]:
                result[detail.contract] = moment
    return result


def _columns():
    return [
        column("s_contract", "Договір", "Link"),
        column("s_currency", "Валюта"),
        column("s_cust_debt", "Борг покупця", "Currency", total="sum"),
        column("s_cust_advance", "Аванс покупця", "Currency", total="sum"),
        column("s_supp_debt", "Борг перед постачальником", "Currency", total="sum"),
        column("s_supp_advance", "Аванс постачальнику", "Currency", total="sum"),
        column("s_they_owe", "Нам винні", "Currency", total="sum"),
        column("s_we_owe", "Ми винні", "Currency", total="sum"),
        column("s_net", "Сальдо", "Currency", total="sum"),
        column("s_overdue", "Прострочено", "Currency", total="sum"),
        column("s_last_payment", "Остання оплата", "Date", total="max"),
    ]


def build(filters):
    counterparty = filters.get("counterparty")
    date_to = getdate(filters.get("date_to")) if filters.get("date_to") else getdate()
    contract_mode = filters.get("currency_mode") == "contract"
    amount_field = "amount_currency" if contract_mode else "amount"

    customer = _balances(CUSTOMER_REGISTER, filters, date_to, amount_field)
    supplier = _balances(SUPPLIER_REGISTER, filters, date_to, amount_field)
    keys = sorted(set(customer) | set(supplier), key=lambda k: (str(k[0] or ""), str(k[1] or "")))
    contracts = {key[1] for key in keys if key[1]}
    terms = _contract_terms(contracts)
    currencies = _contract_currencies(contracts)
    accounting = _accounting_currency()
    overdue = _overdue_by_contract(filters, date_to, amount_field, terms)
    last_payments = _last_payments(filters, date_to)

    rows = []
    for key in keys:
        organization, contract = key
        cust = customer.get(key, {"debt": ZERO, "advance": ZERO})
        supp = supplier.get(key, {"debt": ZERO, "advance": ZERO})
        they_owe = cust["debt"] + supp["advance"]
        we_owe = supp["debt"] + cust["advance"]
        net = they_owe - we_owe
        overdue_sum = overdue.get(key, ZERO)
        if not any((cust["debt"], cust["advance"], supp["debt"], supp["advance"], overdue_sum)):
            continue
        rows.append(
            {
                "s_org": organization,
                "s_org_title": title("Organization", organization),
                "s_contract": contract,
                "s_contract_title": title("Counterparty Contract", contract),
                "s_currency": (currencies.get(contract) or accounting) if contract_mode else accounting,
                "s_cust_debt": _money(cust["debt"]),
                "s_cust_advance": _money(cust["advance"]),
                "s_supp_debt": _money(supp["debt"]),
                "s_supp_advance": _money(supp["advance"]),
                "s_they_owe": _money(they_owe),
                "s_we_owe": _money(we_owe),
                "s_net": _money(net),
                "s_overdue": _money(overdue_sum),
                "s_last_payment": last_payments.get(contract),
                "style": "red" if net < 0 or overdue_sum > 0 else "",
            }
        )

    totals = {}
    mixed = contract_mode and len({row["s_currency"] for row in rows}) > 1
    if rows and not mixed:
        for field in (*AMOUNT_FIELDS, "s_they_owe", "s_we_owe", "s_net", "s_overdue"):
            totals[field] = _money(sum((_d(row[field]) for row in rows), ZERO))
        totals["s_currency"] = rows[0]["s_currency"] if contract_mode else accounting
        dates = [row["s_last_payment"] for row in rows if row["s_last_payment"]]
        totals["s_last_payment"] = max(dates) if dates else None
        if totals["s_net"] < 0 or totals["s_overdue"] > 0:
            totals["style"] = "red"
    elif rows:
        dates = [row["s_last_payment"] for row in rows if row["s_last_payment"]]
        totals["s_last_payment"] = max(dates) if dates else None  # no amounts: the currencies differ

    return {
        "id": SECTION_ID,
        "title": dossier.SECTION_TITLES[SECTION_ID],
        "columns": _columns(),
        "rows": rows,
        "totals": totals,
        "group_by": None if filters.get("organization") else "s_org",
    }


dossier.SECTION_BUILDERS[SECTION_ID] = build
