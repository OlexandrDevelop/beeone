"""VZR-010 report structure: Receivables Aging (1C: «Аналіз заборгованості за термінами боргу»).

Defines the filter and column contract and validates the filters; the
aggregation over the Customer Settlements register (FIFO distribution of the
debt into overdue intervals, advance, grouping counterparty -> contract ->
document) belongs to the behavior tasks.
"""

from copy import deepcopy

import frappe
from frappe import _
from frappe.utils import flt, getdate, today

DEFAULT_INTERVALS = "0,30,60,90"

FILTERS = [
    {"fieldname": "as_of_date", "label": "As of Date", "fieldtype": "Date", "reqd": 1, "default": "Today"},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "counterparty", "label": "Counterparty", "fieldtype": "Link", "options": "Counterparty"},
    {"fieldname": "contract", "label": "Contract", "fieldtype": "Link", "options": "Counterparty Contract"},
    {"fieldname": "counterparty_group", "label": "Counterparty Group", "fieldtype": "Link", "options": "Counterparty"},
    {"fieldname": "responsible", "label": "Responsible", "fieldtype": "Link", "options": "Employee"},
    {
        "fieldname": "aging_basis",
        "label": "Aging Basis",
        "fieldtype": "Select",
        "options": "Due Date\nDocument Date",
        "default": "Due Date",
        "reqd": 1,
    },
    {
        "fieldname": "intervals",
        "label": "Intervals (days)",
        "fieldtype": "Data",
        "default": DEFAULT_INTERVALS,
        "reqd": 1,
    },
    {
        "fieldname": "amount_in",
        "label": "Show In",
        "fieldtype": "Select",
        "options": "Settlement Currency\nAccounting Currency",
        "default": "Accounting Currency",
        "reqd": 1,
    },
    {"fieldname": "only_overdue", "label": "Only Overdue", "fieldtype": "Check", "default": "0"},
]

COLUMNS = [
    {"fieldname": "counterparty", "label": "Counterparty", "fieldtype": "Link", "width": 220, "options": "Counterparty"},
    {"fieldname": "contract", "label": "Contract", "fieldtype": "Link", "width": 180, "options": "Counterparty Contract"},
    {"fieldname": "total", "label": "Total Debt", "fieldtype": "Currency", "width": 130, "precision": 2},
    {"fieldname": "not_due", "label": "Not Due", "fieldtype": "Currency", "width": 130, "precision": 2},
    {"fieldname": "advance", "label": "Advance", "fieldtype": "Currency", "width": 130, "precision": 2},
    {"fieldname": "max_overdue_days", "label": "Max Overdue Days", "fieldtype": "Int", "width": 110},
    {"fieldname": "is_overdue", "label": "Overdue", "fieldtype": "Check", "width": 90},
]


def parse_intervals(value):
    """Parse «0,30,60,90» into a strictly increasing list of non-negative ints."""
    try:
        points = [int(p.strip()) for p in str(value or DEFAULT_INTERVALS).split(",")]
    except ValueError:
        frappe.throw(_("Intervals must be increasing"))
    if any(p < 0 for p in points) or any(b <= a for a, b in zip(points, points[1:])):
        frappe.throw(_("Intervals must be increasing"))
    return points


def bucket_label(points, index):
    """Label of the overdue interval ``index`` (the last one is open-ended)."""
    if index == len(points) - 1:
        return ">%d" % points[index]
    return "%d-%d" % (points[index] + 1, points[index + 1])


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def validate_filters(filters):
    """Server-side check of the filters: date required and not in the future, valid intervals."""
    filters = filters or {}
    as_of = filters.get("as_of_date")
    if not as_of:
        frappe.throw(_("As of Date is required"))
    if getdate(as_of) > getdate(today()):
        frappe.throw(_("As of Date cannot be in the future"))
    parse_intervals(filters.get("intervals"))


def get_columns(filters=None):
    """Return the column contract; the interval columns follow ``intervals``."""
    columns = deepcopy(COLUMNS)
    points = parse_intervals((filters or {}).get("intervals"))
    buckets = [
        {
            "fieldname": "bucket_%d" % (i + 1),
            "label": bucket_label(points, i),
            "fieldtype": "Currency",
            "width": 120,
            "precision": 2,
        }
        for i in range(len(points))
    ]
    index = next(i for i, c in enumerate(columns) if c["fieldname"] == "advance")
    return columns[:index] + buckets + columns[index:]


import datetime

REPORT = "Receivables Aging"


def get_report_structure(filters=None):
    """The tab «Структура»: counterparty → contract, as the rows are by default; the resource is the debt over the
    advance."""
    from beeone_app.ledger.report import structure

    return structure.declare(
        [("counterparty", "Counterparty"), ("contract", "Contract")],
        ["counterparty", "contract"],
        [("debt", "Debt / Advance", (("total", "Total Debt"), ("advance", "Advance")))],
    )


def _structured(columns, rows, filters):
    """The groups of the levels the user chose with their totals (the longest overdue of the group); the resources
    «one under another»."""
    from beeone_app.finance.report import levels
    from beeone_app.ledger.report import structure

    declared = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    measures = {c["fieldname"]: "sum" for c in columns if c.get("fieldtype") == "Currency"}
    measures.update(max_overdue_days="max", is_overdue="max")
    dimensions = {"counterparty": levels.link("counterparty", "Counterparty"), "contract": levels.link("contract", "Counterparty Contract")}
    columns, rows = levels.regroup(columns, rows, declared, settings, dimensions, measures)
    return structure.stack(columns, rows, declared, settings)


