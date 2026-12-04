# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Submission pipeline: check -> XML -> KEP -> signed journal -> DPS -> receipts (ZVT-029).

Single source of truth: docs/звітність/подання-звітності.md (A3-A6, Права, Поведінка при помилці).

Works on journal entries (dict-like, persisted by the caller) and a `source`
adapter (state, current_hash, set_state). The XML and hash of a signed entry
are immutable. Signed / sent / accepted / rejected are separate states.
Receipts are authenticated before anything is stored or any status changes.
There is no automatic resend: a timeout leaves the entry "Підписано" with an
unknown-outcome flag and the next step is `sync_receipts`.
"""

from beeone_app.tax_reporting.integrations import eusign
from beeone_app.tax_reporting.integrations.dps_gateway import GatewayError, GatewayTimeout, GatewayUnavailable

try:
    import frappe
    from frappe import _

    _BaseError = frappe.ValidationError
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg
    _BaseError = ValueError

STATE_DRAFT = "До підписання"
STATE_SIGNED = "Підписано"
STATE_SENT = "Надіслано"
STATE_ACCEPTED = "Прийнято"
STATE_REGISTERED = "Зареєстровано"  # tax invoices / adjustment calculations
STATE_REJECTED = "Відхилено"
STATE_STALE = "Застарілий"

FINAL_STATES = (STATE_ACCEPTED, STATE_REGISTERED)
IMMUTABLE_FIELDS = ("xml", "xml_hash", "signature", "signer", "ca")


class SubmissionError(_BaseError):
    """A pipeline step is refused; the entry keeps its state."""


def _message(exc):
    return eusign.redact(str(exc))[:500]


def sign(entry, source, provider, key, cert, organization_code, xml_bytes=None, level="CAdES-T",
         password=None, on_date=None, signer_code=None, trusted_cas=None):
    """A3. Sign the XML of a verified source and fill the signed journal entry.

    The hash is fixed here; it is never rewritten afterwards.
    """
    if entry.get("signature"):
        raise SubmissionError(_("Документ уже підписано"))
    data = xml_bytes if xml_bytes is not None else entry.get("xml")
    result = eusign.sign_xml(provider, key, data, cert, organization_code, level, password,
                             on_date, signer_code, trusted_cas)
    for field in IMMUTABLE_FIELDS:
        entry[field] = result[field]
    entry["state"] = STATE_SIGNED
    source.set_state(STATE_SIGNED)
    return entry


def check_unchanged(entry, source):
    """A4.1: the current source hash must equal the signed xml_hash."""
    if source.current_hash() != entry.get("xml_hash"):
        raise SubmissionError(_("Документ змінено після підписання"))


def send(entry, source, gateway, edrpou, file_name=None):
    """A4. One send attempt; never repeated automatically.

    Network error / rejection keep or set the documented state; a timeout sets
    `outcome_unknown` so only `sync_receipts` may clear the doubt before a retry.
    """
    if entry.get("state") != STATE_SIGNED:
        raise SubmissionError(_("Надсилання можливе лише для документа зі станом «Підписано»"))
    if entry.get("outcome_unknown"):
        raise SubmissionError(_("Результат попереднього надсилання невідомий: спершу оновіть квитанції"))
    check_unchanged(entry, source)
    try:
        result = gateway.send(entry["xml"], file_name or entry.get("file_name") or "", edrpou)
    except GatewayTimeout as exc:
        entry["outcome_unknown"] = True
        entry["message"] = _message(exc)
        raise
    except GatewayError as exc:
        entry["message"] = _message(exc)
        raise
    entry["message"] = result["message"]
    if result["accepted"]:
        entry["state"] = STATE_SENT
        entry["sent_at"] = entry.get("sent_at") or _now()
        source.set_state(STATE_SENT)
    else:
        entry["state"] = STATE_REJECTED
        source.set_state(STATE_REJECTED)
    return entry


def _now():
    import datetime

    return datetime.datetime.now()


def verify_receipt(receipt, entry, provider, dps_code, trusted_cas=None):
    """A5.2: signature + chain valid, signer is DPS, CA trusted, hash == xml_hash.

    Raises SubmissionError; the caller must then store nothing.
    """
    if receipt.get("xml_hash") != entry.get("xml_hash"):
        raise SubmissionError(_("Хеш у квитанції не збігається з підписаним документом"))
    try:
        info = eusign.verify_signature(provider, receipt.get("signed_data"), receipt.get("signature"))
    except eusign.EUSignError as exc:
        raise SubmissionError(str(exc)) from None
    if str(info.get("signer_code") or "") != str(dps_code):
        raise SubmissionError(_("Квитанцію підписано не ДПС"))
    if not info.get("trusted") or (trusted_cas is not None and info.get("ca") not in trusted_cas):
        raise SubmissionError(_("Квитанцію підписано недовіреним ЦСК"))
    if info.get("data_hash") is not None and info["data_hash"] != entry.get("xml_hash"):
        raise SubmissionError(_("Хеш у підписаних даних квитанції не збігається з документом"))
    if receipt.get("number") not in (1, 2) or receipt.get("result") not in ("accepted", "rejected"):
        raise SubmissionError(_("Невідомий вид квитанції"))


def apply_receipt(entry, source, receipt, provider, dps_code, trusted_cas=None, is_invoice=False):
    """A5.2-A5.5 for one receipt. Returns {"applied": bool, "info": str|None}.

    Receipt №1 only confirms acceptance for processing (state "Надіслано"); the
    final status comes from №2. A repeated receipt of the same number is
    ignored. Registration of an invoice is irreversible.
    """
    verify_receipt(receipt, entry, provider, dps_code, trusted_cas)  # before ANY change
    number = receipt["number"]
    stored = entry.setdefault("receipts", [])
    if any(r["number"] == number for r in stored):
        return {"applied": False, "info": None}
    accepted = receipt["result"] == "accepted"
    info = None
    new_state = None
    if number == 1:
        if not accepted:
            new_state = STATE_REJECTED
        elif entry.get("state") == STATE_SIGNED:
            # a timed-out send that DPS did receive: it is sent, so no resend (A4)
            new_state = STATE_SENT
            entry["sent_at"] = entry.get("sent_at") or _now()
    elif accepted:
        new_state = STATE_REGISTERED if is_invoice else STATE_ACCEPTED
    else:
        new_state = STATE_REJECTED
    if entry.get("state") == STATE_REGISTERED and is_invoice:
        if number == 2 and accepted and receipt.get("reg_number") != entry.get("dps_reg_number"):
            info = _("ПН уже зареєстровано; квитанція з іншим номером статус не змінює")
        new_state = None
    stored.append({k: receipt.get(k) for k in
                   ("number", "result", "xml_hash", "signature", "signed_data", "reg_number", "reg_date", "reason")})
    if new_state:
        entry["state"] = new_state
        source.set_state(new_state)
        if new_state in FINAL_STATES:
            entry["dps_reg_number"] = receipt.get("reg_number")
            entry["dps_reg_date"] = receipt.get("reg_date")
        elif new_state == STATE_REJECTED:
            entry["message"] = str(receipt.get("reason") or _("Відхилено ДПС"))[:500]
    if info:
        entry["message"] = info
    entry["outcome_unknown"] = False
    return {"applied": True, "info": info}


def sync_receipts(entries, gateway, provider, edrpou, dps_code, source_for, trusted_cas=None):
    """A5. Fetch receipts for "Надіслано" entries (and timed-out "Підписано").

    Returns {entry_key: result}. A bad receipt is refused and reported on its
    own entry; the rest continue.
    """
    pending = [e for e in entries
               if e.get("state") == STATE_SENT or (e.get("state") == STATE_SIGNED and e.get("outcome_unknown"))]
    results = {}
    if not pending:
        return results
    receipts = gateway.fetch_receipts(edrpou, [e["xml_hash"] for e in pending])
    by_hash = {e["xml_hash"]: e for e in pending}
    for receipt in receipts:
        entry = by_hash.get(receipt.get("xml_hash"))
        if entry is None:
            continue
        key = entry.get("name") or entry["xml_hash"]
        try:
            results.setdefault(key, []).append(
                apply_receipt(entry, source_for(entry), receipt, provider, dps_code, trusted_cas,
                              is_invoice=entry.get("kind") in ("invoice", "adjustment"))
            )
        except SubmissionError as exc:
            entry["message"] = _message(exc)
            results.setdefault(key, []).append({"applied": False, "info": _message(exc)})
    return results


def fetch_incoming_invoices(gateway, edrpou, date_from, date_to, existing_keys=()):
    """A6. Only with a confirmed gateway capability; otherwise "Недоступно".

    Returns drafts of incoming invoices built from verified fields only
    (number, date, tin, amounts, reg_number, reg_date); known ones are skipped.
    """
    try:
        documents = gateway.fetch_incoming(edrpou, date_from, date_to)
    except GatewayUnavailable as exc:
        return {"available": False, "message": str(exc), "created": [], "skipped": []}
    seen = set(existing_keys)
    created, skipped = [], []
    for doc in documents:
        key = (doc.get("reg_number"), doc.get("reg_date"))
        if not all(doc.get(f) for f in ("number", "date", "tin", "reg_number", "reg_date")) or key in seen:
            skipped.append(doc.get("reg_number"))
            continue
        seen.add(key)
        created.append({f: doc.get(f) for f in
                        ("number", "date", "tin", "amount", "vat", "reg_number", "reg_date")})
    return {"available": True, "message": "", "created": created, "skipped": skipped}


def run_batch(items, action):
    """Run `action(item)` for each item; a failure is bound to its own row and
    does not stop the rest. Returns [(item, None | message)]."""
    results = []
    for item in items:
        try:
            action(item)
            results.append((item, None))
        except (SubmissionError, eusign.EUSignError, GatewayError) as exc:
            results.append((item, _message(exc)))
    return results
