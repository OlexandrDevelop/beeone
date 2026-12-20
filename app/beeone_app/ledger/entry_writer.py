# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The only way to write the entries of the regulated ledger (register Ledger Entry)."""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import getdate
from frappe import _
from frappe.beeone.accounting_meta import normalize_accounting_entry
from frappe.beeone.registers import posting
from frappe.beeone.registers.record_set import RecordSet, register_write

from beeone_app.ledger.chart import LEDGER_ENTRY
from beeone_app.ledger.policy import ledger_check_date, ledger_enabled_on
from beeone_app.ledger.subaccounts import resolve_entry

_SUMS = ("amount", "qty_dr", "qty_cr", "currency_amount_dr", "currency_amount_cr")
_SIDES = (("debit", "dr"), ("credit", "cr"))
_CENT = Decimal("0.01")


def _cents(value) -> Decimal:
    """The amount in hryvnias and kopecks: half up, as the accountants round (the column keeps nine decimals)."""
    return Decimal(str(value or 0)).quantize(_CENT, rounding=ROUND_HALF_UP)


def write_entries(doc, entries: list[dict]) -> None:
    """Validate the entries of the registrar `doc` and replace its set in Ledger Entry.

    The amount is rounded to kopecks half up. A required subconto (`Ledger Account Subconto.is_required`) must have a value in
    an entry of a rule; an entry with a currency amount only (hryvnia 0) is written for a currency account.

    The period of the document must be open. An organization without the ledger on the date of the document writes nothing
    and clears the set. Rows with zero amount, quantity and currency amount are skipped, identical rows are collapsed (as in 1C). A row the
    platform rejects raises "Не вдалося сформувати проводку {Дт} — {Кт} ({зміст}): {причина}" and nothing is written.
    """
    posting.check_period_lock(doc)
    # entries of their own date (T-3049): the period lock and the start of the ledger are checked on the earliest date too
    dates = sorted({getdate(entry["date"]) for entry in entries if entry.get("date")})
    for day in dates:
        posting.check_period_lock(frappe._dict(doctype=doc.doctype, name=doc.name, organization=doc.organization, posting_date=day))
    moment = posting.document_moment(doc)
    recordset = RecordSet(LEDGER_ENTRY, doc.doctype, doc.name, moment)
    # the policy may have been written in this request
    if hasattr(frappe.local, "ledger_policy_cache"):
        del frappe.local.ledger_policy_cache
    earliest = min([getdate(moment.date), *dates])
    if not ledger_enabled_on(doc.organization, ledger_check_date(doc, earliest)):
        with register_write():
            recordset.replace([])
        return

    chart = frappe.get_doc("Chart of Accounts", {"account_doctype": "Ledger Account"})
    try:
        rows = [_row(doc, chart, entry, number) for number, entry in enumerate(_collapse(entries), 1)]
    except frappe.ValidationError:
        # the document is not posted: its previous set goes away, nothing new is written
        with register_write():
            recordset.replace([])
        raise
    with register_write():
        recordset.replace(rows)


def _empty(entry: dict) -> bool:
    return not any(
        entry.get(key) for key in ("amount", "qty_dr", "qty_cr", "currency_amount_dr", "currency_amount_cr")
    )


def _collapse(entries: list[dict]) -> list[dict]:
    """Skip the rows without amount and quantity, add up the rows equal in all fields but the sums."""
    collapsed: dict[str, dict] = {}
    for entry in entries:
        if _empty(entry):
            continue
        key = repr(sorted((k, v) for k, v in entry.items() if k not in _SUMS))
        if key in collapsed:
            for field in _SUMS:
                collapsed[key][field] = (collapsed[key].get(field) or 0) + (entry.get(field) or 0)
        else:
            collapsed[key] = {**entry}
    result = []
    for entry in collapsed.values():
        if entry.get("amount"):
            entry["amount"] = _cents(entry["amount"])
        if not _empty(entry):
            result.append(entry)
    return result


def _row(doc, chart, entry: dict, line_no: int) -> dict:
    entry = resolve_entry(entry)  # a group with subaccounts (641, 643, 372, …) → its subaccount, as in 1C
    try:
        normalized = normalize_accounting_entry(
            chart,
            entry.get("account_dr"),
            entry.get("account_cr"),
            _cents(entry.get("amount")),
            entry.get("qty_dr") or 0,
            entry.get("qty_cr") or 0,
            entry.get("currency_dr"),
            entry.get("currency_cr"),
            entry.get("currency_amount_dr") or 0,
            entry.get("currency_amount_cr") or 0,
            entry.get("subconto_dr"),
            entry.get("subconto_cr"),
            # the entries of a manual operation and those carried over from 1C (is_manual) are not refused for an empty
            # subconto: they are the accountant's responsibility and the history that is already written
            check_required=not entry.get("is_manual"),
        )
    except frappe.ValidationError as error:
        frappe.clear_messages()
        frappe.throw(
            _("Failed to build the entry {0} — {1} ({2}): {3}").format(
                entry.get("account_dr") or "", entry.get("account_cr") or "", entry.get("content") or "", error
            )
        )

    row = {
        "line_no": line_no,
        "organization": doc.organization,
        "amount": normalized["amount"],
        "content": entry.get("content"),
        "rule_code": entry.get("rule_code"),
        "is_manual": entry.get("is_manual") or 0,
        "equity_change_kind": entry.get("equity_change_kind") or None,
    }
    if entry.get("date"):
        # an entry of its own date (the VAT first event of a commission sale, T-3049); the time stays that of the document
        row["posting_date"] = entry["date"]
    for side, suffix in _SIDES:
        part = normalized[side]
        if not part:
            continue
        row[f"account_{suffix}"] = part["account"]
        row[f"qty_{suffix}"] = part["quantity"]
        row[f"currency_{suffix}"] = part["currency"]
        row[f"currency_amount_{suffix}"] = part["currency_amount"]
        for index, item in enumerate(part["subconto"], 1):
            row[f"subconto_{suffix}_kind_{index}"] = item["type"]
            row[f"subconto_{suffix}_doctype_{index}"] = item["doctype"]
            row[f"subconto_{suffix}_{index}"] = str(item["value"]) if item["value"] != "" else ""
    return row
