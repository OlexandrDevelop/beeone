# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Budget: movements of «Budget Register» (T-2262).

Source of truth: docs/бюджетування/бюджет.md («Рухи по регістрах», «Перевірки», «Статуси») and
docs/бюджетування/регістр-бюджети.md. A posted budget writes one receipt (turnover) per row of `lines`:
`direction` is the item kind of an income/expense item (income / expense), the direction of a cash flow item
(receipt / payment) or «balance»; `plan_period` is the period of the row aligned to the step of the scenario; the date
of the record is the start of that period. The document gets the state «approved» on posting and «draft» on unposting.
"""

import frappe
from frappe import _
from frappe.utils import getdate

DOCTYPE = "Budget"
REGISTER = "Budget Register"
MOVEMENT_REGISTERS = [REGISTER]
ITEM_TYPE = {
    "income_expense": ("Income Expense Item", "income_expense_item"),
    "cash_flow": ("Cash Flow Item", "cash_flow_item"),
    "balance": ("Management Account", "account"),
}


def ensure_movement_registers():
    """Declare the register the document writes (idempotent; the register must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = MOVEMENT_REGISTERS + [name for name in current if name not in MOVEMENT_REGISTERS]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def plan_period(period, periodicity):
    """First day of the month / quarter / year of `period`."""
    day = getdate(period)
    month = {"year": 1, "quarter": 3 * ((day.month - 1) // 3) + 1}.get(periodicity, day.month)
    return day.replace(month=month, day=1)


def row_direction(doc, row):
    if doc.budget_kind == "balance":
        return "balance"
    if doc.budget_kind == "cash_flow":
        return frappe.db.get_value("Cash Flow Item", row.cash_flow_item, "direction") or "receipt"
    return frappe.db.get_value("Income Expense Item", row.income_expense_item, "item_kind") or "income"


def make_movements(doc) -> dict[str, list[dict]]:
    periodicity = frappe.db.get_value("Planning Scenario", doc.scenario, "periodicity")
    item_type, fieldname = ITEM_TYPE[doc.budget_kind]
    rows = []
    for no, row in enumerate(doc.get("lines") or [], start=1):
        period = plan_period(row.period, periodicity)
        rows.append(
            {
                "organization": doc.organization,
                "scenario": doc.scenario,
                "budget_kind": doc.budget_kind,
                "plan_period": period,
                "direction": row_direction(doc, row),
                "department": row.get("department") or None,
                "business_line": row.get("business_line") or None,
                "item_type": item_type,
                "item": row.get(fieldname),
                "amount": row.amount,
                "posting_date": period,
                "movement": "receipt",
                "line_no": no,
            }
        )
    return {REGISTER: rows}


def check_post(doc):
    """The lines are filled and no other posted budget already plans the same period of the same dimensions."""
    if not doc.get("lines"):
        frappe.throw(_("Не заповнено список „Показники“"))
    periodicity = frappe.db.get_value("Planning Scenario", doc.scenario, "periodicity")
    seen = set()
    for row in doc.lines:
        key = (plan_period(row.period, periodicity), row.get("department") or "", row.get("business_line") or "")
        if key in seen:
            continue
        seen.add(key)
        found = frappe.db.sql(
            """select `registrar` from `tabBudget Register` where `organization` = %s and `scenario` = %s
            and `budget_kind` = %s and `plan_period` = %s and coalesce(`department`, '') = %s
            and coalesce(`business_line`, '') = %s and not (`registrar_type` = %s and `registrar` = %s) limit 1""",
            (doc.organization, doc.scenario, doc.budget_kind, key[0], key[1], key[2], DOCTYPE, doc.name or ""),
        )
        if found:
            frappe.throw(
                _("Показники за {0} сценарію „{1}“ вже є в бюджеті {2}").format(key[0], doc.scenario, found[0][0])
            )
