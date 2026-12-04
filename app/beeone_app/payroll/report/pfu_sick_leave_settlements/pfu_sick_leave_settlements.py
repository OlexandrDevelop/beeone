# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Розрахунки з ПФУ за лікарняними» (T-2596): what the organization accrued at the expense of the Pension Fund (Дт 377,
ЗП-1), what the fund reimbursed (Кт 377, НР-9) and its debt — the balance of 377 of the fund; the rows are the claims
(the sick leaves with days of the fund) with the received and the outstanding amounts.

Source of truth: docs/зарплата/звіт-розрахунки-з-пфу.md.
"""

from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate

from beeone_app.payroll import pfu_settlements

ACCOUNT = "377"
EPOCH = "2000-01-01"


def execute(filters=None):
    filters = frappe._dict(filters or {})
    if not filters.organization:
        frappe.throw(_("Не заповнено параметр звіту: Організація"))
    if not filters.date_from or not filters.date_to:
        frappe.throw(_("Не заповнено період звіту"))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_("Дата початку періоду пізніша за дату закінчення"))
    rows = data(filters)
    return columns(), rows, None, None, summary(filters, rows)


def columns():
    return [
        {"fieldname": "name", "label": _("Sick Leave"), "fieldtype": "Link", "options": "Sick Leave", "width": 130},
        {"fieldname": "employee", "label": _("Employee"), "fieldtype": "Link", "options": "Employee", "width": 200},
        {"fieldname": "certificate_number", "label": _("Certificate Number"), "fieldtype": "Data", "width": 150},
        {"fieldname": "date_from", "label": _("Date From"), "fieldtype": "Date", "width": 100},
        {"fieldname": "date_to", "label": _("Date To"), "fieldtype": "Date", "width": 100},
        {"fieldname": "pfu_status", "label": _("PFU Claim Status"), "fieldtype": "Data", "width": 120},
        {"fieldname": "fund_amount", "label": _("Claim Amount"), "fieldtype": "Currency", "width": 120},
        {"fieldname": "received_in_period", "label": _("Received in Period"), "fieldtype": "Currency", "width": 130},
        {"fieldname": "received", "label": _("Received Total"), "fieldtype": "Currency", "width": 120},
        {"fieldname": "debt", "label": _("PFU Debt"), "fieldtype": "Currency", "width": 120},
    ]


def data(filters):
    claims = frappe.get_list(
        "Sick Leave",
        filters={"organization": filters.organization, "docstatus": 1, "fund_days": [">", 0], "date_from": ["<=", filters.date_to]},
        fields=["name", "employee", "certificate_number", "date_from", "date_to", "pfu_status", "fund_amount"],
        order_by="date_from, name",
    )
    rows = []
    for claim in claims:
        received = pfu_settlements.received(claim.name, date_to=filters.date_to)[0]
        in_period = pfu_settlements.received(claim.name, date_to=filters.date_to, date_from=filters.date_from)[0]
        debt = round(flt(claim.fund_amount) - received, 2)
        if not debt and not in_period:
            continue
        claim.update(received=received, received_in_period=in_period, debt=debt)
        claim.pfu_status = _(claim.pfu_status, context="Sick Leave") if claim.pfu_status else ""
        rows.append(claim)
    return rows


def ledger_totals(organization, date_from, date_to):
    """(opening, accrued, received, closing) of 377 of the fund: Дт − Кт before the period, Дт and Кт of the period."""
    from beeone_app.ledger import queries

    fund = pfu_settlements.ledger_counterparties(organization)

    def turnover(start, end):
        debit = credit = Decimal(0)
        if getdate(end) < getdate(start):
            return debit, credit
        for row in queries.turnover(organization, [ACCOUNT], start, end, levels=(1,)):
            # an empty slot of the subconto comes as ''
            if row["account"] != ACCOUNT or ((row["levels"][0] if row["levels"] else None) or None) not in fund:
                continue
            debit += Decimal(str(row["debit"] or 0))
            credit += Decimal(str(row["credit"] or 0))
        return debit, credit

    before_debit, before_credit = turnover(EPOCH, add_days(getdate(date_from), -1))
    debit, credit = turnover(date_from, date_to)
    opening = before_debit - before_credit
    return tuple(float(round(value, 2)) for value in (opening, debit, credit, opening + debit - credit))


def summary(filters, rows):
    opening, accrued, received, closing = ledger_totals(filters.organization, filters.date_from, filters.date_to)
    by_claims = round(sum(flt(row.debt) for row in rows), 2)
    return [
        {"label": _("PFU Debt at Start"), "value": opening, "datatype": "Currency"},
        {"label": _("Accrued at PFU Expense"), "value": accrued, "datatype": "Currency"},
        {"label": _("Received from PFU"), "value": received, "datatype": "Currency"},
        {"label": _("PFU Debt at End (balance 377)"), "value": closing, "datatype": "Currency"},
        {"label": _("PFU Debt by Claims"), "value": by_claims, "datatype": "Currency"},
        {"label": _("Difference"), "value": round(closing - by_claims, 2), "datatype": "Currency"},
    ]
