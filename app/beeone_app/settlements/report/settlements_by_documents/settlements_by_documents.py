"""VZR-009 report structure: Settlements By Documents (1C: «Розрахунки за документами»).

Defines the filter and column contract only; the per-document breakdown
(grouping organization -> counterparty -> contract -> settlement document,
FIFO distribution of payments in the by-contract mode, drill-down to payments)
belongs to the behavior tasks.
"""

from copy import deepcopy

FILTERS = [{'fieldname': 'period_from',
  'label': 'Period From',
  'fieldtype': 'Date',
  'reqd': 1},
 {'fieldname': 'period_to',
  'label': 'Period To',
  'fieldtype': 'Date',
  'reqd': 1,
  'default': 'Today'},
 {'fieldname': 'ledger_kind',
  'label': 'Settlements Kind',
  'fieldtype': 'Select',
  'options': 'Customers\nSuppliers',
  'default': 'Customers',
  'reqd': 1},
 {'fieldname': 'organization',
  'label': 'Organization',
  'fieldtype': 'Link',
  'options': 'Organization'},
 {'fieldname': 'counterparty',
  'label': 'Counterparty',
  'fieldtype': 'Link',
  'options': 'Counterparty'},
 {'fieldname': 'contract',
  'label': 'Contract',
  'fieldtype': 'Link',
  'options': 'Counterparty Contract'},
 {'fieldname': 'order_doctype',
  'label': 'Order Type',
  'fieldtype': 'Select',
  'options': '\nCustomer Order\nSupplier Order'},
 {'fieldname': 'order',
  'label': 'Order',
  'fieldtype': 'Dynamic Link',
  'options': 'order_doctype'},
 {'fieldname': 'settlement_type',
  'label': 'Settlement Type',
  'fieldtype': 'Select',
  'options': '\nDebt\nAdvance'},
 {'fieldname': 'amount_in',
  'label': 'Show In',
  'fieldtype': 'Select',
  'options': 'Settlement Currency\nAccounting Currency',
  'default': 'Accounting Currency',
  'reqd': 1},
 {'fieldname': 'only_open',
  'label': 'Only Open',
  'fieldtype': 'Check',
  'default': '1'}]

COLUMNS = [{'fieldname': 'document',
  'label': 'Document',
  'fieldtype': 'Dynamic Link',
  'width': 200,
  'options': 'document_type'},
 {'fieldname': 'document_type',
  'label': 'Document Type',
  'fieldtype': 'Data',
  'width': 140,
  'hidden': 1},
 {'fieldname': 'document_date',
  'label': 'Document Date',
  'fieldtype': 'Date',
  'width': 110},
 {'fieldname': 'document_amount',
  'label': 'Document Amount',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'paid',
  'label': 'Paid',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'balance',
  'label': 'Balance',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'due_date',
  'label': 'Due Date',
  'fieldtype': 'Date',
  'width': 110},
 {'fieldname': 'overdue_days',
  'label': 'Overdue Days',
  'fieldtype': 'Int',
  'width': 110}]


import datetime
import frappe
from frappe.utils import flt, getdate, nowdate


REPORT = "Settlements By Documents"
LINK_DIMENSIONS = {"organization": "Organization", "counterparty": "Counterparty", "contract": "Counterparty Contract"}
MEASURES = {"document_amount": "sum", "paid": "sum", "balance": "sum", "overdue_days": "max"}


def get_report_structure(filters=None):
    """The tab «Структура»: the documents in date order as they are by default; above them organization,
    counterparty and contract in the user's order. The resource is the document amount over the paid part."""
    from beeone_app.ledger.report import structure

    return structure.declare(
        [("organization", "Organization"), ("counterparty", "Counterparty"), ("contract", "Contract"),
         ("document", "Document")],
        ["document"],
        [("amount", "Amount", (("document_amount", "Document Amount"), ("paid", "Paid")))],
    )


