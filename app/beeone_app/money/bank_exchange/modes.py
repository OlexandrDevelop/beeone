# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Modes of the bank exchange (GRO-009): the values of the `mode` field of Bank Exchange Run."""

MODES = [
    ("import_statement", "Завантаження виписки"),
    ("export_payments", "Вивантаження платежів"),
    ("refresh_status", "Оновлення статусів"),
]


def ids():
    return [ident for ident, _label in MODES]


def options():
    """Options string of a Select field (identifiers, one per line)."""
    return "\n".join(ids())


def label(value):
    """Ukrainian label of a mode identifier."""
    for ident, text in MODES:
        if ident == value:
            return text
    raise KeyError(f"Unknown bank exchange mode '{value}'")
