# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Period closing step К1 «Коригування собівартості» (BUH-113, docs/бухоблік/закриття-періоду.md, «К1»).

The management month closing writes into the register «Запаси» the cost adjustments of the expense documents (registrar
«Month Closing», quantity 0, `amount` = final cost − estimate). For each of them the document is found and the rule row of
the document that credits the stock account is posted again with the same accounts and subconto on the amount of the
adjustment (negative — a storno). The cost of the output of production (ВР-2, ВР-4) is corrected the same way (Дт stock Кт 23).
АВР-4 is not in the list: the act posts nothing, the cost of works is closed by К3.

The step also moves the deferred income of services from 69 to 703 by the schedule of the documents «Доходи майбутніх
періодів» (`deferred_income_entries`, T-2867).

With the policy «партіями при проведенні» the step first restores the sequence of the ledger batches of the month
(`beeone_app.ledger.batch_sequence`, T-2822): a document posted back-dated changes the batches of the later ones, their entries
are posted again in the order of the moment.

The adjustment row has no field that names the corrected document and has the moment of the closing; the corrected
movement is the one of the same position in `adjusted_expenses` of the closing (the cost counted again).
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

import frappe
from frappe.beeone.registers.posting import _timedelta
from frappe.utils import get_first_day, get_last_day, getdate

from beeone_app.ledger.chart import LEDGER_ENTRY
from beeone_app.ledger.entry_writer import write_entries
from beeone_app.ledger.postings import PostingContext, rules_for
from beeone_app.ledger.postings.engine import _entry, _operation, _source_rows

RULE_CODE = "К1"
MONTH_CLOSING = "Month Closing"
STOCK = "Stock"
CENT = Decimal("0.01")
SLOTS = (1, 2, 3)

ADJUSTED_RULES = frozenset(
    (
        "ВН-4", "ВН-5", "ЗКН-3", "ЗРП-4", "ЗРП-7", "ПЧ-3", "ПП-4", "ПвП-1", "ПвП-2", "ПЗ-1", "ПЗ-2", "СЗ-1", "СЗ-2",
        "ВР-1", "ВР-3", "ПОМ-1",
        # the output of production: Дт stock (product) Кт 23
        "ВР-2", "ВР-4",
        # the transfers, when the cost is counted by warehouse (FIFO by warehouse): the receiving warehouse or the department
        "ПЗ-1", "ПЗ-2",
    )
)
# the amount of these rules is the difference of values, not the cost of the row: the rule gets the final cost in
# `ctx.extra["final_cost"]` and the adjustment in `ctx.extra["adjustment"]` and gives the amount itself
OWN_AMOUNT_RULES = frozenset(("ПвП-2",))
# вартість з партій бухобліку при проведенні (політика ledger_cost_on_posting): продаж, списання, повернення від покупця
# (ПП-4 — за собівартістю відвантаження з партій, T-2822)
BATCH_RULES = frozenset(("ВН-4", "СЗ-1", "СЗ-2", "ПП-4"))
DIMENSIONS = ("organization", "warehouse", "item", "item_variant", "batch", "customer_order", "production_order")


