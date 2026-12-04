# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Widgets «Гроші», «Нам винні», «Ми винні» of the Manager Dashboard (docs/компанія/монітор-керівника.md, "Віджети",
"Колонки"): `cash_balance`, `receivable_balance`, `receivable_overdue`, `payable_balance`.

Each `compute(params)` returns the widget card: `title`, `value` (the main number), `caption`, `rows` (details) and
the indicators by id, or `{"empty": ...}` when the register has no data. A widget is not returned (`None`) when the
user may not read its register. The amounts are in the accounting currency (the display currency is KOM-181).
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.company.dashboard import params as dashboard_params

CASH_REGISTER = "Cash Balance"
CUSTOMER_REGISTER = "Customer Settlements"
SUPPLIER_REGISTER = "Supplier Settlements"
OVERDUE_COLOR = "orange"


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _empty() -> dict:
    return {"empty": _("Немає даних за період")}


def _caption(on_date) -> str:
    return _("станом на {0}").format(frappe.utils.formatdate(on_date))


def _can_read(register: str) -> bool:
    return bool(frappe.has_permission(register, "read"))


def _cash_rows(organizations: list[str], on_date) -> list[dict]:
    from beeone_app.money import queries

    rows = []
    for organization in organizations:
        for row in queries.cash_balance_at(organization, at=on_date):
            if row["amount"] or row["amount_currency"]:
                rows.append(row)
    return rows


def compute_cash(params: dict) -> dict | None:
    """`cash_balance` = Σ balance of the register «Грошові кошти» at the end of today, each cash desk / account apart."""
    if not _can_read(CASH_REGISTER):
        return None
    on_date = dashboard_params.current_date()
    rows = _cash_rows(dashboard_params.resolve_organizations(params), on_date)
    if not rows:
        return _empty()
    total = sum((row["amount"] for row in rows), Decimal(0))
    details = [
        {
            "organization": row.get("organization"),
            "cash_kind": row.get("cash_kind"),
            "cash_account": row.get("cash_account"),
            "currency": row.get("currency"),
            "amount_currency": row["amount_currency"],
            "amount": row["amount"],
        }
        for row in sorted(rows, key=lambda r: (str(r.get("cash_kind")), str(r.get("cash_account"))))
    ]
    return {
        "id": "cash",
        "title": _("Гроші"),
        "value": total,
        "caption": _caption(on_date),
        "indicators": {"cash_balance": total},
        "rows": details,
    }


def _settlement_groups(register: str, organizations: list[str], on_date) -> list[dict]:
    """Balance of the register by (counterparty, contract, document, type) with the date of the first receipt."""
    rows = frappe.get_list(
        register,
        filters=[
            [register, "organization", "in", organizations or [""]],
            [register, "posting_date", "<=", on_date],
        ],
        fields=[
            "counterparty",
            "contract",
            "settlement_document_type",
            "settlement_document",
            "settlement_type",
            "direction",
            {"SUM": "amount", "as": "amount"},
            {"MIN": "posting_date", "as": "first_date"},
        ],
        group_by="counterparty, contract, settlement_document_type, settlement_document, settlement_type, direction",
        limit_page_length=0,
    )
    groups: dict[tuple, dict] = {}
    for row in rows:
        key = tuple(row.get(f) or None for f in ("counterparty", "contract", "settlement_document_type", "settlement_document"))
        group = groups.setdefault(
            key,
            {"counterparty": key[0], "contract": key[1], "debt": Decimal(0), "advance": Decimal(0), "first_date": None},
        )
        amount = _d(row.get("amount"))
        if row.get("settlement_type") == "advance":
            group["advance"] += amount
        else:
            group["debt"] += amount
            if row.get("direction") == "receipt" and row.get("first_date"):
                first = getdate(row["first_date"])
                group["first_date"] = first if group["first_date"] is None else min(group["first_date"], first)
    return list(groups.values())


def _payment_terms(groups: list[dict]) -> dict[str, int]:
    contracts = list({g["contract"] for g in groups if g["contract"]})
    if not contracts:
        return {}
    rows = frappe.get_all(
        "Counterparty Contract", filters={"name": ["in", contracts]}, fields=["name", "payment_term_days"]
    )
    return {row["name"]: int(row.get("payment_term_days") or 0) for row in rows}


def _split(groups: list[dict], on_date) -> dict:
    """Debt (positive balance of a group), advance (negative debt balance or the advance type) and the overdue part.

    The due date of a debt is the date of its first receipt plus `payment_term_days` of the contract.
    """
    terms = _payment_terms(groups)
    debt = advance = overdue = Decimal(0)
    rows = []
    for group in groups:
        balance, advances = group["debt"], group["advance"]
        group_advance = abs(advances)
        if balance < 0:
            group_advance += -balance
        group_debt = balance if balance > 0 else Decimal(0)
        if not group_debt and not group_advance:
            continue
        group_overdue = Decimal(0)
        if group_debt and group["first_date"]:
            due = group["first_date"] + timedelta(days=terms.get(group["contract"], 0))
            if due < on_date:
                group_overdue = group_debt
        debt += group_debt
        advance += group_advance
        overdue += group_overdue
        rows.append(
            {
                "counterparty": group["counterparty"],
                "contract": group["contract"],
                "debt": group_debt,
                "overdue": group_overdue,
                "advance": group_advance,
            }
        )
    return {"debt": debt, "advance": advance, "overdue": overdue, "rows": rows}


def _compute_debts(params: dict, register: str, widget_id: str, title: str, balance_id: str, overdue_id: str):
    if not _can_read(register):
        return None
    on_date = dashboard_params.current_date()
    organizations = dashboard_params.resolve_organizations(params)
    split = _split(_settlement_groups(register, organizations, on_date), on_date)
    if not split["rows"]:
        return _empty()
    indicators = {balance_id: split["debt"], overdue_id: split["overdue"]}
    return {
        "id": widget_id,
        "title": title,
        "value": split["debt"],
        "caption": _caption(on_date),
        "indicators": indicators,
        "overdue": split["overdue"],
        "overdue_color": OVERDUE_COLOR,
        "advance": split["advance"],
        "rows": split["rows"],
    }


def compute_receivables(params: dict) -> dict | None:
    """`receivable_balance` = Σ positive balance of «Розрахунки з покупцями»; advances (negative) apart;
    `receivable_overdue` = the part of the debt whose payment due date is before today."""
    return _compute_debts(
        params, CUSTOMER_REGISTER, "receivables", _("Нам винні (покупці)"), "receivable_balance", "receivable_overdue"
    )


def compute_payables(params: dict) -> dict | None:
    """`payable_balance` = Σ balance of «Розрахунки з постачальниками» (our debt); overdue and advances apart."""
    return _compute_debts(
        params, SUPPLIER_REGISTER, "payables", _("Ми винні (постачальникам)"), "payable_balance", "payable_overdue"
    )
