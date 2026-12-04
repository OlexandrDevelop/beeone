# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Registry of the statement format handlers of the bank exchange (GRO-283).
Source of truth: docs/гроші/обмін-з-банком.md, "Алгоритм завантаження".

A parser is `parse(run) -> list[dict]`; a row has the keys `operation_date`, `amount`, `counterparty_iban`,
`counterparty_code`, `counterparty_name`, `bank_document_number`, `payment_purpose`, `external_id`.
The file parsers (GRO-284) and the API parsers (GRO-285) replace the entries with `register_parser`.
The names are also given to the platform as `beeone_exchange_handlers` (EXCHANGE_HANDLERS in platform.py).
"""

import frappe

ROW_KEYS = (
    "operation_date",
    "amount",
    "counterparty_iban",
    "counterparty_code",
    "counterparty_name",
    "bank_document_number",
    "payment_purpose",
    "external_id",
)
FORMATS = ("ibank2", "privat24", "monobank", "generic")


def _not_implemented(fmt):
    def parse(run):
        frappe.throw(f"Читання формату {fmt} ще не реалізовано")

    parse.__name__ = f"parse_{fmt}"
    return parse


PARSERS = {fmt: _not_implemented(fmt) for fmt in FORMATS}


def register_parser(fmt, parse):
    """Set the parser of a format (GRO-284, GRO-285)."""
    PARSERS[fmt] = parse


def get_parser(fmt):
    parse = PARSERS.get(fmt)
    if parse is None:
        frappe.throw(f"Формат {fmt} не підтримується правилом обміну")
    return parse


def _platform_handler(fmt):
    def handler(rule=None, run=None, **kwargs):
        """Platform entry of the format: parse the run and return the rows."""
        return {"created": 0, "updated": 0, "errors": [], "rows": get_parser(fmt)(run)}

    handler.__name__ = fmt
    handler.directions = ["in"]
    handler.headless = True
    return handler


for _fmt in FORMATS:
    globals()[_fmt] = _platform_handler(_fmt)

EXCHANGE_HANDLERS = {fmt: f"beeone_app.money.bank_exchange.handlers.{fmt}" for fmt in FORMATS}
