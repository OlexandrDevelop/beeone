# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Report «Використання кредитних ліній» (T-2779): the limit, the debt, the free rest and the used percent of every
credit line of the contracts with customers and with suppliers.

Source of truth: docs/взаєморозрахунки/звіт-використання-кредитних-ліній.md; the debt and the delay — as the control
(credit_control: А4 step 3, А7 of docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md).
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.counterparties import credit_lines
from beeone_app.settlements import credit_control, schedule_reports

KINDS = {"Customers": ("with_customer", "with_commission_agent"), "Suppliers": ("with_supplier", "with_consignor")}
SIDE = {"with_customer": "customer", "with_commission_agent": "customer", "with_supplier": "supplier", "with_consignor": "supplier"}


def get_columns():
    money = {"fieldtype": "Float", "precision": 2, "width": 120}
    return [
        {"fieldname": "counterparty", "label": _("Counterparty"), "fieldtype": "Link", "options": "Counterparty", "width": 200},
        {"fieldname": "contract", "label": _("Contract"), "fieldtype": "Link", "options": "Counterparty Contract", "width": 180},
        {"fieldname": "contract_kind", "label": _("Contract Kind"), "fieldtype": "Data", "width": 130},
        {"fieldname": "currency", "label": _("Currency"), "fieldtype": "Link", "options": "Currency", "width": 80},
        {"fieldname": "control_mode", "label": _("Control Mode"), "fieldtype": "Data", "width": 120},
        {"fieldname": "credit_limit", "label": _("Credit Limit"), **money},
        {"fieldname": "debt", "label": _("Debt"), **money},
        {"fieldname": "free", "label": _("Free Rest"), **money},
        {"fieldname": "used_percent", "label": _("Used, %"), "fieldtype": "Percent", "width": 100},
        {"fieldname": "overdue_days", "label": _("Overdue Days"), "fieldtype": "Int", "width": 100},
        {"fieldname": "allowed_overdue_days", "label": _("Allowed Overdue Days"), "fieldtype": "Int", "width": 110},
        {"fieldname": "is_active", "label": _("Active"), "fieldtype": "Check", "width": 70},
        {"fieldname": "exceeded", "label": _("Exceeded"), "fieldtype": "Check", "width": 90},
    ]


def _contracts(filters) -> list:
    conditions = {"deletion_mark": 0}
    kinds = KINDS.get(filters.get("direction") or "All")
    conditions["contract_kind"] = ["in", list(kinds or SIDE)]
    for field in ("counterparty", "organization"):
        if filters.get(field):
            conditions[field] = filters[field]
    if filters.get("contract"):
        conditions["name"] = filters.contract
    organizations = schedule_reports.allowed_organizations(filters)
    if organizations is not None:
        conditions["organization"] = ["in", organizations]
    return frappe.get_list(
        "Counterparty Contract",
        filters=conditions,
        fields=["name", "counterparty", "contract_kind", "settlement_currency"],
        order_by="counterparty asc, name asc",
        limit_page_length=0,
    )


def get_data(filters) -> list[dict]:
    filters = schedule_reports.prepare(filters)
    as_of = filters.as_of_date
    contracts = _contracts(filters)
    if not contracts:
        return []
    by_name = {row.name: row for row in contracts}
    lines = frappe.get_all(
        credit_lines.LINE_DOCTYPE,
        filters={"parent": ["in", list(by_name)], "parenttype": "Counterparty Contract", "parentfield": credit_lines.TABLE},
        fields=["parent", "idx", *credit_lines.LINE_FIELDS],
        order_by="parent asc, idx asc",
    )
    rows = []
    for line in lines:
        if filters.get("currency") and line.currency != filters.currency:
            continue
        contract = by_name[line.parent]
        side = SIDE[contract.contract_kind]
        limit = flt(line.credit_limit, 2)
        debt = flt(credit_control.line_debt(side, contract.name, line.currency, contract.settlement_currency, as_of), 2)
        overdue = credit_control.line_overdue_days(side, contract.name, line.currency, as_of)
        active = not (line.valid_from and getdate(line.valid_from) > as_of) and not (line.valid_to and getdate(line.valid_to) < as_of)
        allowed = int(line.allowed_overdue_days or 0) if line.control_overdue else None
        exceeded = (limit > 0 and debt > limit) or (allowed is not None and overdue > allowed)
        if int(filters.get("only_exceeded") or 0) and not exceeded:
            continue
        rows.append(
            {
                "counterparty": contract.counterparty,
                "contract": contract.name,
                "contract_kind": _(contract.contract_kind),
                "currency": line.currency,
                "control_mode": _(line.control_mode or ""),
                "credit_limit": limit,
                "debt": debt,
                "free": flt(limit - debt, 2) if limit > 0 else None,
                "used_percent": flt(debt / limit * 100, 2) if limit > 0 else None,
                "overdue_days": overdue,
                "allowed_overdue_days": allowed,
                "is_active": int(active),
                "exceeded": int(bool(exceeded)),
            }
        )
    return rows


def execute(filters=None):
    frappe.has_permission("Counterparty Contract", "read", throw=True)
    return get_columns(), get_data(filters)
