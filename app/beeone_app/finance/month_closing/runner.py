# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Month closing runner (docs/фінанси/закриття-місяця.md, А9, А10): posting, running of a step, cancel.

Each step runs in its own savepoint of the platform `period_closure`: an error rolls back only that step, the step gets
the state «failed» and the next steps are not run. The steps are cancelled in the reverse order, each deletes its own
movements. `closing_state`: all the enabled steps done — closed; some done or failed — in progress; none — not started.
"""

import frappe
from frappe import _
from frappe.beeone.period_closure import closure_context, lock_closing, step_savepoint
from frappe.utils import add_months, getdate, now_datetime

from beeone_app.finance.month_closing import DOCTYPE, MANDATORY, NEEDED_BY, STEPS, StepResult, delete_rows
from beeone_app.finance.month_closing import step_check

STEP_DOCTYPE = "Month Closing Step"
ISSUE_DOCTYPE = "Month Closing Issue"
STEP_ORDER_LABELS = {
    "check": "Перевірка перед закриттям", "cost": "Собівартість", "exchange_differences": "Курсові різниці",
    "depreciation": "Амортизація майна", "distribution": "Розподіл витрат", "financial_result": "Фінансовий результат",
    "lock": "Блокування періоду",
}


def _step_function(step):
    from beeone_app.finance.month_closing import step_cost, step_depreciation, step_distribution, step_exchange, step_lock, step_result

    return {
        "check": step_check.run_check,
        "cost": step_cost.run_cost,
        "exchange_differences": step_exchange.run_exchange,
        "depreciation": step_depreciation.run_depreciation,
        "distribution": step_distribution.run_distribution,
        "financial_result": step_result.run_result,
        "lock": step_lock.run_lock,
    }[step]


def fill_steps(doc) -> None:
    """The fixed composition: one row per step; «Амортизація» by `use_fixed_assets`, «Курсові різниці» by `use_multi_currency`."""
    from beeone_app.company.settings import get_setting

    if len(doc.get("steps") or []) == len(STEPS):
        # a closing filled before the order of the steps changed (depreciation before the cost) shows them in the run order
        rows = sorted(doc.get("steps"), key=lambda row: STEPS.index(row.step) if row.step in STEPS else len(STEPS))
        for number, row in enumerate(rows, start=1):
            row.idx = number
        doc.set("steps", rows)
        return
    off = {"depreciation": not get_setting("use_fixed_assets"), "exchange_differences": not get_setting("use_multi_currency")}
    doc.set("steps", [])
    for number, step in enumerate(STEPS, start=1):
        enabled = not off.get(step, False) and (step != "lock" or bool(doc.get("lock_after")))
        doc.append(
            "steps",
            {"idx": number, "step": step, "enabled": int(enabled or step in MANDATORY), "mandatory": int(step in MANDATORY),
             "step_state": "pending"},
        )


def row_of(doc, step):
    for row in doc.get("steps") or []:
        if row.step == step:
            return row
    raise ValueError(f"The closing has no step {step}")


def recalculate_state(doc) -> str:
    states = [row.step_state for row in doc.get("steps") or [] if row.enabled]
    if states and all(state == "done" for state in states):
        doc.closing_state = "closed"
    elif any(state in ("done", "failed") for state in states):
        doc.closing_state = "in_progress"
    else:
        doc.closing_state = "not_started"
    return doc.closing_state


def persist(doc) -> None:
    """Write the steps, the remarks and the state of the saved document (posting runs after the save)."""
    recalculate_state(doc)
    for table, child in (("steps", STEP_DOCTYPE), ("issues", ISSUE_DOCTYPE)):
        frappe.db.delete(child, {"parent": doc.name, "parentfield": table})
        for number, row in enumerate(doc.get(table) or [], start=1):
            row.parent, row.parenttype, row.parentfield, row.idx = doc.name, doc.doctype, table, number
            row.name = frappe.generate_hash(length=10)
            row.db_insert()
    frappe.db.set_value(
        doc.doctype, doc.name, {"closing_state": doc.closing_state, "responsible": frappe.session.user}, update_modified=False
    )


def _start(doc, row) -> None:
    row.step_state, row.started_at, row.finished_at, row.message = "pending", now_datetime(), None, None


def _finish(row, outcome: StepResult) -> None:
    row.step_state = outcome.state
    row.finished_at = now_datetime()
    row.message = "\n".join(str(message) for message in outcome.messages if message) or None


def _blocked_by_errors(doc) -> bool:
    return any(issue.severity == "error" for issue in doc.get("issues") or [])


def run_steps(doc, steps) -> str:
    """Run the given enabled steps in order; an error of a step ends the run, it is shown in the table."""
    lock_closing(doc.doctype, doc.name)
    with closure_context():
        for step in steps:
            row = row_of(doc, step)
            if not row.enabled:
                row.step_state = "skipped"
                continue
            if step != "check":
                # the steps 2–7 need the check without errors
                check_row = row_of(doc, "check")
                if check_row.step_state != "done" or _blocked_by_errors(doc):
                    _finish(row, StepResult("failed", [_("У перевірці є помилки: {0}").format(
                        sum(1 for issue in doc.get("issues") or [] if issue.severity == "error"))]))
                    break
            _start(doc, row)
            delete_rows(doc, step)
            with step_savepoint(f"month_closing_{step}") as result:
                outcome = _step_function(step)(doc)
            if result.error is not None:
                _finish(row, StepResult("failed", [str(result.error)]))
                break
            _finish(row, outcome)
            if outcome.state == "failed":
                break
    persist(doc)
    return doc.closing_state


def run(doc) -> str:
    """Posting = «Виконати закриття»: all the enabled steps in order."""
    fill_steps(doc)
    for row in doc.get("steps"):
        row.step_state = "pending" if row.enabled else "skipped"
    return run_steps(doc, STEPS)


def run_step(doc, step) -> str:
    """Run one step again; the previous mandatory steps must be done."""
    index = STEPS.index(step)
    for earlier in STEPS[:index]:
        row = row_of(doc, earlier)
        if row.enabled and row.mandatory and row.step_state != "done":
            frappe.throw(_("Спочатку виконайте крок „{0}“").format(_(STEP_ORDER_LABELS[earlier])))
    return run_steps(doc, [step])


def cancel_step(doc, step) -> None:
    """Cancel the step and the done steps after it, in the reverse order."""
    from beeone_app.finance.month_closing import step_lock

    lock_closing(doc.doctype, doc.name)
    with closure_context():
        for later in reversed(STEPS[STEPS.index(step):]):
            row = row_of(doc, later)
            if row.step_state not in ("done", "failed"):
                continue
            if later == "lock":
                step_lock.cancel_lock(doc)
            delete_rows(doc, later)
            if later == "check":
                doc.set("issues", [])
            row.step_state, row.started_at, row.finished_at, row.message = "pending", None, None, None
    persist(doc)


def cancel(doc) -> None:
    """Cancel = «Скасувати закриття»: every step is cancelled, the movements are deleted, the lock date is returned."""
    cancel_step(doc, STEPS[0])
    delete_rows_all(doc)


def delete_rows_all(doc) -> None:
    for step in STEPS:
        delete_rows(doc, step)


def check_next_month_open(doc) -> None:
    """A closing is cancelled only when the next month of the organization is not closed."""
    following = add_months(getdate(doc.period_month), 1)
    if frappe.db.exists(DOCTYPE, {"organization": doc.organization, "period_month": following, "docstatus": 1}):
        frappe.throw(_("Спочатку скасуйте закриття наступного місяця"))