class StepResult(NamedTuple):
    state: str
    messages: list
    entries_count: int = 0
    entries_amount: Decimal = Decimal(0)


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _field(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    if hasattr(obj, "get"):
        return obj.get(name)
    return getattr(obj, name, None)


def _adjustments(doc) -> list:
    """The cost adjustments of the month and the organization written by the posted management closing.

    Each one gets `source` — the corrected expense movement: the n-th row of the closing in «Запаси» corrects the n-th movement
    of `adjusted_expenses` (the cost counted again). A closing whose rows do not match the count (written before the
    adjustments got the moment of the closing) keeps `source` empty: the movement is found by the moment.
    """
    from beeone_app.finance.month_closing.step_cost import adjusted_expenses

    first_day = getdate(get_first_day(getdate(doc.period)))
    names = frappe.get_all(
        MONTH_CLOSING,
        filters={"organization": doc.organization, "period_month": first_day, "docstatus": 1},
        pluck="name",
        order_by="name",
        ignore_permissions=True,
    )
    result = []
    for name in names:
        rows = frappe.get_all(
            STOCK,
            filters={"registrar_type": MONTH_CLOSING, "registrar": name, "qty": 0},
            fields=[*DIMENSIONS, "amount", "line_no", "posting_date", "posting_time"],
            order_by="line_no, creation",
            ignore_permissions=True,
        )
        sources = adjusted_expenses(frappe.get_doc(MONTH_CLOSING, name)) if rows else []
        matched = len(sources) == len(rows) and all(
            all((row.get(field) or None) == (source.get(field) or None) for field in DIMENSIONS)
            for row, source in zip(rows, sources)
        )
        for i, row in enumerate(rows):
            row.source = sources[i] if matched else None
            if _d(row.amount):
                result.append(row)
    return result


def _source_movement(adjustment) -> dict | None:
    """The movement of the corrected document: `source` of the adjustment, or (older closings) the movement with the same
    dimensions and moment, the same line number first."""
    source = adjustment.get("source")
    if source:
        return frappe._dict(
            {key: source.get(key) for key in (
                "registrar_type", "registrar", "qty", "amount", "line_no", "item", "item_variant", "batch", "warehouse", "posting_time",
            )}
        )
    filters = {name: adjustment.get(name) or ["is", "not set"] for name in DIMENSIONS}
    filters |= {"posting_date": adjustment.posting_date, "registrar_type": ["!=", MONTH_CLOSING], "qty": ["!=", 0]}
    rows = frappe.get_all(
        STOCK,
        filters=filters,
        fields=[
            "registrar_type", "registrar", "qty", "amount", "line_no", "item", "item_variant", "batch", "warehouse", "posting_time",
        ],
        order_by="line_no, creation",
        ignore_permissions=True,
    )
    # the time is compared here, not in the query: a time with microseconds does not compare equal in SQL
    rows = [row for row in rows if _timedelta(row.posting_time) == _timedelta(adjustment.posting_time)]
    if not rows:
        return None
    return next((row for row in rows if row.line_no == adjustment.line_no), rows[0])


def _matches(row, movement) -> bool:
    """A source row of a rule is the one of the corrected movement (compared by the item dimensions it has)."""
    for name in ("item", "item_variant", "batch"):
        value = _field(row, name)
        if value and value != movement[name]:
            return False
    return True


def _scaled(entry: dict, rule, doc, signed: Decimal) -> dict:
    entry["rule_code"] = RULE_CODE
    entry["content"] = f"Коригування собівартості: {doc.name}"
    # the adjustment has no quantity
    entry.pop("qty_dr", None)
    entry.pop("qty_cr", None)
    if rule.code not in OWN_AMOUNT_RULES:
        entry["amount"] = signed
    return entry


def _document_entries(source_doc, movement, signed: Decimal, final_cost: Decimal) -> list[dict]:
    """The entries of the rules of the document in the list of К1, on the amount of the adjustment."""
    from beeone_app.ledger.postings.sales_shipment_cost import ledger_cost_on_posting

    # «Собівартість у бухобліку — партіями при проведенні» (T-2719 / T-2723): ці правила беруть остаточну вартість з партій
    # бухобліку при проведенні, як 1С, — К1 їх не коригує
    skip = BATCH_RULES if ledger_cost_on_posting(source_doc) else frozenset()
    entries = []
    for rule in rules_for(source_doc.doctype, _operation(source_doc)):
        if rule.code not in ADJUSTED_RULES or rule.code in skip:
            continue
        for row in _source_rows(source_doc, rule.source):
            if row is not None and not _matches(row, movement):
                continue
            ctx = PostingContext(source_doc, row, rule.source, {"adjustment": signed, "final_cost": final_cost, "movement": movement})
            if rule.when and not rule.when(ctx):
                continue
            for raw in rule.func(ctx) or []:
                entry = _scaled(_entry(rule, raw), rule, source_doc, signed)
                if _d(entry.get("amount")):
                    entries.append(entry)
    return entries


def _retail_report_of_receipt(receipt: str):
    """A receipt writes no entries: its cost is posted by ЗРП-7 of the automated retail sales report of its shift (T-3020)."""
    shift = frappe.db.get_value("POS Receipt", receipt, "shift")
    name = (
        frappe.db.get_value("Retail Sales Report Doc", {"shift": shift, "docstatus": 1, "operation_kind": "automated"}, "name")
        if shift
        else None
    )
    return frappe.get_doc("Retail Sales Report Doc", name) if name else None


def build_entries(doc) -> tuple[list[dict], list[str]]:
    """The entries of К1 for the closing document and the messages about adjustments whose document is not found."""
    entries, messages = [], []
    documents: dict = {}
    for adjustment in _adjustments(doc):
        movement = _source_movement(adjustment)
        if not movement:
            messages.append(
                f"Не знайдено документ для коригування собівартості: {adjustment.item}, {adjustment.warehouse}"
            )
            continue
        if movement["registrar_type"] == "Stock Transfer" and _d(movement["qty"]) > 0:
            # the receipt side of a transfer: ПЗ-1 of its expense side already debits the receiving warehouse
            continue
        # an expense stores a negative amount: the cost grows when the adjustment is negative
        direction = 1 if _d(movement["qty"]) > 0 else -1
        signed = (_d(adjustment.amount) * direction).quantize(CENT, rounding=ROUND_HALF_UP)
        if not signed:
            continue
        key = (movement["registrar_type"], movement["registrar"])
        if key not in documents:
            documents[key] = _retail_report_of_receipt(key[1]) if key[0] == "POS Receipt" else frappe.get_doc(*key)
        if documents[key] is None:
            messages.append(
                f"Не знайдено автоматизований звіт про роздрібні продажі для чека {movement['registrar']}: "
                f"{adjustment.item}, {adjustment.warehouse}"
            )
            continue
        final_cost = abs(_d(movement["amount"]) + _d(adjustment.amount)).quantize(CENT, rounding=ROUND_HALF_UP)
        entries.extend(_document_entries(documents[key], movement, signed, final_cost))
    return entries, messages


def deferred_income_entries(doc) -> list[dict]:
    """Дт 69 Кт 703: the share of the month of the deferred income of services (П(С)БО 15 п. 5, 10), rule code К1."""
    from beeone_app.ledger.postings.services_deferred_income import transfer_entries

    entries = transfer_entries(doc.organization, getdate(get_first_day(getdate(doc.period))))
    for entry in entries:
        entry["rule_code"] = RULE_CODE
    return entries


def _kept_entries(doc) -> list[dict]:
    """The entries of the other steps of the document: write_entries replaces the whole set of the registrar."""
    fields = [
        "account_dr", "account_cr", "amount", "qty_dr", "qty_cr", "currency_dr", "currency_cr",
        "currency_amount_dr", "currency_amount_cr", "content", "rule_code", "is_manual",
    ]
    for side in ("dr", "cr"):
        for slot in SLOTS:
            fields += [f"subconto_{side}_{slot}", f"subconto_{side}_kind_{slot}", f"subconto_{side}_doctype_{slot}"]
    rows = frappe.get_all(
        LEDGER_ENTRY,
        filters={"registrar_type": doc.doctype, "registrar": doc.name, "rule_code": ["!=", RULE_CODE]},
        fields=fields,
        order_by="line_no",
    )
    kept = []
    for row in rows:
        entry = {key: row[key] for key in fields if not key.startswith("subconto_")}
        for side in ("dr", "cr"):
            subconto = {}
            for slot in SLOTS:
                kind, value = row[f"subconto_{side}_kind_{slot}"], row[f"subconto_{side}_{slot}"]
                if not kind or not value:
                    continue
                doctype = row[f"subconto_{side}_doctype_{slot}"]
                subconto[kind] = (doctype, value) if frappe.get_cached_value("Subconto Kind", kind, "is_dynamic") else value
            entry[f"subconto_{side}"] = subconto
        kept.append(entry)
    return kept


def run_k1(doc) -> StepResult:
    """Carry the final cost of the management closing over to the ledger and write the entries of the closing document.

    The entries of К1 are replaced, those of the other steps stay. No adjustments — 0 entries, state «done»; an adjustment
    whose document is not found gives the state «warning».
    """
    from beeone_app.ledger import batch_sequence

    first_day = getdate(get_first_day(getdate(doc.period)))
    restored = batch_sequence.restore(doc.organization, first_day, get_last_day(first_day))
    entries, messages = build_entries(doc)
    entries += deferred_income_entries(doc)
    write_entries(doc, _kept_entries(doc) + entries)
    state = "warning" if messages else "done"
    if restored:
        messages.append(f"Відновлено послідовність партій бухобліку: перепроведено документів — {restored}")
    return StepResult(state, messages, len(entries), sum((_d(entry["amount"]) for entry in entries), Decimal(0)))
