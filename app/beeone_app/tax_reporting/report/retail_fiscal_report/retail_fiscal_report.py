"""Independent reconciliation of Z reports, receipts, tax book and summary invoices."""

from copy import deepcopy

REPORT = "Retail Fiscal Report"

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "date_from", "label": "Date From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "date_to", "label": "Date To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "pos_register", "label": "POS Register", "fieldtype": "Link",
     "options": "POS Register"},
    {"fieldname": "only_differences", "label": "Show Differences Only", "fieldtype": "Check",
     "default": 0},
]

COLUMNS = [
    {"fieldname": "z_report_no", "label": "Z Report No", "fieldtype": "Data", "width": 120},
    {"fieldname": "z_sell_cash", "label": "Sold In Cash (Z)", "fieldtype": "Currency",
     "precision": "2", "width": 130},
    {"fieldname": "z_sell_card", "label": "Sold By Card (Z)", "fieldtype": "Currency",
     "precision": "2", "width": 130},
    {"fieldname": "z_returns", "label": "Returned (Z)", "fieldtype": "Currency",
     "precision": "2", "width": 120},
    {"fieldname": "sell_receipts", "label": "Sold By Receipts", "fieldtype": "Currency",
     "precision": "2", "width": 130},
    {"fieldname": "return_receipts", "label": "Returned By Receipts", "fieldtype": "Currency",
     "precision": "2", "width": 130},
    {"fieldname": "z_difference", "label": "Z / Receipts Difference", "fieldtype": "Currency",
     "precision": "2", "width": 140},
    {"fieldname": "offline_pending", "label": "Offline Receipts Not Sent", "fieldtype": "Int",
     "width": 130},
    {"fieldname": "service_in", "label": "Cash Deposit", "fieldtype": "Currency",
     "precision": "2", "width": 120},
    {"fieldname": "service_out", "label": "Cash Collection", "fieldtype": "Currency",
     "precision": "2", "width": 120},
    {"fieldname": "book_income", "label": "In Income Book", "fieldtype": "Currency",
     "precision": "2", "width": 130},
    {"fieldname": "summary_invoice_base", "label": "In Summary Tax Invoice",
     "fieldtype": "Currency", "precision": "2", "width": 140},
    {"fieldname": "book_difference", "label": "Book / Z Difference", "fieldtype": "Currency",
     "precision": "2", "width": 140},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


# the tab «Структура»: the shifts by POS register (the order of the report) or under the levels the user chooses
DIMENSIONS = (("pos_register", "POS Register"), ("day", "Date"), ("organization", "Organization"))
RESOURCES = (
    ("z_sold", "Sold (Z)", (("z_sell_cash", "Sold In Cash (Z)"), ("z_sell_card", "Sold By Card (Z)"))),
    ("returned", "Returned", (("z_returns", "Returned (Z)"), ("return_receipts", "Returned By Receipts"))),
    ("service", "Service Operations", (("service_in", "Cash Deposit"), ("service_out", "Cash Collection"))),
    ("book", "Income Book", (("book_income", "In Income Book"), ("summary_invoice_base", "In Summary Tax Invoice"))),
)
MEASURES = (
    "z_sell_cash", "z_sell_card", "z_returns", "sell_receipts", "return_receipts", "z_difference", "offline_pending",
    "service_in", "service_out", "book_income", "summary_invoice_base", "book_difference", "cards_in_transit",
)


def get_report_structure(filters=None):
    """The tab «Структура»: the shifts by POS register (default) or under the levels the user chooses; the resources
    are the pairs Z / receipts, deposit / collection, book / summary invoice one under another."""
    from beeone_app.ledger.report import structure

    return structure.declare(DIMENSIONS, ["pos_register"], RESOURCES)


def _regroup(rows, levels):
    """The shifts under the levels the user chose, with the totals of every group."""
    import frappe
    from beeone_app.ledger.report import structure

    dimensions = {
        "pos_register": (lambda r: r["pos_register"] or "", lambda r: r["pos_register"] or ""),
        "day": (lambda r: r["posting_date"], lambda r: frappe.utils.formatdate(r["posting_date"], "dd.mm.yyyy")),
        "organization": (lambda r: r["organization"] or "", lambda r: r["organization"] or ""),
    }
    return structure.regroup(rows, levels, dimensions, dict.fromkeys(MEASURES, "sum"), label_field="z_report_no", detail=True)


def execute(filters=None):
    """Reconcile independent Z totals, fiscal documents and tax book movements."""
    import frappe
    from frappe.utils import getdate, flt, cint

    filters = frappe._dict(filters or {})
    conditions = {}
    for key in ("organization", "pos_register"):
        if filters.get(key):
            conditions[key] = filters[key]
    if filters.date_from and filters.date_to:
        if getdate(filters.date_from) > getdate(filters.date_to):
            frappe.throw(frappe._("Invalid reporting period"))
        conditions["posting_date"] = ["between", [filters.date_from, filters.date_to]]
    elif filters.date_from:
        conditions["posting_date"] = [">=", filters.date_from]
    elif filters.date_to:
        conditions["posting_date"] = ["<=", filters.date_to]
    shifts = frappe.get_list("POS Shift", filters=conditions,
        fields=["name", "shift_id", "z_report_no", "organization", "pos_register", "posting_date",
                "sell_cash", "sell_card", "return_cash", "return_card", "service_in", "service_out", "retail_report"],
        order_by="pos_register, posting_date, name", limit_page_length=0)
    if not shifts:
        return get_columns(), []
    names = [r.name for r in shifts]
    facts = {r.name: dict(sell=0.0, returns=0.0, pending=0, sources=set()) for r in shifts}
    source_shift = {}
    for doctype, measure in (("POS Receipt", "sell"), ("POS Return", "returns")):
        for doc in frappe.get_list(doctype, filters={"shift": ["in", names], "docstatus": ["!=", 2]},
            fields=["name", "shift", "receipt_status", "document_amount"], limit_page_length=0):
            fact = facts[doc.shift]
            source_shift[(doctype, doc.name)] = doc.shift
            if doc.receipt_status in ("fiscalized", "returned"):
                fact[measure] += flt(doc.document_amount)
            if doc.receipt_status == "offline_pending":
                fact["pending"] += 1
    books = {}
    for org in sorted({r.organization for r in shifts}):
        for entry in frappe.get_list("Tax Book Entry", filters={"organization": org, "entry_kind": "income"},
            fields=["source_document_type", "source_document", "amount"], limit_page_length=0):
            key = (entry.source_document_type, entry.source_document)
            shift = source_shift.get(key)
            if shift:
                books[shift] = books.get(shift, 0) + flt(entry.amount)
    invoice_bases = {}
    report_shifts = {}
    for shift in shifts:
        if shift.retail_report:
            report_shifts.setdefault(shift.retail_report, []).append(shift.name)
    for org in sorted({r.organization for r in shifts}):
        for name in frappe.get_list("Tax Invoice", filters={"organization": org, "docstatus": 1,
                                    "tax_invoice_kind": "summary"}, pluck="name", limit_page_length=0):
            invoice = frappe.get_doc("Tax Invoice", name)
            for basis in invoice.bases:
                linked = source_shift.get((basis.document_type, basis.document))
                targets = [linked] if linked else report_shifts.get(basis.document, [])
                # A report spanning multiple shifts is shown once, avoiding duplicate invoice totals.
                if targets:
                    target = sorted(targets)[0]
                    invoice_bases[target] = invoice_bases.get(target, 0) + flt(basis.document_amount) - flt(basis.document_vat)
    rows = []
    for shift in shifts:
        fact = facts[shift.name]
        cash, card = flt(shift.sell_cash), flt(shift.sell_card)
        returns = flt(shift.return_cash) + flt(shift.return_card)
        z_net = cash + card - returns
        diff = flt(z_net - fact["sell"] + fact["returns"], 2)
        book = flt(books.get(shift.name, 0), 2)
        book_diff = flt(book - z_net, 2)
        if cint(filters.only_differences) and not (diff or book_diff or fact["pending"]):
            continue
        rows.append(dict(organization=shift.organization, pos_register=shift.pos_register,
            posting_date=shift.posting_date, shift=shift.name, z_report_no=shift.z_report_no or shift.shift_id,
            z_sell_cash=cash, z_sell_card=card, z_returns=returns,
            sell_receipts=flt(fact["sell"], 2), return_receipts=flt(fact["returns"], 2),
            z_difference=diff, offline_pending=fact["pending"], service_in=flt(shift.service_in),
            service_out=flt(shift.service_out), book_income=book,
            summary_invoice_base=flt(invoice_bases.get(shift.name, 0), 2), book_difference=book_diff,
            cards_in_transit=flt(card - flt(shift.return_card), 2)))
    from beeone_app.ledger.report import structure

    report = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    levels = structure.chosen_levels(report, settings)
    if levels:
        rows = _regroup(rows, levels)
    return structure.stack(get_columns(), rows, report, settings)
