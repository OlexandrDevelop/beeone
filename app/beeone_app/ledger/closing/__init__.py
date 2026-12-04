# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Period closing helpers (BUH-009): the aggregate state of the closing steps."""

# from the worst to the best; «skipped» is not counted
WORST_FIRST = ("error", "pending", "warning", "done")


def worst_state(states) -> str:
    """The worst state of the steps: error > pending > warning > done; skipped steps are ignored, all skipped -> skipped."""
    states = list(states)
    for state in WORST_FIRST:
        if state in states:
            return state
    return "skipped"


# ---------------------------------------------------------------- steps (BUH-111)

# К0…К5 in the order of the document; the code of a step in the ledger is К1…К5 (rule_code)
STEPS = ("check", "cost_adjustment", "fx_revaluation", "production_costs", "close_income_expense", "close_result")
STEP5 = "close_result"
STEP_CODES = {step: f"К{index}" for index, step in enumerate(STEPS)}


def _get(obj, key, default=None):
    value = obj.get(key, default) if hasattr(obj, "get") else getattr(obj, key, default)
    return default if value is None else value


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        obj.set(key, value)


def step_name(step) -> str:
    """The step enum value for a value given as the enum value, the code «К0»…«К5» or the index."""
    if step in STEPS:
        return step
    for name, code in STEP_CODES.items():
        if step == code or str(step).upper() == code.upper():
            return name
    if isinstance(step, int) and 0 <= step < len(STEPS):
        return STEPS[step]
    raise ValueError(f"Unknown closing step: {step}")


def step_code(step) -> str:
    return STEP_CODES[step_name(step)]


def _rows(doc):
    return list(_get(doc, "steps", []) or [])


def _row(doc, step):
    name = step_name(step)
    for row in _rows(doc):
        if _get(row, "step") == name:
            return row
    raise ValueError(f"The document has no closing step {name}")


def recalculate_closing_state(doc):
    """closing_state = the worst state of the steps."""
    rows = _rows(doc)
    _set(doc, "closing_state", worst_state(_get(row, "state") for row in rows) if rows else None)


def record_step_result(doc, step, state, count=0, amount=0, messages=None):
    """Write the result of a step: state, counters, the messages (a line each), the moment; then recalculate closing_state."""
    from frappe.utils import flt, now_datetime

    row = _row(doc, step)
    _set(row, "state", state)
    _set(row, "entries_count", int(count or 0))
    _set(row, "entries_amount", flt(amount, 2))
    _set(row, "message", "\n".join(str(message) for message in (messages or []) if message) or None)
    _set(row, "executed_at", now_datetime())
    recalculate_closing_state(doc)


def reset_steps(doc, from_step=None):
    """Cancel the steps from `from_step` (all if None): «pending» (К5 «skipped» by the periodicity), zero counters, no messages."""
    from beeone_app.ledger.doctype.ledger_period_closing.ledger_period_closing_form import (
        _result_closing_period,
        step5_needed,
    )

    start = STEPS.index(step_name(from_step)) if from_step is not None else 0
    period = _get(doc, "period")
    step5_skipped = bool(period) and not step5_needed(
        _result_closing_period(_get(doc, "organization"), period), period
    )
    for row in _rows(doc):
        name = _get(row, "step")
        if name not in STEPS or STEPS.index(name) < start:
            continue
        _set(row, "state", "skipped" if name == STEP5 and step5_skipped else "pending")
        _set(row, "entries_count", 0)
        _set(row, "entries_amount", 0)
        _set(row, "message", None)
        _set(row, "executed_at", None)
    recalculate_closing_state(doc)


def validate_steps(doc):
    """The composition is fixed: exactly К0…К5 in this order."""
    import frappe

    rows = _rows(doc)
    # a document that is not filled yet (no rows) is checked once the steps are filled
    if rows and tuple(_get(row, "step") for row in rows) != STEPS:
        frappe.throw(
            frappe._("Склад кроків закриття періоду має бути повним і впорядкованим: К0–К5"),
            title=frappe._("Кроки закриття"),
        )


def step_journal_filters(doc, step) -> dict:
    """The filters of the «Журнал проводок» report opened from a step: this document and the step code."""
    return {"registrar": _get(doc, "name"), "rule_code": step_code(step)}
