# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The state of the payment stages: plan, paid, rest, overdue (T-2779).

Source of truth: docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md (А7). A stage is the plan receipt of
«Payment Calendar» of one planning document on one `payment_date`; the payments of the document (the expense
movements, whatever their date) are spread over the stages from the earliest date (FIFO). Read by the reports
«Графік платежів», «Аналіз заборгованості за строками», «Використання кредитних ліній», the control of the credit
lines, the widget «Прострочені платежі» and the reminders.
"""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe.utils import getdate

REGISTER = "Payment Calendar"
TABLE = '"tabPayment Calendar"'
FILTER_FIELDS = ("organization", "direction", "counterparty", "contract", "currency", "planning_document_type", "planning_document")


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _where(filters: dict, exclude=None):
    conditions, values = [], {}
    for field in FILTER_FIELDS:
        value = (filters or {}).get(field)
        if value in (None, ""):
            continue
        if isinstance(value, (list, tuple, set)):
            conditions.append(f'"{field}" IN %({field})s')
            values[field] = tuple(value) or ("",)
        else:
            conditions.append(f'"{field}" = %({field})s')
            values[field] = value
    if exclude:
        conditions.append('NOT ("planning_document_type" = %(own_type)s AND "planning_document" = %(own)s)')
        values.update(own_type=exclude[0], own=exclude[1])
    if (filters or {}).get("organizations") is not None:
        allowed = tuple(filters["organizations"]) or ("",)
        conditions.append('"organization" IN %(organizations)s')
        values["organizations"] = allowed
    return (" AND ".join(conditions) or "1 = 1"), values


def stages(filters: dict | None = None, as_of=None, exclude=None) -> list[dict]:
    """The stages of the plans matching `filters` with paid / rest / overdue on `as_of` (default: today).

    `filters`: organization, direction, counterparty, contract, currency, planning_document_type, planning_document (a
    value or a list), organizations (allowed list); `exclude`: (doctype, name) of a planning document left out (the
    document being posted). Every stage of a document is returned, the paid ones too.
    """
    as_of = getdate(as_of or frappe.utils.today())
    where, values = _where(filters or {}, exclude)
    rows = frappe.db.sql(
        f"""
        SELECT "organization", "direction", "counterparty", "contract", "planning_document_type", "planning_document",
            "currency", "payment_date", "movement", SUM("amount_currency") AS "amount"
        FROM {TABLE}
        WHERE {where}
        GROUP BY "organization", "direction", "counterparty", "contract", "planning_document_type", "planning_document",
            "currency", "payment_date", "movement"
        """,
        values,
        as_dict=True,
    )
    plans = defaultdict(list)
    paid = defaultdict(Decimal)
    heads = {}
    for row in rows:
        key = (row.organization, row.direction, row.planning_document_type, row.planning_document, row.currency)
        if row.movement == "expense":
            paid[key] += -_dec(row.amount)
            heads.setdefault(key, row)
            continue
        plans[key].append(row)
        heads[key] = row
    result = []
    for key, items in plans.items():
        by_date = defaultdict(Decimal)
        parties = {}
        for item in items:
            date = getdate(item.payment_date)
            by_date[date] += _dec(item.amount)
            parties.setdefault(date, (item.counterparty, item.contract))
        left = paid.get(key, Decimal(0))
        for date in sorted(by_date):
            plan = by_date[date]
            if plan <= 0:
                continue
            part = min(max(left, Decimal(0)), plan)
            left -= part
            rest = plan - part
            overdue = rest > 0 and date < as_of
            counterparty, contract = parties[date]
            result.append(
                {
                    "organization": key[0],
                    "direction": key[1],
                    "planning_document_type": key[2],
                    "planning_document": key[3],
                    "currency": key[4],
                    "counterparty": counterparty,
                    "contract": contract,
                    "payment_date": date,
                    "plan": float(plan),
                    "paid": float(part),
                    "rest": float(rest),
                    "overdue": float(rest) if overdue else 0.0,
                    "overdue_days": (as_of - date).days if overdue else 0,
                }
            )
    result.sort(key=lambda r: (r["payment_date"], r["counterparty"] or "", r["planning_document"] or ""))
    return result


def open_rest(filters: dict, as_of=None, exclude=None) -> Decimal:
    return sum((_dec(row["rest"]) for row in stages(filters, as_of, exclude)), Decimal(0))


def max_overdue_days(filters: dict, as_of=None, exclude=None) -> int:
    return max([0, *[row["overdue_days"] for row in stages(filters, as_of, exclude)]])
