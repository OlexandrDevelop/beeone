# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Request rate limit of the Monobank API (GRO-285). Source of truth: docs/гроші/обмін-з-банком.md, "Відкриті питання".

One request per 60 s per bank account; the time of the last request is kept in the cache under the account key.
When the interval has not passed the run does not call the API: it is postponed with the journal status `Partial`
and the message «Монобанк API: повторний запит можливий через {n} с»; the schedule (`run_due`) repeats it later.

`install()` puts the check in front of `import_pipeline.run_import` (a parser error there is always `Failed`).
"""

import math
import time

import frappe

INTERVAL = 60
MESSAGE = "Монобанк API: повторний запит можливий через {n} с"
KEY = "bank_exchange_monobank_last_request:{account}"


class RateLimited(frappe.ValidationError):
    def __init__(self, seconds):
        self.seconds = seconds
        super().__init__(MESSAGE.format(n=seconds))


def wait_seconds(account):
    """Seconds until the next request of the account is allowed; 0 when it is allowed now."""
    last = frappe.cache().get_value(KEY.format(account=account))
    if not last:
        return 0
    return max(0, math.ceil(INTERVAL - (time.time() - float(last))))


def check_monobank(account):
    wait = wait_seconds(account)
    if wait:
        raise RateLimited(wait)


def touch_monobank(account):
    """Remember the time of a request to the API."""
    frappe.cache().set_value(KEY.format(account=account), time.time())


def postpone(run, seconds):
    """Journal a postponed run (`Partial`, no API call) and return the result of the pipeline."""
    from frappe.beeone.exchange import IMPORT, PARTIAL, journal

    message = MESSAGE.format(n=seconds)
    log = journal(
        "bank_exchange",
        IMPORT,
        PARTIAL,
        rule=run.exchange_rule,
        reference=run.name,
        errors=1,
        details={"summary": message, "loaded": 0, "skipped_duplicates": 0, "created_documents": 0, "errors": [{"message": message}]},
    )
    frappe.db.set_value("Bank Exchange Run", run.name, "exchange_log", log, update_modified=False)
    return {
        "loaded": 0,
        "skipped_duplicates": 0,
        "created_documents": 0,
        "errors": 1,
        "lines": [],
        "status": PARTIAL,
        "summary": message,
        "postponed": seconds,
        "log": log,
    }


def install():
    """Wrap `import_pipeline.run_import` once: a Monobank run inside the interval is postponed."""
    from beeone_app.money.bank_exchange import import_pipeline

    original = import_pipeline.run_import
    if getattr(original, "rate_limited", False):
        return

    def run_import(run_name):
        run = frappe.get_doc("Bank Exchange Run", run_name)
        if run.statement_format == "monobank":
            wait = wait_seconds(run.bank_account)
            if wait:
                run.validate()
                return postpone(run, wait)
        return original(run_name)

    run_import.rate_limited = True
    import_pipeline.run_import = run_import


def register():
    """Connect the API parsers to the registry of GRO-283 and install the rate limit."""
    from beeone_app.money.bank_exchange.handlers import register_parser
    from beeone_app.money.bank_exchange.parsers import monobank, privat24

    register_parser("privat24", privat24.parse)
    register_parser("monobank", monobank.parse)
    install()
