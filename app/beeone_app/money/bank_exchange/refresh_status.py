# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Mode `refresh_status` of the bank exchange (GRO-285). Source of truth: docs/гроші/обмін-з-банком.md, "Режими", "Алгоритм вивантаження" п. 4.

For an API format (Privat24, Monobank) of the rule: (a) loads the new operations from the date of the last
load to today by the pipeline of GRO-283; (b) asks the bank for the status of the orders of the account in
state `sent`: accepted - nothing changes (waits for the statement), rejected - `rejected`. `paid` is never set here:
only a write-off created from the statement does it (GRO-287).
"""

import frappe
from frappe.utils import add_days, getdate, today

from beeone_app.money.bank_exchange.settings import _options

ORDER = "Payment Order"
RUN = "Bank Exchange Run"
FALLBACK_DAYS = 7


def _period(account, fmt):
    from beeone_app.money.data.bank_exchange_formats import create_bank_exchange_formats, get_format

    create_bank_exchange_formats()
    end = getdate(today())
    last = frappe.db.sql("select max(operation_date) from `tabBank Statement Line` where bank_account = %s", account)[0][0]
    start = getdate(last) if last else add_days(end, -FALLBACK_DAYS)
    max_days = get_format(fmt).get("period_max_days")
    if max_days and (end - start).days + 1 > max_days:
        start = add_days(end, 1 - max_days)
    return start, end


def refresh_status(rule_name):
    """Refresh the statuses and load the new operations of the API rule `rule_name`."""
    from beeone_app.money.bank_exchange import import_pipeline
    from beeone_app.money.doctype.bank_exchange_run.bank_exchange_run_form import is_api_format

    options = _options(rule_name)
    account, fmt = options.get("bank_account"), options.get("statement_format")
    if not account or not is_api_format(fmt):
        frappe.throw("Оновлення статусів доступне лише для API-форматів")

    start, end = _period(account, fmt)
    run = frappe.get_doc(
        {
            "doctype": RUN,
            "mode": "refresh_status",
            "organization": frappe.db.get_value("Bank Account", account, "owner"),
            "bank_account": account,
            "statement_format": fmt,
            "exchange_rule": rule_name,
            "period_from": start,
            "period_to": end,
            "auto_post": 1 if options.get("auto_post") else 0,
        }
    ).insert(ignore_permissions=True)

    result = import_pipeline.orchestrate(run)
    result["orders"] = update_order_states(run)
    return result


def update_order_states(run):
    """Ask the bank about the `sent` orders of the account; returns {order: new state} of the changed ones."""
    if run.statement_format != "privat24":
        return {}
    from beeone_app.money.bank_exchange.parsers.privat24 import payment_status

    changed = {}
    for order in frappe.get_all(ORDER, filters={"bank_account": run.bank_account, "order_state": "sent"}, pluck="name"):
        try:
            state = payment_status(run, order)
        except Exception:
            continue  # the next scheduled run asks again
        if state == "rejected":
            frappe.db.set_value(ORDER, order, "order_state", "rejected")
            changed[order] = "rejected"
    return changed


def handler(rule=None, run=None, **kwargs):
    """Platform entry (`bank_exchange` of beeone_exchange_handlers): `run_due` calls it by the schedule of the rule."""
    result = refresh_status(rule.name if hasattr(rule, "name") else rule)
    errors = [{"message": result.get("summary")}] if result.get("status") == "Failed" else []
    return {"created": result.get("loaded", 0), "updated": len(result.get("orders") or {}), "errors": errors}


handler.directions = ["in"]
handler.headless = True
