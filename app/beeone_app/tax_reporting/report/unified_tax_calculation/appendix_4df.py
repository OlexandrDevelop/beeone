# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Appendix 4ДФ of the unified tax calculation: hire / dismissal dates and dividends (ZVT-036).

Source of truth: docs/звітність/звіт-пдфо-вз-есв.md («Різниця з Додатком 4ДФ ua_accounting»).

- Columns 7, 8 of the form: the hire and the dismissal date of the employee, shown only when the date
  falls into the reporting quarter (Employee `hire_date`, `dismissal_date`).
- Dividends to individuals: income code 109. Accrued — Dividend Accrual (ДИВ-1) rows, PIT and military
  levy are taken from the document; paid — Cash / Bank Payment of the kind «Інші розрахунки з контрагентами»
  with the account 671. The payment is the NET sum (the tax stays in the budget), so the column «виплачено» is the
  gross income paid (net / (1 − PIT rate − military levy rate), ПКУ 167.2, 163.4.1) and the PIT and the military levy
  are withheld only with a payout (ПКУ 168.1, 4ДФ columns 3a, 4a): an accrual without a payout has them at 0.
  Dividends of legal entities are not part of the appendix.
- SSC stays in Appendix 1 (Д1) and never gets into the rows of this module.
"""

import datetime

import frappe
from frappe.utils import flt, getdate

DIVIDEND_INCOME_CODE = "109"
DIVIDENDS_ACCOUNT = "671"
PAYMENT_DOCTYPES = ("Bank Payment", "Cash Payment")
LEGAL_ENTITY = "legal_entity"


def quarter_bounds(year, period_number) -> tuple[datetime.date, datetime.date]:
    """First and last day of the quarter `period_number` (1..4) of `year`."""
    year, quarter = int(year), int(period_number)
    if not 1 <= quarter <= 4:
        frappe.throw(frappe._("Period Number must be a quarter from 1 to 4"))
    first_month = 3 * quarter - 2
    start = datetime.date(year, first_month, 1)
    if quarter == 4:
        return start, datetime.date(year, 12, 31)
    return start, datetime.date(year, first_month + 3, 1) - datetime.timedelta(days=1)


def period_bounds(year, period_number, periodicity="month") -> tuple[datetime.date, datetime.date]:
    """First and last day of the period of the report: the month `period_number` (1..12) of `year` — the Розрахунок is
    monthly since 2025 — or, with `periodicity` «quarter», the quarter (1..4)."""
    if periodicity == "quarter":
        return quarter_bounds(year, period_number)
    year, month = int(year), int(period_number)
    if not 1 <= month <= 12:
        frappe.throw(frappe._("Period Number must be a month from 1 to 12"))
    start = datetime.date(year, month, 1)
    if month == 12:
        return start, datetime.date(year, 12, 31)
    return start, datetime.date(year, month + 1, 1) - datetime.timedelta(days=1)


def _in_quarter(value, start, end):
    """The date itself when it lies in [start, end], otherwise None."""
    if not value:
        return None
    value = getdate(value)
    return value if start <= value <= end else None


def employment_dates(individual, organization, start, end) -> dict:
    """Hire and dismissal dates (columns 7, 8) of an individual within the quarter."""
    hired, dismissed = None, None
    for row in frappe.get_all(
        "Employee",
        filters={"individual": individual, "organization": organization},
        fields=["name", "hire_date", "dismissal_date"],
        order_by="hire_date",
    ):
        orders = order_dates(row.name)
        hired = hired or _in_quarter(row.hire_date or orders.get("hire"), start, end)
        dismissed = _in_quarter(row.dismissal_date or orders.get("dismissal"), start, end) or dismissed
    return {"hire_date": hired, "dismissal_date": dismissed}


def order_dates(employee) -> dict:
    """{"hire": the first hire, "dismissal": the last dismissal} of the orders «Прийом, переведення, звільнення» of the
    employee — the dates of an employee whose card has none (the employees loaded from 1С)."""
    out = {}
    for kind, date in frappe.db.sql(
        """select h.operation_kind, coalesce(e.effective_date, h.posting_date)
           from `tabHire Transfer Dismissal Employee` e join `tabHire Transfer Dismissal` h on h.name = e.parent
           where e.employee = %s and h.docstatus < 2 and h.operation_kind in ('hire', 'dismissal')
           order by 2""",
        (employee,),
    ):
        if kind == "hire":
            out.setdefault("hire", date)
        else:
            out["dismissal"] = date
    return out


def _person(counterparty) -> tuple[str | None, str | None]:
    """TIN and full name of a dividend receiver."""
    data = frappe.db.get_value(
        "Counterparty", counterparty, ["itn", "full_name", "counterparty_name"], as_dict=True
    ) or {}
    tin = data.get("itn")
    if not tin:
        tin = frappe.db.get_value("Individual", {"counterparty": counterparty}, "tax_id")
    return tin, data.get("full_name") or data.get("counterparty_name") or counterparty


def _is_individual(counterparty) -> bool:
    kind = frappe.db.get_value("Counterparty", counterparty, "counterparty_kind")
    return bool(kind) and kind != LEGAL_ENTITY


def _founder_rates(organization, founder, end) -> tuple[float, float]:
    """(PIT %, military levy %) of the founder: the rates of its latest posted accrual up to `end`, otherwise the rates
    of the tax parameters on `end`."""
    row = frappe.db.sql(
        """select f.pit_rate, f.military_levy_rate from `tabDividend Accrual Founder` f
           join `tabDividend Accrual` d on d.name = f.parent
           where d.docstatus = 1 and ifnull(d.deletion_mark, 0) = 0 and d.organization = %s
             and f.founder = %s and d.posting_date <= %s
           order by d.posting_date desc, d.creation desc limit 1""",
        (organization, founder, end),
    )
    if row:
        return flt(row[0][0]), flt(row[0][1])
    from beeone_app.ledger.doctype.dividend_accrual.dividend_accrual import rates_for

    return rates_for(organization, end, founder)


def paid_gross(net, pit_rate, levy_rate) -> tuple[float, float, float]:
    """(gross, PIT, military levy) of the net sum paid; gross − PIT − levy is exactly the net paid."""
    net = flt(net)
    divisor = 1 - (flt(pit_rate) + flt(levy_rate)) / 100
    if not net or divisor <= 0:
        return round(net, 2), 0.0, 0.0
    gross = round(net / divisor, 2)
    pit = round(gross * flt(pit_rate) / 100, 2)
    return gross, pit, round(gross - net - pit, 2)


def dividend_amounts(organization, start, end) -> dict:
    """Per individual receiver: accrued, paid, PIT and military levy of dividends in the quarter."""
    result: dict[str, dict] = {}

    def entry(counterparty):
        return result.setdefault(
            counterparty,
            {"accrued": 0.0, "paid": 0.0, "pit": 0.0, "military_levy": 0.0,
             "paid_net": 0.0, "pit_withheld": 0.0, "military_levy_withheld": 0.0},
        )

    for row in frappe.db.sql(
        """
        select f.founder, f.amount, f.pit, f.military_levy
        from `tabDividend Accrual Founder` f
        join `tabDividend Accrual` d on d.name = f.parent
        where d.docstatus = 1 and ifnull(d.deletion_mark, 0) = 0
          and d.organization = %(organization)s and d.posting_date between %(start)s and %(end)s
        """,
        {"organization": organization, "start": start, "end": end},
        as_dict=True,
    ):
        if not row.founder or not _is_individual(row.founder):
            continue
        item = entry(row.founder)
        item["accrued"] += flt(row.amount)
        item["pit"] += flt(row.pit)
        item["military_levy"] += flt(row.military_levy)

    for doctype in PAYMENT_DOCTYPES:
        for row in frappe.get_all(
            doctype,
            filters={
                "docstatus": 1,
                "deletion_mark": 0,
                "organization": organization,
                "operation_kind": "other_settlements",
                "ledger_account": DIVIDENDS_ACCOUNT,
                "posting_date": ["between", [start, end]],
            },
            fields=["counterparty", "document_amount"],
        ):
            if row.counterparty and _is_individual(row.counterparty):
                entry(row.counterparty)["paid_net"] += flt(row.document_amount)
    for counterparty, item in result.items():
        if item["paid_net"]:
            rates = _founder_rates(organization, counterparty, end)
            item["paid"], item["pit_withheld"], item["military_levy_withheld"] = paid_gross(item["paid_net"], *rates)
    return result


def dividend_rows(organization, start, end) -> list[dict]:
    """Rows with income code 109, one per individual receiver, in the columns of the report."""
    rows = []
    for counterparty, item in dividend_amounts(organization, start, end).items():
        tin, full_name = _person(counterparty)
        rows.append(
            {
                "tin": tin,
                "full_name": full_name,
                "income_code": DIVIDEND_INCOME_CODE,
                "accrued": item["accrued"],
                "paid": item["paid"],
                "pit_accrued": item["pit"],
                "pit_withheld": item["pit_withheld"],
                "military_levy_accrued": item["military_levy"],
                "military_levy_withheld": item["military_levy_withheld"],
            }
        )
    return sorted(rows, key=lambda row: row["full_name"] or "")


def add_employment_dates(rows, organization, start, end) -> list[dict]:
    """Fill `hire_date`, `dismissal_date` of rows that carry an `individual`."""
    for row in rows:
        if row.get("individual"):
            row.update(employment_dates(row["individual"], organization, start, end))
    return rows
