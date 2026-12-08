"""Widget «Дебіторка та кредиторка» of the manager desktop.

The open debt by documents as the report «Аналіз заборгованості за термінами» (receivables_aging) counts it on today:
the debt of every document of the register, the payments to the document, the other payments first in, first out
within the counterparty and the contract; the due date is the date of the document plus the payment term of the
contract; overdue is the debt with the due date before today. The receivables come from «Розрахунки з покупцями»
(Customer Settlements), the payables by the same rule from «Розрахунки з постачальниками» (Supplier Settlements).

The receivables by business line: the business line of the settlement document (the sales documents have it); by
manager: the responsible of the counterparty. The filter «Business line» applies to the receivables (the documents of
the suppliers have no business line).
"""

import datetime

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.desk_widgets import common

CUSTOMERS = "Customer Settlements"
SUPPLIERS = "Supplier Settlements"
REPORT = "Receivables Aging"
PAYABLES_REPORT = "Supplier Settlements Report"
SOON_DAYS = 7
MANAGER_ROWS = 5


def open_documents(register: str, as_of, organization=None) -> list:
    """The documents with an open debt on `as_of`: [{counterparty, contract, doctype, document, balance, due_date}]."""
    as_of = getdate(as_of)
    filters = [[register, "posting_date", "<=", str(as_of)]]
    if organization:
        filters.append([register, "organization", "=", organization])
    entries = frappe.get_list(
        register, filters=filters,
        fields=["counterparty", "contract", "settlement_document_type", "settlement_document", "registrar_type", "registrar",
                "settlement_type", "direction", "posting_date", "amount"],
        order_by="posting_date asc, creation asc", limit_page_length=0,
    )
    terms = {}
    contracts = list({e.contract for e in entries if e.contract})
    if contracts:
        for c in frappe.get_all("Counterparty Contract", filters={"name": ["in", contracts]}, fields=["name", "payment_term_days"]):
            terms[c.name] = c.payment_term_days or 0
    docs, paid_by_doc, unallocated = {}, {}, {}
    for e in entries:
        if e.settlement_type == "advance":
            continue
        amount = abs(flt(e.amount))
        key = (e.counterparty, e.contract)
        if e.direction == "receipt":
            docs.setdefault(key, []).append({
                "counterparty": e.counterparty, "contract": e.contract,
                "doctype": e.settlement_document_type or e.registrar_type, "document": e.settlement_document or e.registrar,
                "amount": amount, "paid": 0.0, "balance": amount,
                "due_date": getdate(e.posting_date) + datetime.timedelta(days=terms.get(e.contract, 0)),
            })
        elif e.settlement_document:
            paid_by_doc[e.settlement_document] = paid_by_doc.get(e.settlement_document, 0.0) + amount
        else:
            unallocated.setdefault(key, []).append(amount)
    result = []
    for key, items in docs.items():
        for item in items:
            if item["document"] in paid_by_doc:
                item["paid"] += paid_by_doc[item["document"]]
                item["balance"] = round(item["amount"] - item["paid"], 2)
        for payment in unallocated.get(key, []):
            for item in items:
                if payment <= 0:
                    break
                if item["balance"] > 0:
                    part = min(item["balance"], payment)
                    item["paid"] = round(item["paid"] + part, 2)
                    item["balance"] = round(item["amount"] - item["paid"], 2)
                    payment = round(payment - part, 2)
        result.extend(i for i in items if i["balance"] > 0)
    return result


def _business_lines(documents: list) -> dict:
    """{(doctype, name): business line} of the settlement documents that have a business line."""
    by_type, out = {}, {}
    for d in documents:
        if d["doctype"] and d["document"]:
            by_type.setdefault(d["doctype"], set()).add(d["document"])
    for doctype, names in by_type.items():
        if not frappe.db.exists("DocType", doctype) or not frappe.get_meta(doctype).has_field("business_line"):
            continue
        for name, line in frappe.get_all(doctype, filters={"name": ["in", list(names)]}, fields=["name", "business_line"], as_list=True):
            out[(doctype, name)] = line
    return out


def debts(options: dict) -> dict:
    frappe.has_permission(CUSTOMERS, "read", throw=True)
    today = common.today()
    organization = options.get("organization") or None
    docs = open_documents(CUSTOMERS, today, organization)
    lines = _business_lines(docs)
    for d in docs:
        d["business_line"] = lines.get((d["doctype"], d["document"])) or ""
    if options.get("business_line"):
        docs = [d for d in docs if d["business_line"] == options["business_line"]]
    total = flt(sum(d["balance"] for d in docs), 2)
    overdue = flt(sum(d["balance"] for d in docs if d["due_date"] < today), 2)

    by_line = {}
    for d in docs:
        by_line[d["business_line"]] = by_line.get(d["business_line"], 0.0) + d["balance"]
    names = common.titles("Business Line", by_line)
    parts = common.top_parts([{"key": k, "label": names.get(k) or _(common.NOT_SET), "value": flt(v, 2)} for k, v in by_line.items()])
    for part in parts:
        part["share"] = common.percent(part["value"], total)

    responsible = dict(frappe.get_all("Counterparty", filters={"name": ["in", list({d["counterparty"] for d in docs}) or [""]]},
                                      fields=["name", "responsible"], as_list=True))
    managers = {}
    for d in docs:
        row = managers.setdefault(responsible.get(d["counterparty"]) or "", [0.0, 0.0])
        row[0] += d["balance"]
        if d["due_date"] < today:
            row[1] += d["balance"]
    people = common.titles("Employee", managers)
    out = {
        "receivables": {"total": total, "overdue": overdue, "by_line": parts,
                        "managers": sorted(({"label": people.get(k) or _(common.NOT_SET), "total": flt(v[0], 2), "overdue": flt(v[1], 2)}
                                            for k, v in managers.items()), key=lambda r: -r["total"])[:MANAGER_ROWS]},
        "currency": common.currency(),
        "open": common.report_link(REPORT, {"as_of_date": today, "organization": organization}),
        "payables": payables(organization, today),
    }
    if not docs and not (out["payables"] and out["payables"]["total"]):
        out["empty"] = 1
    return out


def payables(organization, today) -> dict | None:
    """The payables by the due date: within 7 days, later, overdue (None without the right to read the register)."""
    if not frappe.has_permission(SUPPLIERS, "read"):
        return None
    docs = open_documents(SUPPLIERS, today, organization)
    soon = later = overdue = 0.0
    for d in docs:
        days = (d["due_date"] - today).days
        if days < 0:
            overdue += d["balance"]
        elif days <= SOON_DAYS:
            soon += d["balance"]
        else:
            later += d["balance"]
    total = flt(soon + later + overdue, 2)
    return {
        "total": total, "overdue": flt(overdue, 2), "soon": flt(soon, 2), "later": flt(later, 2),
        "open": common.report_link(PAYABLES_REPORT, {"period_from": today.replace(month=1, day=1), "period_to": today,
                                                     "organization": organization, "only_debt": 1}),
    }
