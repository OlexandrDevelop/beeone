# Copyright (c) 2026, HiveFirm contributors
"""Preview rows for the annual controlled-transactions report."""

import frappe
from frappe.utils import flt, getdate

from beeone_app.ledger.report.income_statement_f2 import income_statement_f2 as f2
from beeone_app.tax_reporting.forms import common as c

THRESHOLD = 150_000_000
COUNTERPARTY_THRESHOLD = 10_000_000


def _income(organization, date):
    rows = f2.section1_rows(organization, getdate(date))
    return flt(next((r["current"] for r in rows if str(r.get("line_code")) == "2000"), 0))


def _turnover(register, organization, start, end):
    return frappe.db.sql(
        f"""select counterparty, coalesce(sum(amount), 0) amount
            from `tab{register}` where organization=%s and posting_date between %s and %s
            group by counterparty""", (organization, getdate(start), getdate(end)), as_dict=True)


def _rows(filters):
    f = frappe._dict(filters or {})
    if _income(f.organization, f.date_to) <= THRESHOLD:
        return []
    totals = {}
    for register, kind in (("Sales Register", "sale"), ("Purchases Register", "purchase")):
        for row in _turnover(register, f.organization, f.date_from, f.date_to):
            counterparty = row.get("counterparty")
            if counterparty:
                totals.setdefault(counterparty, {}).setdefault(kind, 0)
                totals[counterparty][kind] += flt(row.get("amount"))
    names = list(totals)
    if not names:
        return []
    parties = frappe.get_all("Counterparty", filters={"name": ["in", names], "is_nonresident": 1},
                             fields=["name", "country", "is_related_party", "low_tax_jurisdiction"])
    out = []
    for party in parties:
        if not (party.get("is_related_party") or party.get("low_tax_jurisdiction")):
            continue
        for kind, amount in totals.get(party.get("name"), {}).items():
            if amount > COUNTERPARTY_THRESHOLD:
                out.append({"counterparty": party.get("name"), "country": party.get("country"), "kind": kind, "amount": amount})
    return sorted(out, key=lambda x: (x["counterparty"], x["kind"]))


def execute(filters=None):
    rows = _rows(filters)
    return c.COLUMNS, [c.line("КО", "Контрольована операція", row["amount"], source=row["kind"])
                       for row in rows]


def appendix_rows(filters):
    return [], _rows(filters)


def run_controls(filters):
    f = frappe._dict(filters or {})
    income = _income(f.organization, f.date_to)
    if income <= THRESHOLD:
        return [c.check("КО-1", "Поріг доходу", False,
                        "Річний дохід не перевищує 150 млн грн — звіт не подається", warning=True)]
    return [c.check("КО-1", "Поріг доходу", True)]
