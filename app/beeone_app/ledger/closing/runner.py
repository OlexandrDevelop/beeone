# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Period closing runner (BUH-118, docs/бухоблік/закриття-періоду.md): posting, running from a step, cancel, outdating.

Each step К0…К5 runs in its own savepoint of the platform `period_closure`: an error rolls back only the entries of that
step, the step gets the state «error» and the next steps are not run. The result of a step goes to the table «Кроки».
The entries of all steps belong to the closing document (registrar), `is_manual = 0`, the moment is the end of the month.

The closing becomes outdated when a document of the month changes after it: the platform `Sequence` of the organization
moves its boundary back and calls `restore_outdated`, which sets К1–К5 of the later closings to «Не виконано».
"""

import frappe
from frappe import _
from frappe.beeone.period_closure import closure_context, lock_closing, locked_date, set_lock_date as write_lock_date
from frappe.beeone.period_closure import step_savepoint
from frappe.utils import add_months, get_first_day, get_last_day, getdate

from beeone_app.ledger.chart import LEDGER_ENTRY
from beeone_app.ledger.closing import (
    STEP_CODES,
    STEPS,
    _rows,
    record_step_result,
    recalculate_closing_state,
    reset_steps,
    step_name,
)

DOCTYPE = "Ledger Period Closing"
MONTH_CLOSING = "Month Closing"
STEP_DOCTYPE = "Ledger Period Closing Step"
SEQUENCE = "Ledger Period Closing"
RESTORE_METHOD = "beeone_app.ledger.closing.runner.restore_outdated"
STALE_MESSAGE = "Документи місяця змінено після закриття; виконайте закриття знову"
SLOTS = (1, 2, 3)
MONTHS_UK = (
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
)


def month_label(month) -> str:
    """«березень 2026»."""
    month = getdate(month)
    return f"{MONTHS_UK[month.month - 1]} {month.year}"


def _date_text(value) -> str:
    return getdate(value).strftime("%d.%m.%Y")


def _step_function(step):
    """The runner of a step; imported on demand, the steps live in their own modules."""
    from beeone_app.ledger.closing import step_k0, step_k1, step_k2, step_k3, step_k4, step_k5

    return {
        "check": step_k0.run_k0,
        "cost_adjustment": step_k1.run_k1,
        "fx_revaluation": step_k2.run_k2,
        "production_costs": step_k3.run_k3,
        "close_income_expense": step_k4.run_k4,
        "close_result": step_k5.run_k5,
    }[step]


# ---------------------------------------------------------------- checks


def check_unique(doc):
    """One not cancelled closing per (organization, month)."""
    if not doc.organization or not doc.period:
        return
    other = frappe.db.get_value(
        DOCTYPE,
        {
            "organization": doc.organization,
            "period": get_first_day(getdate(doc.period)),
            "docstatus": ["!=", 2],
            "name": ["!=", doc.name or ""],
        },
        "name",
    )
    if other:
        frappe.throw(
            _("Для організації «{0}» за {1} уже є документ закриття періоду {2}").format(
                frappe.get_cached_value("Organization", doc.organization, "title") or doc.organization,
                month_label(doc.period),
                other,
            ),
            frappe.UniqueValidationError,
        )


def check_period_open(doc):
    """The month is not behind the lock date (for the user without an exception role)."""
    from beeone_app.company.policy import lock_date

    locked = lock_date(doc.organization, get_last_day(getdate(doc.period)))
    if locked:
        frappe.throw(
            _("Місяць {0} закрито для змін (дата заборони {1})").format(month_label(doc.period), _date_text(locked)),
            title=_("Закриття періоду"),
        )


def check_next_month_open(doc):
    """A closing is cancelled only when the next month is not closed."""
    following = get_first_day(add_months(getdate(doc.period), 1))
    if frappe.db.exists(DOCTYPE, {"organization": doc.organization, "period": following, "docstatus": 1}):
        frappe.throw(_("Спершу скасуйте закриття {0}").format(month_label(following)), title=_("Закриття періоду"))


# ---------------------------------------------------------------- entries


def _entry_fields() -> list[str]:
    fields = [
        "account_dr", "account_cr", "amount", "qty_dr", "qty_cr", "currency_dr", "currency_cr",
        "currency_amount_dr", "currency_amount_cr", "content", "rule_code", "is_manual",
    ]
    for side in ("dr", "cr"):
        for slot in SLOTS:
            fields += [f"subconto_{side}_{slot}", f"subconto_{side}_kind_{slot}", f"subconto_{side}_doctype_{slot}"]
    return fields


def _entries_except(doc, codes) -> list[dict]:
    """The entries of the document whose rule_code is not in `codes`, in the form `write_entries` takes."""
    fields = _entry_fields()
    filters = {"registrar_type": doc.doctype, "registrar": doc.name}
    if codes:
        filters["rule_code"] = ["not in", list(codes)]
    rows = frappe.get_all(LEDGER_ENTRY, filters=filters, fields=fields, order_by="line_no")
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


def delete_entries(doc, from_step=None) -> None:
    """Delete the entries of the steps from `from_step` (all if None); the entries of the earlier steps stay."""
    from beeone_app.ledger.entry_writer import write_entries

    if from_step is None:
        from frappe.beeone.registers.record_set import RecordSet, register_write

        with register_write():
            RecordSet(LEDGER_ENTRY, doc.doctype, doc.name).delete()
        return
    start = STEPS.index(step_name(from_step))
    codes = [STEP_CODES[step] for step in STEPS[start:]]
    write_entries(doc, _entries_except(doc, codes))


# ---------------------------------------------------------------- run


def persist(doc) -> None:
    """Write the steps and the state of the document that is already saved (posting runs after the save)."""
    for row in _rows(doc):
        if row.name and frappe.db.exists(STEP_DOCTYPE, row.name):
            row.db_update()
        else:
            row.name = row.name or frappe.generate_hash(length=10)
            row.db_insert()
    recalculate_closing_state(doc)
    frappe.db.set_value(doc.doctype, doc.name, "closing_state", doc.closing_state, update_modified=False)


def _record(doc, step, outcome):
    count = getattr(outcome, "entries_count", None)
    amount = getattr(outcome, "entries_amount", None)
    if count is None:
        count = getattr(outcome, "count", 0)
    if amount is None:
        amount = getattr(outcome, "amount", 0)
    record_step_result(doc, step, outcome.state, count, amount, list(outcome.messages or []))


def run(doc, from_step=None):
    """Run the steps in order, from `from_step` (the entries of this and the next steps are rebuilt) or all of them.

    A failed step ends with the state «error» and the next steps are not run; the exception is not raised, the result
    is in the table. Returns the closing_state.
    """
    from beeone_app.ledger.doctype.ledger_period_closing.ledger_period_closing_form import fill_steps

    lock_closing(doc.doctype, doc.name)
    ensure_sequence()
    # a document saved without the table gets the fixed composition
    if not _rows(doc):
        fill_steps(doc)
    start = STEPS.index(step_name(from_step)) if from_step is not None else 0
    reset_steps(doc, STEPS[start] if from_step is not None else None)
    delete_entries(doc, STEPS[start] if from_step is not None else None)
    with closure_context():
        for step in STEPS[start:]:
            with step_savepoint(f"closing_{step}") as result:
                outcome = _step_function(step)(doc)
            if result.error is not None:
                record_step_result(doc, step, "error", messages=[str(result.error)])
                break
            _record(doc, step, outcome)
            if outcome.state == "error":
                break
    persist(doc)
    return doc.closing_state


def run_from_step(doc, step):
    """«Виконати з кроку…»: the closing must be posted and its month open."""
    if int(doc.docstatus or 0) != 1:
        frappe.throw(_("Закриття періоду не проведено"), title=_("Закриття періоду"))
    check_period_open(doc)
    return run(doc, step)


def cancel(doc) -> None:
    """Delete all the entries, the states of the steps are «Не виконано»."""
    lock_closing(doc.doctype, doc.name)
    delete_entries(doc)
    reset_steps(doc)
    persist(doc)


# ---------------------------------------------------------------- lock date


def all_done(doc) -> bool:
    """All the steps are done (К5 may be «Не потрібен»): the form then offers the lock date."""
    rows = _rows(doc)
    return bool(rows) and all(row.get("state") in ("done", "skipped") for row in rows)


def set_lock_date(doc):
    """«Встановити дату заборони редагування на {останній день місяця}»: the record of Period Lock of the organization.

    An existing record keeps its date when it is later. Returns the name of the record.
    """
    end = get_last_day(getdate(doc.period))
    existing = frappe.db.get_value(
        "Period Lock", {"organization": doc.organization}, ["name", "lock_date"], as_dict=True, order_by="lock_date desc"
    )
    if existing:
        value = locked_date(existing.lock_date, end)
        if getdate(existing.lock_date) != value:
            write_lock_date("Period Lock", existing.name, "lock_date", value)
        return existing.name
    lock = frappe.get_doc(
        {"doctype": "Period Lock", "organization_type": "Organization", "organization": doc.organization, "lock_date": end}
    )
    lock.insert(ignore_permissions=True)
    return lock.name


# ---------------------------------------------------------------- outdating


def _sequence_doctypes() -> list[str]:
    """Documents that change the books of an organization: those that write registers, plus the closing itself."""
    from frappe.beeone.registers import meta

    names = []
    for doctype in sorted(set(meta.movement_doctypes()) | {DOCTYPE}):
        doc_meta = frappe.get_meta(doctype)
        if doc_meta.is_submittable and doc_meta.has_field("organization"):
            names.append(doctype)
    return names


def ensure_sequence() -> None:
    """The Sequence of the organization over the documents of the books (idempotent; adds the missing document types)."""
    wanted = _sequence_doctypes()
    if frappe.db.exists("Sequence", SEQUENCE):
        sequence = frappe.get_doc("Sequence", SEQUENCE)
        have = {row.document_type for row in sequence.documents}
        missing = [name for name in wanted if name not in have]
        if not missing:
            return
        for name in missing:
            sequence.append("documents", {"document_type": name})
        sequence.save(ignore_permissions=True)
        return
    frappe.get_doc(
        {
            "doctype": "Sequence",
            "sequence_name": SEQUENCE,
            "mode": "Synchronous",
            "key_fields": "organization",
            "restore_method": RESTORE_METHOD,
            "documents": [{"document_type": name} for name in wanted],
        }
    ).insert(ignore_permissions=True)


def mark_outdated(name) -> None:
    """К1–К5 of the posted closing are «Не виконано» with the message; К0 and the entries stay."""
    doc = frappe.get_doc(DOCTYPE, name)
    first = STEPS.index("cost_adjustment")
    for row in _rows(doc):
        if row.step not in STEPS[first:] or row.state == "skipped":
            continue
        row.state = "pending"
        row.message = _(STALE_MESSAGE)
        row.db_update()
    recalculate_closing_state(doc)
    frappe.db.set_value(DOCTYPE, name, "closing_state", doc.closing_state, update_modified=False)


def restore_outdated(sequence, key, after, until, trigger) -> None:
    """Restore method of the Sequence: the closings after the boundary are outdated by the changed documents."""
    from frappe.beeone.registers.posting import _timedelta

    filters = {"organization": key[0], "docstatus": 1}
    if after is not None:
        filters["posting_date"] = [">=", after.date]
    for row in frappe.get_all(DOCTYPE, filters=filters, fields=["name", "posting_date", "posting_time"]):
        # only the closings strictly after the boundary: the boundary itself may be a closing
        if after is not None and (getdate(row.posting_date), _timedelta(row.posting_time)) <= (after.date, after.time):
            continue
        # the closing that is being posted is not outdated by itself
        if trigger is not None and trigger.doctype == DOCTYPE and trigger.name == row.name:
            continue
        # nor by the management closing of its month: that one posts it (`transfer_to_ledger`) and its К1 reads its result
        if trigger is not None and trigger.doctype == MONTH_CLOSING and _same_month(trigger, row):
            continue
        mark_outdated(row.name)


def _same_month(trigger, row) -> bool:
    month = frappe.db.get_value(MONTH_CLOSING, trigger.name, "period_month")
    return bool(month) and get_first_day(getdate(month)) == get_first_day(getdate(row.posting_date))