def _structured(columns, rows, filters):
    """The groups of the levels the user chose with the documents under them in their date order (the document
    level is always the last); the resources «one under another»."""
    from beeone_app.finance.report import levels
    from beeone_app.ledger.report import structure

    declared = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    dimensions = {key: levels.link(key, doctype) for key, doctype in LINK_DIMENSIONS.items()}
    grouped_columns, grouped = levels.regroup(columns, rows, declared, settings, dimensions, MEASURES, detail="document")
    if grouped is rows:
        for row in rows:
            row.pop("organization", None)  # the rows by default stay as they were
    columns, rows = grouped_columns, grouped
    return structure.stack(columns, rows, declared, settings)


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    """Breakdown of settlements by documents (docs/взаєморозрахунки/звіт-за-документами.md)."""
    filters = frappe._dict(filters or {})
    columns = get_columns()
    start = filters.get("period_from") or filters.get("date_from")
    end = filters.get("period_to") or filters.get("date_to") or nowdate()
    if not (start and end):
        return columns, []
    start = getdate(start)
    end = getdate(end)

    table = "tabSupplier Settlements" if filters.get("ledger_kind") == "Suppliers" else "tabCustomer Settlements"
    field = "amount_currency" if filters.get("amount_in") == "Settlement Currency" else "amount"

    conditions = ["posting_date <= %(end)s"]
    values = {"end": end, "start": start}
    for name in ("organization", "counterparty", "contract"):
        if filters.get(name):
            conditions.append(f"{name} = %(f_{name})s")
            values[f"f_{name}"] = filters[name]
    if filters.get("settlement_type"):
        conditions.append("settlement_type = %(f_type)s")
        values["f_type"] = filters["settlement_type"].lower()

    entries = frappe.db.sql(
        f"""select name, organization, counterparty, contract, settlement_document_type, settlement_document,
                   registrar_type, registrar, settlement_type, direction, posting_date, {field} as amount
            from `{table}` where {" and ".join(conditions)} order by posting_date asc, creation asc""",
        values,
        as_dict=True,
    )

    docs_by_contract = {}
    payments_by_doc = {}
    unallocated_payments = {}

    contract_terms = {}
    contract_names = {e.contract for e in entries if e.contract}
    if contract_names:
        for c in frappe.get_all("Counterparty Contract", filters={"name": ["in", list(contract_names)]}, fields=["name", "payment_term_days"]):
            contract_terms[c.name] = c.payment_term_days or 0

    for e in entries:
        amt = abs(flt(e.amount))
        key = (e.counterparty, e.contract)
        if e.direction == "receipt" and e.settlement_type == "debt":
            doc_name = e.settlement_document or e.registrar
            doc_type = e.settlement_document_type or e.registrar_type
            doc_entry = {
                "document": doc_name,
                "document_type": doc_type,
                "document_date": e.posting_date,
                "organization": e.organization,
                "counterparty": e.counterparty,
                "contract": e.contract,
                "document_amount": amt,
                "paid": 0.0,
                "balance": amt,
                "due_date": None,
                "overdue_days": 0,
            }
            term = contract_terms.get(e.contract, 0)
            doc_entry["due_date"] = getdate(e.posting_date) + datetime.timedelta(days=term)
            docs_by_contract.setdefault(key, []).append(doc_entry)
        elif e.direction == "expense" and e.settlement_type == "debt":
            if e.settlement_document:
                payments_by_doc[e.settlement_document] = payments_by_doc.get(e.settlement_document, 0.0) + amt
            else:
                unallocated_payments.setdefault(key, []).append(amt)

    all_rows = []
    for key, doc_list in docs_by_contract.items():
        for d_item in doc_list:
            if d_item["document"] in payments_by_doc:
                p = payments_by_doc[d_item["document"]]
                d_item["paid"] += p
                d_item["balance"] = round(d_item["document_amount"] - d_item["paid"], 2)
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
                    d_item["balance"] = round(d_item["document_amount"] - d_item["paid"], 2)
                    rem_p = round(rem_p - allocated, 2)
        all_rows.extend(doc_list)

    for r in all_rows:
        if r["balance"] > 0 and r["due_date"]:
            diff = (end - getdate(r["due_date"])).days
            r["overdue_days"] = max(0, diff) if diff > 0 else 0
        else:
            r["overdue_days"] = 0

    only_open = int(filters.get("only_open") if filters.get("only_open") is not None else 1)
    if only_open:
        all_rows = [r for r in all_rows if r["balance"] != 0]

    all_rows.sort(key=lambda r: (r["document_date"] or getdate("1900-01-01"), r["document"] or ""))
    return _structured(columns, all_rows, filters)
