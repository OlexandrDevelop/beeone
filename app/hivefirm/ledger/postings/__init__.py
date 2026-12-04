# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Registry of posting rules «document → entries» (docs/бухоблік/проводки-документів.md).

A rule is a function registered with ``@rule(code, doctype, ...)``. It gets a ``PostingContext`` (the document and the source
row) and returns a list of entry dicts with the keys ``dr``, ``cr``, ``dr_subconto``, ``cr_subconto``, ``amount``, ``qty_dr``,
``qty_cr``, ``currency_dr``, ``currency_cr``, ``currency_amount_dr``, ``currency_amount_cr``, ``content``.
"""

from dataclasses import dataclass, field
from typing import Any, Callable

_RULES: list["Rule"] = []


@dataclass
class PostingContext:
    """What a rule sees: the document and one row of its source (None for the header)."""

    doc: Any
    row: Any = None
    source: str = "header"
    extra: dict = field(default_factory=dict)


@dataclass
class Rule:
    code: str
    doctype: str
    func: Callable
    operation: str | None = None
    when: Callable | None = None
    source: str = "header"


def _check_source(source: str) -> None:
    if source == "header":
        return
    kind, _sep, name = source.partition(":")
    if kind not in ("table", "register") or not name:
        raise ValueError(f"Unknown posting rule source: {source}")


def rule(code: str, doctype: str, *, operation: str | None = None, when: Callable | None = None, source: str = "header"):
    """Register a posting rule. Registering the same code for the same DocType and operation again replaces the rule."""
    _check_source(source)

    def decorator(func):
        entry = Rule(code, doctype, func, operation, when, source)
        for index, old in enumerate(_RULES):
            if (old.code, old.doctype, old.operation) == (code, doctype, operation):
                _RULES[index] = entry
                break
        else:
            _RULES.append(entry)
        return func

    return decorator


def rules_for(doctype: str, operation: str | None = None) -> list[Rule]:
    """Rules of the DocType in the order of registration. A rule with an operation applies only to that operation."""
    return [r for r in _RULES if r.doctype == doctype and (r.operation is None or r.operation == operation)]


def unregister(code: str, doctype: str) -> None:
    """Remove a rule (for tests that register throw-away rules)."""
    _RULES[:] = [r for r in _RULES if not (r.code == code and r.doctype == doctype)]