def execute(filters=None):
    """Calculate receivables aging into interval buckets (docs/взаєморозрахунки/звіт-дебіторка-за-термінами.md)."""
    validate_filters(filters)
    filters = frappe._dict(filters or {})
    columns = get_columns(filters)
    points = parse_intervals(filters.get("intervals"))
    as_of = getdate(filters.get("as_of_date") or today())
    field = "amount_currency" if filters.get("amount_in") == "Settlement Currency" else "amount"

    conditions = ["posting_date <= %(as_of)s"]
    values = {"as_of": as_of}
    for name in ("organization", "counterparty", "contract"):
        if filters.get(name):
            conditions.append(f"{name} = %(f_{name})s")
            values[f"f_{name}"] = filters[name]

    entries = frappe.db.sql(
        f"""select name, organization, counterparty, contract, settlement_document_type, settlement_document,
                   registrar_type, registrar, settlement_type, direction, posting_date, {field} as amount
            from `tabCustomer Settlements` where {" and ".join(conditions)}
            order by posting_date asc, creation asc""",
        values,
        as_dict=True,
    )

    contract_terms = {}
    contract_names = {e.contract for e in entries if e.contract}
    if contract_names:
        for c in frappe.get_all("Counterparty Contract", filters={"name": ["in", list(contract_names)]}, fields=["name", "payment_term_days"]):
            contract_terms[c.name] = c.payment_term_days or 0

    docs_by_key = {}
    payments_by_doc = {}
    unallocated_payments = {}
    advances_by_key = {}

    for e in entries:
        amt = abs(flt(e.amount))
        key = (e.counterparty, e.contract)
        if e.settlement_type == "advance":
            sign = 1 if e.direction == "receipt" else -1
            advances_by_key[key] = advances_by_key.get(key, 0.0) + (amt * sign)
            continue

        # debt
        if e.direction == "receipt":
            doc_name = e.settlement_document or e.registrar
            doc_type = e.settlement_document_type or e.registrar_type
            term = contract_terms.get(e.contract, 0)
            due_date = getdate(e.posting_date) + datetime.timedelta(days=term) if filters.get("aging_basis") != "Document Date" else getdate(e.posting_date)
            doc_entry = {
                "document": doc_name,
                "document_date": e.posting_date,
                "amount": amt,
                "paid": 0.0,
                "balance": amt,
                "due_date": due_date,
            }
            docs_by_key.setdefault(key, []).append(doc_entry)
        elif e.direction == "expense":
            if e.settlement_document:
                payments_by_doc[e.settlement_document] = payments_by_doc.get(e.settlement_document, 0.0) + amt
            else:
                unallocated_payments.setdefault(key, []).append(amt)

    # Match payments and bucket debts per (counterparty, contract)
    all_keys = set(docs_by_key.keys()) | set(advances_by_key.keys())
    rows = []

    for key in sorted(all_keys, key=lambda k: (k[0] or "", k[1] or "")):
        doc_list = docs_by_key.get(key, [])
        for d_item in doc_list:
            if d_item["document"] in payments_by_doc:
                p = payments_by_doc[d_item["document"]]
                d_item["paid"] += p
                d_item["balance"] = round(d_item["amount"] - d_item["paid"], 2)
        unalloc = unallocated_payments.get(key, [])
        for p_amt in unalloc:
            rem_p = p_amt
            for d_item in doc_list:
                if rem_p <= 0:
                    break
                open_bal = d_item["balance"]
                if open_bal > 0:
                    allocated = min(open_bal, rem_p)
                    d_item["paid"] = round(d_item["paid"] + allocated, 2)
                    d_item["balance"] = round(d_item["amount"] - d_item["paid"], 2)
                    rem_p = round(rem_p - allocated, 2)

        # Now bucket open debts
        not_due = 0.0
        buckets = [0.0] * len(points)
        max_overdue = 0
        has_overdue = False

        for d_item in doc_list:
            bal = d_item["balance"]
            if bal <= 0:
                continue
            due = d_item["due_date"]
            diff = (as_of - due).days
            if diff <= 0:
                not_due += bal
            else:
                has_overdue = True
                if diff > max_overdue:
                    max_overdue = diff
                # find interval
                assigned = False
                for i in range(len(points)):
                    if i < len(points) - 1:
                        if points[i] < diff <= points[i + 1]:
                            buckets[i] += bal
                            assigned = True
                            break
                    else:
                        if diff > points[i]:
                            buckets[i] += bal
                            assigned = True
                            break
                if not assigned:
                    buckets[-1] += bal

        total = round(not_due + sum(buckets), 2)
        advance = round(max(0.0, advances_by_key.get(key, 0.0)), 2)

        row = {
            "counterparty": key[0],
            "contract": key[1],
            "not_due": round(not_due, 2),
            "total": total,
            "advance": advance,
            "max_overdue_days": max_overdue,
            "is_overdue": 1 if has_overdue else 0,
        }
        for i, b_val in enumerate(buckets):
            row[f"bucket_{i + 1}"] = round(b_val, 2)

        if int(filters.get("only_overdue") or 0) and not has_overdue:
            continue
        if total or advance:
            rows.append(row)

    rows.sort(key=lambda r: r["total"], reverse=True)
    return _structured(columns, rows, filters)
