# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Masking of secrets of the bank exchange (GRO-290). Source of truth: docs/гроші/обмін-з-банком.md, "Поведінка при помилці"."""

MASK = "***"


def mask(text, secrets):
    """Replace every value of `secrets` in `text` with `***`. Empty values are ignored; longer values go first."""
    if text is None:
        return text
    text = str(text)
    for secret in sorted({str(s) for s in (secrets or []) if s not in (None, "")}, key=len, reverse=True):
        text = text.replace(secret, MASK)
    return text
