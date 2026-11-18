# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Tax Invoice -> ERPN: XML, signing, sending and receipts (PDV-014).

Single source of truth: docs/пдв/податкова-накладна.md («Статуси», `signed_document`, `erpn_status`,
`erpn_reg_number`, `erpn_reg_date`), docs/звітність/xml-формати.md, docs/звітність/журнал-поданих-звітів.md.

This module only connects the invoice to the shared submission pipeline of ZVT-029 (`e_reporting`), the KEP
provider of ZVT-021 (`eusign`) and the gateway (`dps_gateway`). It never reads or stores a private key: the key
object is passed through to the provider by the caller. There is no automatic resend: after a timeout only
`sync_receipts` may clear the doubt. The registration number, date and status come only from a receipt that the
pipeline has verified (signature, DPS signer, trusted CA, hash of the signed file).
"""

import base64

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from hivefirm.tax_reporting.integrations import e_reporting, eusign, tax_xml

DOCTYPE = "Tax Invoice"
JOURNAL = "Signed Document"
C_DOC = "J12"
C_DOC_SUB = "010"
ENCODING = tax_xml.ENCODING

# pipeline state (journal wording) -> erpn_status of the invoice
ERPN_BY_STATE = {
    e_reporting.STATE_DRAFT: "not_registered",
    e_reporting.STATE_SIGNED: "signed",
    e_reporting.STATE_SENT: "sent",
    e_reporting.STATE_REGISTERED: "registered",
    e_reporting.STATE_ACCEPTED: "registered",
    e_reporting.STATE_REJECTED: "rejected",
}
# pipeline state -> `status` of the journal entry (Signed Document)
JOURNAL_BY_STATE = {
    e_reporting.STATE_SIGNED: "signed",
    e_reporting.STATE_SENT: "sent",
    e_reporting.STATE_ACCEPTED: "accepted",
    e_reporting.STATE_REGISTERED: "accepted",
    e_reporting.STATE_REJECTED: "rejected",
    e_reporting.STATE_STALE: "outdated",
}
STATE_BY_JOURNAL = {
    "signed": e_reporting.STATE_SIGNED,
    "sent": e_reporting.STATE_SENT,
    "accepted": e_reporting.STATE_REGISTERED,
    "rejected": e_reporting.STATE_REJECTED,
    "outdated": e_reporting.STATE_STALE,
}


# ---------------------------------------------------------------------- XML (xml-формати.md)


def invoice_values(invoice, reason_code=None, benefit_codes=None):
    """The plain values of the invoice a DECLARBODY is built from, keyed by the document fields.

    Which XSD element takes which value is data of the confirmed schema release (`body_map`), not code here.
    `reason_code` is the DPS code of `no_invoice_reason` (Tax Reason Code) and `benefit_codes` maps the
    `exemption_code` of a row to the DPS code (Tax Benefit Code); both are resolved by the caller on the invoice date.
    """
    benefit_codes = benefit_codes or {}
    values = {
        "invoice_number": invoice.get("invoice_number"),
        "invoice_date": invoice.get("invoice_date"),
        "tax_invoice_kind": invoice.get("tax_invoice_kind"),
        "operation_kind": invoice.get("operation_kind"),
        "buyer_tin": invoice.get("buyer_tin"),
        "buyer_name": invoice.get("buyer_name"),
        "buyer_branch": invoice.get("buyer_branch"),
        "no_invoice_reason": reason_code,
        "total_base": invoice.get("total_base"),
        "total_vat": invoice.get("total_vat"),
        "total_amount": invoice.get("total_amount"),
    }
    for row in invoice.get("items") or []:
        code = row.get("exemption_code")
        values.setdefault("rows", []).append({
            "item_description": row.get("item_description"),
            "uktzed_code": row.get("uktzed_code"),
            "qty": row.get("qty"),
            "price": row.get("price"),
            "vat_rate": row.get("vat_rate"),
            "base": row.get("base"),
            "vat_amount": row.get("vat_amount"),
            "exemption_code": benefit_codes.get(code, code) if code else None,
        })
    return values


def body_values(values, body_map):
    """DECLARBODY pairs in the order of `body_map` = [(xsd_element, value_key | (row_index, row_key)), ...]."""
    if not body_map:
        raise tax_xml.TaxXmlError(_("Відповідність полів ПН елементам схеми ДПС не підтверджена реєстром схем"))
    result = []
    for element, key in body_map:
        if isinstance(key, (tuple, list)):
            index, name = key
            rows = values.get("rows") or []
            result.append((element, rows[index].get(name) if index < len(rows) else None))
        else:
            result.append((element, values.get(key)))
    return result


def build_xml(invoice, registry, c_doc_ver, schema_set, params, body_map, reason_code=None, benefit_codes=None):
    """A versioned XML of the invoice: the schema is chosen by the registry for `c_doc_ver` and the fill date.

    Returns (file_name, bytes). A summary invoice without the DPS code of its reason is blocked
    (xml-формати.md: «без відповідного запису вивантаження блокується»).
    """
    if invoice.get("tax_invoice_kind") == "summary" and not reason_code:
        raise tax_xml.TaxXmlError(_("Немає коду ДПС для типу причини: вивантаження заблоковано"))
    values = invoice_values(invoice, reason_code, benefit_codes)
    document = {
        "c_doc": C_DOC,
        "c_doc_sub": C_DOC_SUB,
        "c_doc_ver": c_doc_ver,
        "params": params,
        "body": body_values(values, body_map),
    }
    return tax_xml.export_document(registry, document, schema_set)


# ---------------------------------------------------------------------- the source adapter of the pipeline


class InvoiceSource:
    """`source` of `e_reporting`: reads the hash and receives the new state without persisting it.

    The state is persisted by `apply_state` once the whole receipt is processed, because the registration number
    and date arrive with the receipt, after `set_state` is called.
    """

    def __init__(self, invoice_name, rebuild):
        self.invoice_name = invoice_name
        self.rebuild = rebuild  # callable() -> bytes: the XML of the invoice as it is now
        self.new_state = None

    def current_hash(self):
        return eusign.xml_hash(self.rebuild())

    def set_state(self, state):
        self.new_state = state


def erpn_status(invoice_name):
    return frappe.db.get_value(DOCTYPE, invoice_name, "erpn_status") or "not_registered"


def apply_state(invoice_name, state, reg_number=None, reg_date=None):
    """Persist the status of the invoice for a pipeline state through the graph of the document.

    Idempotent: the same status is a no-op, so a repeated receipt or delivery job changes nothing. A registered
    invoice is never changed. Registration needs both the number and the date of an accepted receipt.
    """
    from hivefirm.vat.doctype.tax_invoice.tax_invoice import ERPN_TRANSITIONS

    target = ERPN_BY_STATE.get(state)
    if target is None:
        raise e_reporting.SubmissionError(_("Невідомий стан {0}").format(state))
    current = erpn_status(invoice_name)
    if current == target:
        return current
    if current == "registered":
        raise e_reporting.SubmissionError(_("ПН зареєстровано в ЄРПН: статус змінити не можна"))
    if target == "registered":
        if not (reg_number and reg_date):
            raise e_reporting.SubmissionError(_("Реєстрація можлива лише з квитанції з номером і датою"))
        organization = frappe.db.get_value(DOCTYPE, invoice_name, "organization")
        if frappe.db.exists(DOCTYPE, {
            "organization": organization, "erpn_reg_number": reg_number, "name": ["!=", invoice_name],
            "docstatus": ["<", 2],
        }):
            raise e_reporting.SubmissionError(_("ПН з реєстраційним номером {0} уже існує").format(reg_number))
    path = [target]
    if target not in ERPN_TRANSITIONS.get(current, ()) and "sent" in ERPN_TRANSITIONS.get(current, ()):
        # a receipt proves the delivery: go through «Надіслано» when the answer of the send was lost
        path = ["sent", target]
    for step in path:
        if step not in ERPN_TRANSITIONS.get(current, ()):
            raise e_reporting.SubmissionError(_("Недопустимий перехід статусу ЄРПН"))
        values = {"erpn_status": step}
        if step == "registered":
            values.update(erpn_reg_number=reg_number, erpn_reg_date=get_datetime(reg_date))
        frappe.db.set_value(DOCTYPE, invoice_name, values, update_modified=False)
        current = step
    return target


# ---------------------------------------------------------------------- the journal (Signed Document)


def _text(value):
    if isinstance(value, (bytes, bytearray)):
        return base64.b64encode(bytes(value)).decode("ascii")
    return value


def entry_from_journal(name):
    """The pipeline entry (dict) of a journal record."""
    doc = frappe.get_doc(JOURNAL, name)
    return {
        "name": doc.name,
        "kind": "invoice",
        "state": STATE_BY_JOURNAL.get(doc.status, e_reporting.STATE_DRAFT),
        "xml": doc.xml_content.encode(ENCODING),
        "xml_hash": doc.xml_hash,
        "signature": doc.signature,
        "signer": doc.signer,
        "ca": doc.issuer,
        "file_name": doc.file_name,
        "sent_at": doc.sent_at,
        "dps_reg_number": doc.dps_reg_number,
        # a timed-out send keeps the journal «Підписано» but records the attempt time: only the receipts may clear it
        "outcome_unknown": doc.status == "signed" and bool(doc.sent_at),
        "receipts": [
            {"number": 1 if r.kind == "receipt_1" else 2, "result": r.result, "xml_hash": r.hash,
             "reg_number": r.reg_number, "signature": r.signature}
            for r in doc.get("receipts") or []
        ],
    }


def create_journal_entry(invoice, entry, file_name, level="CAdES-T", provider=None):
    """«Підписати»: the archive record with the signed XML (A1); the invoice then links to it."""
    doc = frappe.get_doc({
        "doctype": JOURNAL,
        "signed_at": now_datetime(),
        "organization": invoice.organization,
        "source_doctype": DOCTYPE,
        "source_document": invoice.name,
        "status": "signed",
        "file_name": file_name,
        "xml_content": entry["xml"].decode(ENCODING),
        "xml_hash": entry["xml_hash"],
        "signature": _text(entry["signature"]),
        "sign_level": level,
        "provider": provider,
        "signer": entry.get("signer"),
        "signer_code": entry.get("signer_code"),
        "issuer": entry.get("ca"),
    })
    doc.insert(ignore_permissions=True)
    entry["name"] = doc.name
    entry["file_name"] = file_name
    frappe.db.set_value(DOCTYPE, invoice.name, "signed_document", doc.name, update_modified=False)
    return doc.name


def save_entry(entry):
    """Persist the state, the sent time, the registration data and the new receipts of the entry."""
    doc = frappe.get_doc(JOURNAL, entry["name"])
    status = JOURNAL_BY_STATE.get(entry["state"])
    if status:
        doc.db_set("status", status, update_modified=False)
    if entry.get("sent_at") and not doc.sent_at:
        doc.db_set("sent_at", entry["sent_at"], update_modified=False)
    if entry.get("dps_reg_number") and not doc.dps_reg_number:
        doc.db_set("dps_reg_number", entry["dps_reg_number"], update_modified=False)
    have = {1 if r.kind == "receipt_1" else 2 for r in doc.get("receipts") or []}
    for receipt in entry.get("receipts") or []:
        if receipt["number"] in have:
            continue
        doc.append("receipts", {
            "kind": f"receipt_{receipt['number']}",
            "result": receipt.get("result"),
            "hash": receipt.get("xml_hash"),
            "reg_number": receipt.get("reg_number"),
            "signature": _text(receipt.get("signature")),
            "received_at": now_datetime(),
            "chain_ok": 1,
        })
    doc.flags.ignore_permissions = True
    doc.save()


# ---------------------------------------------------------------------- commands


def sign(invoice, provider, key, cert, organization_code, rebuild, xml_bytes, file_name, level="CAdES-T",
         password=None, trusted_cas=None):
    """«Підписати»: erpn_status -> «Підписано», the archive record is created, the XML is fixed in it.

    A second signing of the same invoice is refused while its journal entry is current (not outdated).
    """
    if invoice.docstatus != 1:
        raise e_reporting.SubmissionError(_("Підписувати можна лише проведену ПН"))
    existing = invoice.get("signed_document")
    if existing and frappe.db.get_value(JOURNAL, existing, "status") != "outdated":
        raise e_reporting.SubmissionError(_("Документ уже підписано"))
    entry = {}
    source = InvoiceSource(invoice.name, rebuild)
    e_reporting.sign(entry, source, provider, key, cert, organization_code, xml_bytes, level, password,
                     signer_code=cert.get("code"), trusted_cas=trusted_cas)
    create_journal_entry(invoice, entry, file_name, level)
    apply_state(invoice.name, entry["state"])
    return entry


def send(entry, invoice_name, gateway, edrpou, rebuild):
    """«Надіслати до ЄРПН»: one attempt. A timeout is remembered and blocks any resend until the receipts are synced."""
    source = InvoiceSource(invoice_name, rebuild)
    try:
        e_reporting.send(entry, source, gateway, edrpou)
    except e_reporting.GatewayTimeout:
        # persisted, so that a retry in another request is refused until the receipts are synced
        entry["sent_at"] = entry.get("sent_at") or now_datetime()
        save_entry(entry)
        raise
    if source.new_state:
        save_entry(entry)
        apply_state(invoice_name, source.new_state)
    return entry


def sync_receipts(entries, gateway, provider, edrpou, dps_code, rebuild_for, trusted_cas=None):
    """«Квитанції»: fetch and apply the receipts of the sent invoices (ZVT-029 A5).

    Only receipts verified by the pipeline reach the invoice. A repeated receipt, a receipt for a registered
    invoice and a rejected receipt never register the invoice or touch its number; the journal keeps the link.
    """
    sources = {}

    def source_for(entry):
        invoice = frappe.db.get_value(JOURNAL, entry["name"], "source_document")
        return sources.setdefault(entry["name"], InvoiceSource(invoice, rebuild_for(invoice)))

    results = e_reporting.sync_receipts(entries, gateway, provider, edrpou, dps_code, source_for, trusted_cas)
    for entry in entries:
        source = sources.get(entry["name"])
        if not source:
            continue
        save_entry(entry)
        if source.new_state:
            apply_state(source.invoice_name, source.new_state, entry.get("dps_reg_number"), entry.get("dps_reg_date"))
    return results


def invalidate_signature(invoice_name):
    """The invoice changed after signing: the journal entry becomes «Застарілий» (docs: `signed_document`).

    The `erpn_status` falls back to «Не зареєстровано» only when the invoice is not registered yet.
    """
    name = frappe.db.get_value(DOCTYPE, invoice_name, "signed_document")
    if not name or erpn_status(invoice_name) == "registered":
        return False
    frappe.db.set_value(JOURNAL, name, "status", "outdated", update_modified=False)
    return True
