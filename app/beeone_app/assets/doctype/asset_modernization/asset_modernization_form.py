# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Asset Modernization: behavior of the header fields and the choice of the asset (MAI-053).

Source of truth: docs/майно/модернізація-майна.md (sections «Поведінка полів › Шапка», «Алгоритми › А1»).
The checks on writing and posting are in the controller; the movements come in MAI-054.
"""

from beeone_app.assets.doctype.asset_modernization.asset_modernization import (
    DOCTYPE,
    _get,
    asset_amount,
    owned_by,
)
from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change

LAND = "land"


def _set(doc, field, value):
    if isinstance(doc, dict):
        doc[field] = value
    else:
        doc.set(field, value)


def _recalc_amount(doc):
    """А1: the amount from the capital investments of the asset on the date (0 without accounting)."""
    _set(doc, "amount", asset_amount(_get(doc, "organization"), _get(doc, "asset"), _get(doc, "posting_date") or None))


@on_change(DOCTYPE, "asset")
def on_change_asset(doc, row=None):
    _recalc_amount(doc)
    _set(doc, "new_useful_life_months", 0)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    _recalc_amount(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The asset that does not belong to the organization (register «Майно») is cleared."""
    asset, organization = _get(doc, "asset"), _get(doc, "organization")
    if asset and not (organization and owned_by(organization, asset)):
        _set(doc, "asset", None)
        _set(doc, "amount", 0)
        _set(doc, "new_useful_life_months", 0)


@choice(DOCTYPE, "asset", message="Актив «{значення}» не можна модернізувати")
def choose_asset(doc, row=None):
    """Assets in use, not the group «Земельні ділянки»; the organization is checked by the register «Майно» on change."""
    return {"asset_state": "in_use", "is_group": 0, "asset_group": ["!=", LAND]}
