# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-249: registry of the express checks of accounting methodology.

Source of truth: docs/бухоблік/звіт-експрес-перевірка.md. A check is registered with
@check(code, group, severity) and returns a list of problems {message, document, ...};
the checks never write to the database. The checks themselves are BUH-250, BUH-251.
"""

SEVERITY_ERROR = "Помилка"
SEVERITY_WARNING = "Попередження"
SEVERITIES = (SEVERITY_ERROR, SEVERITY_WARNING)

GROUP_DOCUMENTS = "Документи"
GROUP_BALANCE = "Сальдо"
GROUP_VAT = "ПДВ"
GROUP_SETTLEMENTS = "Розрахунки"
GROUP_CLOSING = "Закриття"
GROUP_ASSETS = "Майно"
GROUP_PROVISIONS = "Резерви"
GROUP_CASH = "Гроші"
GROUPS = (
    GROUP_DOCUMENTS,
    GROUP_BALANCE,
    GROUP_VAT,
    GROUP_SETTLEMENTS,
    GROUP_CLOSING,
    GROUP_ASSETS,
    GROUP_PROVISIONS,
    GROUP_CASH,
)

REGISTRY = {}


def check(code, group, severity):
    """Register a check: fn(organization, date_from, date_to) -> list of problems."""
    if group not in GROUPS:
        raise ValueError(f"Unknown check group: {group}")
    if severity not in SEVERITIES:
        raise ValueError(f"Unknown severity: {severity}")

    def register(fn):
        if code in REGISTRY:
            raise ValueError(f"Duplicate check code: {code}")
        fn.code, fn.group, fn.severity = code, group, severity
        REGISTRY[code] = fn
        return fn

    return register


def _pending(organization, date_from, date_to):
    """The conditions of the check are implemented in BUH-250, BUH-251."""
    return []


def _register_stub(code, group, severity):
    def stub(organization, date_from, date_to):
        return _pending(organization, date_from, date_to)

    stub.__name__ = code
    check(code, group, severity)(stub)


for _code, _group, _severity in (
    ("unposted_document", GROUP_DOCUMENTS, SEVERITY_WARNING),
    ("no_entries", GROUP_DOCUMENTS, SEVERITY_ERROR),
    ("red_balance", GROUP_BALANCE, SEVERITY_ERROR),
    ("negative_stock", GROUP_BALANCE, SEVERITY_ERROR),
    ("aux_account_balance", GROUP_BALANCE, SEVERITY_ERROR),
    ("vat_unmatched", GROUP_VAT, SEVERITY_WARNING),
    ("advances_offset", GROUP_SETTLEMENTS, SEVERITY_WARNING),
    ("closing_not_done", GROUP_CLOSING, SEVERITY_ERROR),
    ("classes_not_closed", GROUP_CLOSING, SEVERITY_ERROR),
    ("depreciation_missing", GROUP_ASSETS, SEVERITY_ERROR),
    ("provisions_missing", GROUP_PROVISIONS, SEVERITY_WARNING),
    ("cash_limit", GROUP_CASH, SEVERITY_ERROR),
):
    _register_stub(_code, _group, _severity)


def run_checks(organization, date_from, date_to, groups=None):
    """Problems of the selected groups (all when omitted): list of dicts with code, group, severity, date."""
    problems = []
    for code, fn in REGISTRY.items():
        if groups is not None and fn.group not in groups:
            continue
        for problem in fn(organization, date_from, date_to) or []:
            problems.append({**problem, "code": code, "group": fn.group, "severity": fn.severity})
    return problems
