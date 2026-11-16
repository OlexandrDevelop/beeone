# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Registry of the parts of the Sales Invoice for Payment document (PRD-007).

Later tasks add their code only in their own files `sales_invoice_for_payment_<part>_checks.py` and
`sales_invoice_for_payment_<part>_movements.py` of this folder; the controller imports them by itself.
Functions take the document; a movements function returns a list of rows of one register.
"""

_SAVE_CHECKS: dict[str, object] = {}
_POST_CHECKS: dict[str, object] = {}
_MOVEMENTS: dict[str, dict[str, object]] = {}


def _key(fn) -> str:
    return f"{fn.__module__}.{fn.__qualname__}"


def save_check(fn):
    """Register a check that runs in validate (every save)."""
    _SAVE_CHECKS[_key(fn)] = fn
    return fn


def post_check(fn):
    """Register a check that runs before submit."""
    _POST_CHECKS[_key(fn)] = fn
    return fn


def movements(register: str):
    """Register a function that returns the rows of `register` for the document."""

    def decorator(fn):
        _MOVEMENTS.setdefault(register, {})[_key(fn)] = fn
        return fn

    return decorator


def run_save_checks(doc) -> None:
    for fn in list(_SAVE_CHECKS.values()):
        fn(doc)


def run_post_checks(doc) -> None:
    for fn in list(_POST_CHECKS.values()):
        fn(doc)


def collect_movements(doc) -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = {}
    for register, functions in _MOVEMENTS.items():
        rows: list[dict] = []
        for fn in functions.values():
            rows.extend(fn(doc) or [])
        result[register] = rows
    return result
