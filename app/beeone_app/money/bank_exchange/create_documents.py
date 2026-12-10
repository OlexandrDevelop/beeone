# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Creation of the documents from the bank statement lines (GRO-287).
Source of truth: docs/гроші/обмін-з-банком.md, "Алгоритм завантаження", step 4; parameters `auto_post`,
`create_counterparties`, `matched_only`.

`create_documents(names, auto_post, create_counterparties, matched_only)`: a line `matched` (and `new` when
`matched_only` is off) becomes a draft `Bank Receipt` (amount > 0) or `Bank Payment` (amount < 0) with one row of the
payment details for the whole amount; the line becomes `posted`. With `auto_post` the document is posted; a posting
error leaves the draft, goes to the line and to the `Exchange Log`, and does not stop the others. An error of one line
(`error_message`, state unchanged) does not stop the others either.
"""

import json

import frappe
from frappe.utils import cint, flt, nowtime

LINE = "Bank Statement Line"
DOCUMENT_BY_SIGN = {1: "Bank Receipt", -1: "Bank Payment"}
DETAILS = {"Bank Receipt": "Bank Receipt Payment Detail", "Bank Payment": "Bank Payment Detail"}
# predefined cash flow item of the operation kind; `other` depends on the sign
ITEM_BY_KIND = {
    "customer_payment": "customer_receipts",
    "supplier_payment": "supplier_payments",
    "tax_payment": "taxes",
    "payroll": "payroll",
    "from_acquirer": "acquiring",
    "from_delivery_service": "customer_receipts",
    "pfu_reimbursement": "other_receipts",
}
OTHER_ITEM = {"Bank Receipt": "other_receipts", "Bank Payment": "other_payments"}
DEFAULT_PURPOSE = "Платіж за випискою банку"
# «Банківська виписка»: the header fields the manual allocation of the line may give (those of the kind stay on save)
ALLOCATION_FIELDS = (
    "income_expense_item",
    "business_line",
    "cash_box",
    "loan",
    "loan_contract",
    "other_contract",
    "acquiring_terminal",
    "payroll_sheet",
    "currency_account",
    "comment",
)
EDRPOU_LENGTH = 8
RNOKPP_LENGTH = 10


def create_documents(names, auto_post=False, create_counterparties=False, matched_only=True):
    """Returns {"created_documents": n, "errors": e, "documents": [...], "error_rows": [{"line", "message"}]}."""
    auto_post = cint(auto_post)
    result = {"created_documents": 0, "errors": 0, "documents": [], "error_rows": []}
    if auto_post:
        _check_can_post()
    states = ["matched"] if cint(matched_only) else ["matched", "new"]
    lines = frappe.get_all(
        LINE,
        filters={"name": ["in", list(names or [])], "line_state": ["in", states]},
        pluck="name",
        order_by="operation_date, name",
    )
    for name in lines:
        _process(name, auto_post, cint(create_counterparties), result)
    return result


def _check_can_post():
    user = frappe.session.user
    if user == "Administrator" or "Проводити документи гроші" in frappe.get_roles(user):
        return
    if not (frappe.has_permission("Bank Receipt", "submit") and frappe.has_permission("Bank Payment", "submit")):
        frappe.throw("Немає права проводити документи", frappe.PermissionError)


def _process(name, auto_post, create_counterparties, result):
    from beeone_app.money.doctype.bank_statement_line.bank_statement_line_form import clear_error, set_error

    point = "bank_create_document"
    frappe.db.savepoint(point)
    try:
        line = frappe.get_doc(LINE, name)
        if create_counterparties and not line.counterparty:
            if not _create_counterparty(line):
                return  # no code: no counterparty, the line stays `new` without a document
        doc = _build(line)
        doc.insert(ignore_permissions=True)
    except Exception as e:
        frappe.db.rollback(save_point=point)
        _fail(name, _message(e), result, set_error)
        return

    values = {"document_type": doc.doctype, "document": doc.name, "line_state": "posted"}
    frappe.db.set_value(LINE, name, values)
    clear_error(name)
    result["created_documents"] += 1
    result["documents"].append(doc.name)
    if auto_post:
        _post(doc, name, result, set_error)


def _post(doc, line_name, result, set_error):
    point = "bank_post_document"
    frappe.db.savepoint(point)
    try:
        doc.submit()
    except Exception as e:
        frappe.db.rollback(save_point=point)
        _fail(line_name, _message(e), result, set_error)


def _fail(line_name, message, result, set_error):
    set_error(line_name, message)
    result["errors"] += 1
    result["error_rows"].append({"line": line_name, "message": message})


def _message(exc):
    return str(exc) or exc.__class__.__name__


# --- the document ----------------------------------------------------------------------------------------------------


def _build(line):
    amount = flt(line.amount, 2)
    if amount == 0:
        frappe.throw("Сума рядка виписки не може бути нульовою")
    doctype = DOCUMENT_BY_SIGN[1 if amount > 0 else -1]
    meta = frappe.get_meta(doctype)
    organization = _organization(line)
    allocation = allocation_of(line)
    kind = _kind(line, meta, allocation.get("operation_kind"))
    total = abs(amount)

    doc = frappe.new_doc(doctype)
    doc.update(
        {
            "organization": organization,
            "bank_account": line.bank_account,
            "posting_date": line.operation_date,
            "posting_time": nowtime(),
            "operation_kind": kind,
            "currency": line.currency,
            "exchange_rate": 1.0,
            "exchange_multiplicity": 1,
            "counterparty": line.counterparty or None,
            "bank_document_number": line.bank_document_number,
            "payment_purpose": line.payment_purpose or (DEFAULT_PURPOSE if doctype == "Bank Payment" else None),
            "document_amount": total,
            "cash_flow_item": allocation.get("cash_flow_item") or _cash_flow_item(kind, doctype),
            "statement_line": line.name,
        }
    )
    _apply_rate(doc)
    if kind == "from_acquirer":
        doc.acquiring_terminal = _terminal(line)
    if kind == "pfu_reimbursement" and line.suggested_document_type == "Sick Leave":
        doc.sick_leave = line.suggested_document
    for fieldname in ALLOCATION_FIELDS:
        if allocation.get(fieldname) and meta.has_field(fieldname):
            doc.set(fieldname, allocation[fieldname])
    if kind == "other" and meta.has_field("business_line") and not doc.get("business_line"):
        from beeone_app.money.doctype.cash_payment.cash_payment_form import main_business_line

        doc.business_line = main_business_line()
    if kind == "from_delivery_service":
        # T-2788: the breakdown by the waybills of the purpose; the cash flow item and the contract are those of the setting
        from beeone_app.delivery import recognition

        result = recognition.fill_receipt(doc, line)
        item = frappe.db.get_value("Delivery Service Setting", frappe.db.get_value("Express Waybill", result["rows"][0]["waybill"], "setting"), "cash_flow_item")
        if item and not allocation.get("cash_flow_item"):
            doc.cash_flow_item = item
        return doc
    rows = [row for row in allocation.get("rows") or [] if flt(row.get("amount"), 2) > 0]
    if rows:
        for row in rows:
            doc.append("payment_details", _allocated_detail(line, doctype, row))
    else:
        doc.append("payment_details", _detail(line, doctype, total))
    return doc


def allocation_of(line):
    """The manual allocation of the line («Банківська виписка»): a dict, empty when there is none."""
    raw = line.get("allocation") if frappe.get_meta(LINE).has_field("allocation") else None
    if not raw:
        return {}
    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _allocated_detail(line, doctype, row):
    """A row of the manual allocation: its contract, settlement document (or invoice) and amount."""
    amount = flt(row.get("amount"), 2)
    detail = {
        "contract": row.get("contract") or line.contract,
        "settlement_type": "advance",
        "settlement_rate": 1.0,
        "settlement_multiplicity": 1,
        "settlement_amount": amount,
        "payment_amount": amount,
        "vat_amount": 0,
    }
    document_type, document = row.get("document_type"), row.get("document")
    if document_type and document:
        if document_type in _select_options(DETAILS[doctype], "invoice_type"):
            detail.update(invoice_type=document_type, invoice=document, settlement_type="debt")
        elif document_type in _select_options(DETAILS[doctype], "settlement_document_type"):
            detail.update(settlement_document_type=document_type, settlement_document=document, settlement_type="debt")
    return detail


def _organization(line):
    owner = frappe.db.get_value("Bank Account", line.bank_account, ["owner", "owner_type"], as_dict=True) or {}
    if owner.get("owner_type") != "organization" or not owner.get("owner"):
        frappe.throw("Рахунок рядка виписки не належить організації")
    return owner["owner"]


def _kind(line, meta, chosen=None):
    """The kind chosen by hand, else the suggested one; `other` for an unrecognized line or a kind the document does not
    have."""
    kind = chosen or line.suggested_kind or "other"
    options = (meta.get_field("operation_kind").options or "").split("\n")
    return kind if kind in options else "other"


def _cash_flow_item(kind, doctype):
    from beeone_app.money.data.cash_flow_items import get_predefined

    if kind not in ITEM_BY_KIND:
        found = _form_default_item(kind, doctype)
        if found:
            return found
    predefined_id = ITEM_BY_KIND.get(kind) or OTHER_ITEM[doctype]
    try:
        return get_predefined(predefined_id)
    except KeyError:
        pass
    from beeone_app.money.install import create_cash_flow_items

    create_cash_flow_items()
    try:
        return get_predefined(predefined_id)
    except KeyError:
        frappe.throw(f"Немає предвизначеної статті руху коштів «{predefined_id}»")


def _form_default_item(kind, doctype):
    """The item the form of the document gives to the kind (collection, cash withdrawal, loans…)."""
    if doctype == "Bank Receipt":
        from beeone_app.money.doctype.bank_receipt.bank_receipt_form import default_cash_flow_item
    else:
        from beeone_app.money.doctype.bank_payment.bank_payment_form import default_cash_flow_item
    try:
        return default_cash_flow_item(kind)
    except Exception:
        return None


def _apply_rate(doc):
    from beeone_app.money.doctype.bank_receipt import bank_receipt_form

    found = bank_receipt_form.get_rate(doc.currency, str(doc.posting_date)[:10])
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found


def _terminal(line):
    return frappe.db.get_value(
        "Acquiring Terminal",
        {"acquirer": line.counterparty, "bank_account": line.bank_account, "is_inactive": 0, "deletion_mark": 0},
        "name",
    )


def _detail(line, doctype, total):
    """One row for the whole amount: the contract of the line, the settlement document or invoice it suggests."""
    row = {
        "contract": line.contract,
        "settlement_type": "advance",
        "settlement_rate": 1.0,
        "settlement_multiplicity": 1,
        "settlement_amount": total,
        "payment_amount": total,
        "vat_amount": 0,
    }
    if line.suggested_document and line.suggested_document_type:
        options = _select_options(DETAILS[doctype], "settlement_document_type")
        invoices = _select_options(DETAILS[doctype], "invoice_type")
        if line.suggested_document_type in invoices:
            row.update(invoice_type=line.suggested_document_type, invoice=line.suggested_document)
            row["settlement_type"] = "debt"
        elif line.suggested_document_type in options:
            row.update(settlement_document_type=line.suggested_document_type, settlement_document=line.suggested_document)
            row["settlement_type"] = "debt"
    return row


def _select_options(doctype, fieldname):
    return (frappe.get_meta(doctype).get_field(fieldname).options or "").split("\n")


# --- the counterparty ------------------------------------------------------------------------------------------------


def _create_counterparty(line):
    """Creates the counterparty of the line by its EDRPOU / RNOKPP. Returns its name, None when there is no valid code."""
    code = (line.counterparty_code or "").strip()
    invalid = line.get("code_invalid") if frappe.get_meta(LINE).has_field("code_invalid") else 0
    if not code or cint(invalid):
        return None
    name = (line.counterparty_name or "").strip() or code
    is_person = len(code) == RNOKPP_LENGTH
    incoming = flt(line.amount) > 0
    doc = frappe.get_doc(
        {
            "doctype": "Counterparty",
            "counterparty_name": name,
            "counterparty_kind": "individual" if is_person else "legal_entity",
            "itn" if is_person else "edrpou": code,
            "is_customer": 1 if incoming else 0,
            "is_supplier": 0 if incoming else 1,
        }
    ).insert(ignore_permissions=True)
    _create_bank_account(doc.name, line)
    frappe.db.set_value(LINE, line.name, "counterparty", doc.name)
    line.counterparty = doc.name
    return doc.name


def _create_bank_account(counterparty, line):
    """The IBAN of the line into the bank accounts of the counterparty; needs the bank, found by the MFO inside the IBAN."""
    iban = "".join((line.counterparty_iban or "").split()).upper()
    if not iban:
        return
    bank = frappe.db.get_value("Bank", {"mfo": iban[4:10]}, "name") if len(iban) >= 10 else None
    if not bank:
        return
    frappe.get_doc(
        {
            "doctype": "Bank Account",
            "owner_type": "counterparty",
            "owner_doctype": "Counterparty",
            "owner": counterparty,
            "iban": iban,
            "bank": bank,
            "currency": line.currency,
            "title": iban,
        }
    ).insert(ignore_permissions=True)
