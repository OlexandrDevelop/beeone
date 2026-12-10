# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Recognition of the bank statement lines (GRO-286).
Source of truth: docs/гроші/обмін-з-банком.md, "Алгоритм завантаження", step 3 (sub-steps 1-5).

`recognize_lines(names=None, bank_account=None)` processes the lines in state `new`; `recognize_line(line)` one line.
Found: `counterparty`, `contract`, `suggested_kind`, `suggested_document_type` + `suggested_document`.
T-2596: a receipt from the Pension Fund is «Відшкодування від ПФУ»; its suggested document is the sick leave it pays
(beeone_app.payroll.pfu_settlements).
A line with a counterparty and a kind becomes `matched`; otherwise it stays `new`.
A manually chosen counterparty is never replaced. An error in one line does not stop the others.
Creation of the documents is GRO-287.
"""

import re

import frappe
from frappe.utils import cint, flt, getdate

from beeone_app.payroll import pfu_settlements

LINE = "Bank Statement Line"
CONTRACT = "Counterparty Contract"

CONTRACT_RE = re.compile(r"[Дд]оговір\s*№\s*(\S+)(?:\s+від\s+(\d{1,2}\.\d{1,2}\.\d{4}))?")
DOCUMENT_RE = re.compile(r"(рахунок|накладн\w*)\s*(?:на\s+оплату\s*)?№\s*(\S+)", re.IGNORECASE)
PAYROLL_RE = re.compile(r"відомост\w*\s*№\s*(\S+)", re.IGNORECASE)
TRAILING = ".,;:)("

CUSTOMER, SUPPLIER = "customer", "supplier"
CONTRACT_KIND = {CUSTOMER: "with_customer", SUPPLIER: "with_supplier"}
SIDE_OF_CONTRACT = {value: key for key, value in CONTRACT_KIND.items()}
SETTLEMENTS = {CUSTOMER: "Customer Settlements", SUPPLIER: "Supplier Settlements"}
# "рахунок № …" is an invoice for payment, "накладна № …" a shipment / receipt; supplier documents also carry the supplier's number
INVOICES = {CUSTOMER: (("Sales Invoice for Payment", None),), SUPPLIER: (("Supplier Invoice for Payment", "supplier_number"),)}
SHIPMENTS = {CUSTOMER: (("Sales Shipment", None), ("Service Act", None)), SUPPLIER: (("Purchase Receipt", "supplier_number"),)}
# the Treasury accounts of Ukraine carry the bank code 899998 in the IBAN (UAkk 899998 ...)
TREASURY_IBAN = re.compile(r"^UA\d{2}899998")
TREASURY_NAME = re.compile(r"казначейств|\bДПС\b|податков\w+ (?:служб|інспекц)|\bДФС\b", re.IGNORECASE)


def recognize_lines(names=None, bank_account=None):
    """Recognize the lines in state `new` (all, or the given names, or those of a bank account)."""
    filters = {"line_state": "new"}
    if names is not None:
        filters["name"] = ["in", list(names)]
    if bank_account:
        filters["bank_account"] = bank_account
    result = {"recognized": 0, "unrecognized": 0, "failed": 0}
    for name in frappe.get_all(LINE, filters=filters, pluck="name", order_by="operation_date, name"):
        point = "bank_recognize_line"
        frappe.db.savepoint(point)
        try:
            state = recognize_line(name)
        except Exception:
            frappe.db.rollback(save_point=point)
            frappe.log_error(title="Bank Statement Line recognition: " + name)
            result["failed"] += 1
            continue
        result["recognized" if state == "matched" else "unrecognized"] += 1
    return result


def recognize_line(line):
    """Recognize one line; returns its state. Lines that are not `new` are not changed."""
    line = frappe.get_doc(LINE, line) if isinstance(line, str) else line
    if line.line_state != "new":
        return line.line_state
    account = frappe.db.get_value("Bank Account", line.bank_account, ["owner", "owner_type"], as_dict=True) or {}
    organization = account.get("owner") if account.get("owner_type") == "organization" else None

    # T-2788: a transfer of a delivery service (its numbers of waybills in the purpose) goes before the general rules
    delivery = _delivery_transfer(line, organization)
    if delivery:
        return _store_delivery(line, delivery)

    # a counterparty chosen by hand has priority
    counterparty = line.counterparty or find_counterparty(line)
    if pfu_settlements.is_pfu_payment(line, counterparty, organization):
        counterparty = counterparty or pfu_settlements.pfu_counterparty(organization)
        claim = pfu_settlements.find_claim(line, organization)
        contract, kind = None, pfu_settlements.KIND if counterparty else None
        document_type, document = ("Sick Leave", claim) if claim else (None, None)
    else:
        contract = find_contract(line, counterparty, organization) if counterparty else None
        document_type, document = find_document(line, counterparty, contract, organization) if contract else (None, None)
        kind = find_kind(line, counterparty, contract)

    values = {
        "counterparty": counterparty,
        "contract": contract,
        "suggested_kind": kind,
        "suggested_document_type": document_type,
        "suggested_document": document,
    }
    if counterparty and kind:
        values["line_state"] = "matched"
    frappe.db.set_value(LINE, line.name, values)
    line.update(values)
    return line.line_state


# --- 0. the transfer of a delivery service (T-2788) -------------------------------------------------------------------


def _delivery_transfer(line, organization):
    """docs/доставка/гроші-і-проводки.md, «Розпізнавання у банківській виписці»: None when the payer is not a delivery service."""
    if not frappe.db.exists("DocType", "Express Waybill"):
        return None
    from beeone_app.delivery import recognition

    return recognition.recognize(line, organization)


def _store_delivery(line, result):
    values = {"counterparty": result["counterparty"], "contract": result["contract"], "recognition_note": result["note"] or None,
              "suggested_kind": None, "suggested_document_type": None, "suggested_document": None}
    if result["ok"]:
        values.update(suggested_kind="from_delivery_service", suggested_document_type="Express Waybill",
                      suggested_document=result["rows"][0]["waybill"], line_state="matched")
    frappe.db.set_value(LINE, line.name, values)
    line.update(values)
    return line.line_state


# --- 1. counterparty -------------------------------------------------------------------------------------------------


def find_counterparty(line):
    """By code, then by IBAN, then by exact name. A step with several matches gives nothing (ambiguous): the next one runs."""
    for step in (_by_code, _by_iban, _by_name):
        found = step(line)
        if len(found) == 1:
            return found[0]
    return None


def _flag(line, fieldname):
    return cint(line.get(fieldname)) if frappe.get_meta(LINE).has_field(fieldname) else None


def _by_code(line):
    code = (line.counterparty_code or "").strip()
    if not code or _flag(line, "code_invalid") or (_flag(line, "code_invalid") is None and not _valid_code(code)):
        return []
    return frappe.get_all(
        "Counterparty",
        filters={"deletion_mark": 0, "is_group": 0},
        or_filters={"edrpou": code, "itn": code},
        pluck="name",
        limit=2,
    )


def _valid_code(code):
    from beeone_app.core.localization import validate_edrpou, validate_rnokpp

    return _is_valid(validate_rnokpp if len(code) == 10 else validate_edrpou, code)


def _valid_iban(iban):
    from beeone_app.core.localization import validate_iban

    return _is_valid(validate_iban, iban)


def _is_valid(validator, value):
    log = len(frappe.local.message_log or [])
    try:
        validator(value)
        return True
    except Exception:
        return False
    finally:
        del frappe.local.message_log[log:]


def _clean_iban(iban):
    return re.sub(r"\s+", "", iban or "").upper()


def _by_iban(line):
    iban = _clean_iban(line.counterparty_iban)
    if not iban or _flag(line, "iban_invalid") or (_flag(line, "iban_invalid") is None and not _valid_iban(iban)):
        return []
    owners = frappe.get_all(
        "Bank Account",
        filters={"owner_type": "counterparty", "iban": iban, "deletion_mark": 0},
        pluck="owner",
    )
    found = sorted(set(owners))
    if not found:
        return []
    return frappe.get_all("Counterparty", filters={"name": ["in", found], "deletion_mark": 0}, pluck="name", limit=2)


def _by_name(line):
    name = re.sub(r"\s+", " ", (line.counterparty_name or "").strip()).lower()
    if not name:
        return []
    rows = frappe.db.sql(
        """select name from `tabCounterparty`
        where deletion_mark = 0 and is_group = 0
        and lower(trim(regexp_replace(counterparty_name, '\\s+', ' ', 'g'))) = %s limit 2""",
        (name,),
    )
    return [row[0] for row in rows]


# --- 2. contract -----------------------------------------------------------------------------------------------------


def _roles(counterparty):
    return frappe.db.get_value("Counterparty", counterparty, ["is_customer", "is_supplier"], as_dict=True) or {}


def _side_by_roles(line, counterparty):
    """Customer or supplier side of a counterparty by its roles: a receipt prefers customer, a payment prefers supplier."""
    roles = _roles(counterparty)
    order = (CUSTOMER, SUPPLIER) if flt(line.amount) > 0 else (SUPPLIER, CUSTOMER)
    for side in order:
        if roles.get("is_" + side):
            return side
    return None


def find_contract(line, counterparty, organization):
    base = {"counterparty": counterparty, "deletion_mark": 0}
    if organization:
        base["organization"] = organization
    match = CONTRACT_RE.search(line.payment_purpose or "")
    if match:
        number = match.group(1).rstrip(TRAILING)
        found = [
            row
            for row in frappe.get_all(CONTRACT, filters=base, fields=["name", "contract_number", "contract_date"])
            if (row.contract_number or "").strip().lower() == number.lower()
        ]
        if len(found) > 1 and match.group(2):
            day = _parse_date(match.group(2))
            found = [row for row in found if day and row.contract_date and getdate(row.contract_date) == day] or found
        if len(found) == 1:
            return found[0].name
    side = _side_by_roles(line, counterparty)
    if not side:
        return None
    operation_date = getdate(line.operation_date)
    active = [
        row.name
        for row in frappe.get_all(
            CONTRACT, filters={**base, "contract_kind": CONTRACT_KIND[side]}, fields=["name", "valid_until"]
        )
        if not row.valid_until or getdate(row.valid_until) >= operation_date
    ]
    return active[0] if len(active) == 1 else None


def _parse_date(text):
    day, month, year = (int(part) for part in text.split("."))
    try:
        return getdate(f"{year:04d}-{month:02d}-{day:02d}")
    except Exception:
        return None


# --- 3. settlement document ------------------------------------------------------------------------------------------


def _same_number(name, number):
    if name == number:
        return True
    tail = re.findall(r"\d+", name or "")
    return bool(number.isdigit() and tail and tail[-1].lstrip("0") == number.lstrip("0"))


def _contract_side(contract):
    return SIDE_OF_CONTRACT.get(frappe.db.get_value(CONTRACT, contract, "contract_kind"))


def find_document(line, counterparty, contract, organization):
    """The document of the contract named in the purpose, else the oldest unpaid one (FIFO). Returns (doctype, name)."""
    side = _contract_side(contract)
    if not side:
        return None, None
    match = DOCUMENT_RE.search(line.payment_purpose or "")
    if match:
        number = match.group(2).rstrip(TRAILING)
        candidates = INVOICES[side] if match.group(1).lower() == "рахунок" else SHIPMENTS[side]
        for doctype, number_field in candidates:
            found = _documents_by_number(doctype, number_field, number, contract)
            if len(found) == 1:
                return doctype, found[0]
    if (side == CUSTOMER) != (flt(line.amount) > 0):
        # the unpaid debt is repaid by a receipt from a customer or a payment to a supplier only
        return None, None
    return _oldest_unpaid(side, counterparty, contract, organization)


def _documents_by_number(doctype, number_field, number, contract):
    if not frappe.db.table_exists(doctype):
        return []
    meta = frappe.get_meta(doctype)
    names = set()
    for row in frappe.get_all(
        doctype,
        filters={"contract": contract, "docstatus": 1},
        fields=["name"] + ([number_field] if number_field and meta.has_field(number_field) else []),
    ):
        own = row.get(number_field) if number_field else None
        if _same_number(row.name, number) or (own and own.strip().lower() == number.lower()):
            names.add(row.name)
    return sorted(names)


def _oldest_unpaid(side, counterparty, contract, organization):
    register = SETTLEMENTS[side]
    if not frappe.db.table_exists(register):
        return None, None
    conditions = ["counterparty = %s", "contract = %s", "settlement_type = 'debt'", "settlement_document is not null"]
    values = [counterparty, contract]
    if organization:
        conditions.append("organization = %s")
        values.append(organization)
    rows = frappe.db.sql(
        f"""select settlement_document_type, settlement_document, min(posting_date) as first_date
        from `tab{register}` where {" and ".join(conditions)}
        group by settlement_document_type, settlement_document
        having sum(amount_currency) > 0
        order by first_date, settlement_document limit 1""",
        values,
    )
    return (rows[0][0], rows[0][1]) if rows else (None, None)


# --- 4. kind of the operation ----------------------------------------------------------------------------------------


def find_kind(line, counterparty, contract):
    amount = flt(line.amount)
    side = _contract_side(contract) if contract else None
    if counterparty and not side:
        side = _side_by_roles(line, counterparty)
    if amount > 0:
        if counterparty and _is_acquirer(line, counterparty):
            return "from_acquirer"
        return {CUSTOMER: "customer_payment", SUPPLIER: "supplier_refund"}.get(side, "other") if counterparty else None
    if _is_payroll(line):
        return "payroll"
    if counterparty and _is_tax_authority(line, counterparty):
        return "tax_payment"
    if not counterparty:
        return None
    return "supplier_payment" if side == SUPPLIER else "other"


def _is_acquirer(line, counterparty):
    return bool(
        frappe.db.exists(
            "Acquiring Terminal",
            {"acquirer": counterparty, "bank_account": line.bank_account, "is_inactive": 0, "deletion_mark": 0},
        )
    )


def _is_payroll(line):
    """The purpose refers to an existing payroll statement of the organization of the account."""
    match = PAYROLL_RE.search(line.payment_purpose or "")
    if not match:
        return False
    number = match.group(1).rstrip(TRAILING)
    account = frappe.db.get_value("Bank Account", line.bank_account, ["owner", "owner_type"], as_dict=True) or {}
    filters = {"docstatus": ["!=", 2]}
    if account.get("owner_type") == "organization":
        filters["organization"] = account.get("owner")
    if not frappe.db.table_exists("Payroll Statement"):
        return False
    return any(_same_number(name, number) for name in frappe.get_all("Payroll Statement", filters=filters, pluck="name"))


def _is_tax_authority(line, counterparty):
    """The payee is a tax authority / the Treasury: its account is a Treasury one (bank code 899998) or it is named so."""
    if TREASURY_IBAN.match(_clean_iban(line.counterparty_iban)):
        return True
    ibans = frappe.get_all(
        "Bank Account", filters={"owner_type": "counterparty", "owner": counterparty, "deletion_mark": 0}, pluck="iban"
    )
    if any(TREASURY_IBAN.match(_clean_iban(iban)) for iban in ibans):
        return True
    title = frappe.db.get_value("Counterparty", counterparty, "counterparty_name") or ""
    return bool(TREASURY_NAME.search(title))
