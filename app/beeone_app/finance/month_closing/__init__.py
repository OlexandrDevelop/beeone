# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Month closing (FIN-002, docs/фінанси/закриття-місяця.md): the steps, and the movements the steps write.

The registrar of every movement is the Month Closing document. Each step marks its movements so that cancelling a step
deletes only its own: in the registers with a line number the numbers of a step are the range
`(index * LINE_STEP, (index + 1) * LINE_STEP]` by the index in `LINE_ORDER`; the accounting register «Управлінський» has no
line number, so its entries start with the code of the rule (`УП-ЗМ-n`) and the code names the step.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.beeone.registers.record_set import RecordSet, register_write

DOCTYPE = "Month Closing"
# the order of the run: the depreciation is accrued before the cost (its expenses of production are in the month)
STEPS = ("check", "depreciation", "cost", "exchange_differences", "distribution", "financial_result", "lock")
# the order that numbers the movements of the steps (LINE_STEP ranges): fixed, the movements already written keep it
LINE_ORDER = ("check", "cost", "exchange_differences", "depreciation", "distribution", "financial_result", "lock")
MANDATORY = ("check", "cost", "financial_result")
# a step may be switched off only when no enabled step needs it
NEEDED_BY = {
    "cost": ("distribution", "financial_result"),
    "exchange_differences": ("financial_result",),
    "depreciation": ("distribution",),
    "distribution": ("financial_result",),
    "financial_result": ("lock",),
}
LINE_STEP = 100000

STOCK = "Stock"
STOCK_COST_LAYER = "Stock Cost Layer"
SALES = "Sales Register"
INCOME_EXPENSE = "Income Expense"
FINANCIAL_RESULT = "Financial Result"
CASH = "Cash Balance"
CUSTOMER_SETTLEMENTS = "Customer Settlements"
SUPPLIER_SETTLEMENTS = "Supplier Settlements"
ENTRY = "Management Entry"
# the registers with a line number; every one of them is cleaned when a step is cancelled
LINE_REGISTERS = (
    STOCK, STOCK_COST_LAYER, SALES, INCOME_EXPENSE, FINANCIAL_RESULT, CASH, CUSTOMER_SETTLEMENTS, SUPPLIER_SETTLEMENTS,
)
# the rules of «Управлінський» written by a step
RULE_STEP = {
    "УП-ЗМ-1": "cost", "УП-ЗМ-2": "cost", "УП-ЗМ-3": "exchange_differences", "УП-ЗМ-4": "exchange_differences",
    "УП-ЗМ-5": "financial_result", "УП-ЗМ-6": "financial_result", "УП-ЗМ-7": "financial_result",
}
ENTRY_SYSTEM_FIELDS = ("name", "owner", "creation", "modified", "modified_by", "docstatus", "idx")
CENT = Decimal("0.01")


class StepResult:
    """The outcome of a step: the state of the step row (`done` / `failed`), the messages, the counters of the movements."""

    def __init__(self, state, messages=(), count=0, amount=0):
        self.state = state
        self.messages = list(messages)
        self.count = count
        self.amount = amount


def d(value) -> Decimal:
    return Decimal(str(value or 0))


def money(value) -> float:
    return float(d(value).quantize(CENT, rounding=ROUND_HALF_UP))


def line_range(step) -> tuple[int, int]:
    index = LINE_ORDER.index(step)
    return index * LINE_STEP + 1, (index + 1) * LINE_STEP


def months_label(month) -> str:
    from beeone_app.ledger.closing.runner import month_label

    return month_label(month)


# ---------------------------------------------------------------- the movements of a step


class StepRecordSet(RecordSet):
    """The rows of one step of the closing in a register with a line number."""

    def __init__(self, register, doc, step):
        from frappe.beeone.registers import posting

        super().__init__(register, doc.doctype, doc.name, posting.document_moment(doc))
        self.low, self.high = line_range(step)

    def _read_locked(self):
        rows = super()._read_locked()
        return [row for row in rows if self.low <= int(row.get("line_no") or 0) <= self.high]


def _register_exists(register) -> bool:
    return bool(frappe.db.exists("Register", register))


def write_rows(doc, step, register, rows) -> int:
    """Replace the rows of the step in the register; the line numbers are set from the range of the step. Returns the count."""
    rows = [dict(row) for row in rows if row]
    low, _high = line_range(step)
    for number, row in enumerate(rows, start=low):
        row["line_no"] = number
    with register_write():
        StepRecordSet(register, doc, step).replace(rows)
    return len(rows)


def delete_rows(doc, step) -> None:
    """Delete the movements of the step in all the registers."""
    with register_write():
        for register in LINE_REGISTERS:
            if _register_exists(register):
                StepRecordSet(register, doc, step).delete()
    write_entries(doc, step, [])


def _entry_step(row) -> str | None:
    content = str(row.get("content") or "")
    code = content.split(":", 1)[0].strip()
    return RULE_STEP.get(code)


def write_entries(doc, step, entries) -> int:
    """Replace the entries of «Управлінський» of the step; the entries of the other steps are kept."""
    from frappe.beeone.registers import posting

    if not _register_exists(ENTRY):
        return 0
    recorder = RecordSet(ENTRY, doc.doctype, doc.name, posting.document_moment(doc))
    meta = frappe.get_meta(recorder.doctype)
    with register_write():
        kept = [
            {key: value for key, value in row.items() if key not in ENTRY_SYSTEM_FIELDS and meta.has_field(key)}
            for row in recorder.read()
            if _entry_step(row) != step
        ]
        recorder.replace(kept + [dict(entry) for entry in entries])
    return len(entries)


# ---------------------------------------------------------------- management entries


def account(code) -> str | None:
    return frappe.db.get_value("Management Account", {"code": code}, "name")


def predefined_item(predefined_id) -> str | None:
    return frappe.db.get_value("Income Expense Item", {"predefined_id": predefined_id})


def _subconto(account_name, values) -> dict:
    """The subconto columns of one side; the values go to the subconto kinds of the account in order."""
    kinds = frappe.get_all(
        "Management Account Subconto",
        filters={"parent": account_name, "parenttype": "Management Account"},
        fields=["reference_doctype", "is_dynamic"],
        order_by="idx asc",
    )
    result = {}
    for number, (value, kind) in enumerate(zip(values, kinds), start=1):
        # a dynamic subconto is given as (document type, name)
        doc_type, value = value if isinstance(value, tuple) else (None, value)
        result[number] = (doc_type or (kind.reference_doctype if not kind.is_dynamic else None), value)
    return result


def entry(rule, text, organization, debit, credit, amount, debit_subconto=(), credit_subconto=(), **extra) -> dict | None:
    """One entry of «Управлінський»: the rule code and the text go to the content; None for a zero amount."""
    amount = money(amount)
    if not amount:
        return None
    if amount < 0:
        # a negative amount is the same entry the other way round
        debit, credit, debit_subconto, credit_subconto, amount = credit, debit, credit_subconto, debit_subconto, -amount
    debit_account, credit_account = account(debit), account(credit)
    if not debit_account or not credit_account:
        return None
    row = {
        "organization": organization,
        "debit_account": debit_account,
        "credit_account": credit_account,
        "amount": amount,
        "content": f"{rule}: {text}",
        **extra,
    }
    for side, name, values in (("debit", debit_account, debit_subconto), ("credit", credit_account, credit_subconto)):
        for number, (kind, value) in _subconto(name, values).items():
            row[f"subconto_{side}_{number}"] = value
            row[f"subconto_{side}_type_{number}"] = kind
    return row
