# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment Calendar: the shared write-off of the plan (FIFO by `payment_date`) and the plan balance (GRO-302).

Source: docs/гроші/регістр-платіжний-календар.md (Хто пише, Типові запити). The payment documents and the closing of the
orders write the «Видаток» rows built here; the rows carry negative resources (an expense is stored with the minus sign,
docs/05-платформа.md «Знак видатку»). An overpayment is allowed: the balance of the plan may go negative.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

REGISTER = "Payment Calendar"
FAR_DATE = "9999-12-31"
CENT = Decimal("0.01")

KEY = ("organization", "direction", "planning_document", "currency")
CLOSE_GROUP = (
    "payment_date",
    "organization",
    "direction",
    "cash_flow_item",
    "counterparty",
    "contract",
    "planning_document_type",
    "planning_document",
    "currency",
)


def _d(value):
    return Decimal(str(value or 0))


def _round(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _balance(filters, group_by, at=FAR_DATE):
    from frappe.beeone.registers import query

    return query.balance(
        REGISTER, at=at, filters=filters, group_by=group_by, resources=["amount_currency", "amount"]
    )


def _positive_dates(organization, direction, planning_document, currency):
    """The plan rest of the key by dates with a positive rest: [(payment_date, planning_document_type, rest)],
    the earliest first."""
    rows = _balance(
        {
            "organization": organization,
            "direction": direction,
            "planning_document": planning_document,
            "currency": currency,
        },
        ["payment_date", "planning_document_type"],
    )
    result = []
    for row in rows:
        rest = _d(row.get("amount_currency"))
        if rest > 0:
            result.append((frappe.utils.getdate(row["payment_date"]), row.get("planning_document_type"), rest))
    return sorted(result, key=lambda item: item[0])


def calendar_expense_rows(
    organization,
    planning_document,
    amount_currency,
    amount,
    currency,
    direction,
    cash_flow_item=None,
    counterparty=None,
    contract=None,
    payment_date=None,
    planning_document_type=None,
) -> list[dict]:
    """Rows of the expense of «Payment Calendar» that pay off the plan of `planning_document` by `amount_currency`.

    1. the date `payment_date` with a positive rest is cleared first;
    2. the rest of the sum goes from the earliest dates with a positive rest (FIFO by `payment_date`);
    3. what is left after the positive rest is over is an overpayment: it goes to the latest used date; when there was
       no positive rest at all — to `payment_date` (the date of the document, today, when it is empty), the rest of
       the plan becomes negative.
    `amount` (the accounting currency) is split proportionally to `amount_currency`; the last part is the remainder, so
    the rows add up exactly to the input. `planning_document_type` is taken from the plan, the argument is used when
    there is no plan.
    """
    total = _round(_d(amount_currency))
    if total <= 0:
        return []
    total_amount = _round(_d(amount))
    wanted = frappe.utils.getdate(payment_date) if payment_date else None

    plan = _positive_dates(organization, direction, planning_document, currency)
    doc_type = planning_document_type or next((item[1] for item in plan if item[1]), None)

    parts = []  # [date, part]
    left = total

    def take(date, rest):
        nonlocal left
        part = min(left, rest)
        if part > 0:
            parts.append([date, part])
            left -= part

    if wanted:
        for date, _type, rest in plan:
            if date == wanted:
                take(date, rest)
    for date, _type, rest in plan:
        if left <= 0:
            break
        if wanted and date == wanted:
            continue
        take(date, rest)
    if left > 0:
        if parts:
            fallback = max(item[0] for item in parts)
        else:
            fallback = wanted or frappe.utils.getdate(frappe.utils.today())
        parts.append([fallback, left])

    rows = []
    spent = Decimal(0)
    spent_amount = Decimal(0)
    for index, (date, part) in enumerate(parts):
        spent += part
        if index == len(parts) - 1:
            part_amount = total_amount - spent_amount
        else:
            part_amount = _round(total_amount * part / total)
        spent_amount += part_amount
        rows.append(
            {
                "payment_date": date,
                "organization": organization,
                "direction": direction,
                "cash_flow_item": cash_flow_item,
                "counterparty": counterparty,
                "contract": contract,
                "planning_document_type": doc_type,
                "planning_document": planning_document,
                "currency": currency,
                "amount_currency": -float(part),
                "amount": -float(part_amount),
                "movement": "expense",
            }
        )
    return rows


def calendar_close_rows(planning_document) -> list[dict]:
    """The expense for the whole positive rest of the plan of the document on all dates (the order passed to the
    state of the group «Завершене»/«Скасоване»). The dates with a zero or negative rest (an overpayment) are skipped."""
    rows = _balance({"planning_document": planning_document}, list(CLOSE_GROUP))
    result = []
    for row in rows:
        rest = _d(row.get("amount_currency"))
        if rest <= 0:
            continue
        item = {field: row.get(field) for field in CLOSE_GROUP}
        item["payment_date"] = frappe.utils.getdate(row["payment_date"])
        item["amount_currency"] = -float(rest)
        item["amount"] = -float(_round(_d(row.get("amount"))))
        item["movement"] = "expense"
        result.append(item)
    return sorted(result, key=lambda item: item["payment_date"])


def calendar_plan_balance(organization, planning_document=None, date_to=None) -> list[dict]:
    """The rest of the plan by dates and directions: [{payment_date, direction, amount_currency, amount}], the earliest
    date first. `date_to` limits `payment_date` (inclusive); the rows with a zero rest are left out."""
    filters = {"organization": organization}
    if planning_document:
        filters["planning_document"] = planning_document
    if date_to:
        filters["payment_date"] = ["<=", frappe.utils.getdate(date_to)]
    rows = _balance(filters, ["payment_date", "direction", "currency"])
    result = []
    for row in rows:
        amount_currency = float(row.get("amount_currency") or 0)
        amount = float(row.get("amount") or 0)
        if not amount_currency and not amount:
            continue
        result.append(
            {
                "payment_date": frappe.utils.getdate(row["payment_date"]),
                "direction": row.get("direction"),
                "currency": row.get("currency"),
                "amount_currency": amount_currency,
                "amount": amount,
            }
        )
    return sorted(result, key=lambda item: (item["payment_date"], item["direction"] or ""))
