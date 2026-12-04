# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Debt Offset, kind «Між організаціями»: the second organization and the counterparties of both sides (VZR-021).

Source of truth: docs/взаєморозрахунки/взаємозалік.md (fields `second_organization`, `second_counterparty`,
`counterparty`). The counterparties are taken from `own_counterparty` of the organizations, never searched by EDRPOU.
The server checks are in debt_offset_interorg_checks.py; `mirror_contract` choices are VZR-022.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change
from beeone_app.settlements.doctype.debt_offset.debt_offset_header_form import (
    _get,
    _set,
    counterparty_choice as header_counterparty_choice,
)

DOCTYPE = "Debt Offset"
KIND = "inter_organization"
MIRROR_TABLES = ("customer_debts", "supplier_debts")


def _is_interorg(doc):
    return _get(doc, "operation_kind") == KIND


def own_counterparty(organization):
    """The counterparty that represents the organization in other organizations (None when not set)."""
    if not organization:
        return None
    return frappe.db.get_value("Organization", organization, "own_counterparty") or None


def _clear_mirror_contracts(doc):
    for table in MIRROR_TABLES:
        for row in _get(doc, table, []) or []:
            _set(row, "mirror_contract", None)


def _substitute_second_counterparty(doc):
    _set(doc, "second_counterparty", own_counterparty(_get(doc, "organization")))


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "second_organization")
def on_change_second_organization(doc, row=None):
    if not _is_interorg(doc):
        return
    second = _get(doc, "second_organization")
    _set(doc, "counterparty", own_counterparty(second))
    _substitute_second_counterparty(doc)
    _clear_mirror_contracts(doc)


@on_change(DOCTYPE, "organization")
def on_change_first_organization(doc, row=None):
    """Addition to VZR-020: the representative of the new first organization, and a second equal to it is cleared."""
    if not _is_interorg(doc):
        return
    second = _get(doc, "second_organization")
    if not second:
        return
    if second == _get(doc, "organization"):
        _set(doc, "second_organization", None)
        return
    _substitute_second_counterparty(doc)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "second_organization", message="Друга організація має відрізнятися від першої")
def second_organization_choice(doc, row=None):
    filters = {"deletion_mark": 0}
    if _get(doc, "organization"):
        filters["name"] = ["!=", _get(doc, "organization")]
    return filters


@choice(DOCTYPE, "second_counterparty", message="Контрагент не представляє першу організацію")
def second_counterparty_choice(doc, row=None):
    if _get(doc, "operation_kind") == "counter_claims":
        # the creditor of «Зустрічні вимоги» (another card of the company): any supplier
        return {"deletion_mark": 0, "is_group": 0, "is_supplier": 1}
    return {"deletion_mark": 0, "is_group": 0, "own_organization": _get(doc, "organization") or ["is", "set"]}


@choice(DOCTYPE, "counterparty", message="Контрагент „{значення}“ не підходить для взаємозаліку")
def counterparty_choice(doc, row=None):
    """The choice of VZR-020 (registered per field, so it is repeated here) plus the second organization."""
    filters = dict(header_counterparty_choice(doc, row) or {})
    if _is_interorg(doc):
        filters["own_organization"] = _get(doc, "second_organization") or ["is", "set"]
    return filters
