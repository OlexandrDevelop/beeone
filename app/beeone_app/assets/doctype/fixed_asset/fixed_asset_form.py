# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Fixed Asset: the PKU group of an intangible asset (MAI-061).

Source of truth: docs/майно/необоротні-активи.md (Група НМА за ПКУ), docs/майно/перерахування.md.
"""

from beeone_app.assets import enums
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Fixed Asset"


def _get(doc, field):
    return doc.get(field)


def _set(doc, field, value):
    if isinstance(doc, dict):
        doc[field] = value
    else:
        doc.set(field, value)


@on_create(DOCTYPE)
def on_create_intangible_tax_group(doc):
    _set(doc, "intangible_tax_group", None)


@on_copy(DOCTYPE)
def on_copy_intangible_tax_group(doc, source):
    _set(doc, "intangible_tax_group", _get(source, "intangible_tax_group"))


@on_change(DOCTYPE, "intangible_tax_group")
def on_change_intangible_tax_group(doc, row=None):
    """Substitutes the term of the group (PKU art. 138.3.4) unless the term was entered by hand."""
    if _get(doc, "asset_group") != "intangible" or _get(doc, "useful_life_months"):
        return
    minimum = enums.INTANGIBLE_TAX_GROUP_MIN_MONTHS.get(_get(doc, "intangible_tax_group"))
    if minimum:
        _set(doc, "useful_life_months", minimum)



@on_change(DOCTYPE, "asset_group")
def on_change_asset_group_tax_group(doc, row=None):
    """T-2828: the group of the fixed asset by ПКУ ст. 138.3.3 follows the accounting group unless it still fits it."""
    group = _get(doc, "asset_group")
    allowed = enums.ASSET_GROUP_TAX_GROUPS.get(group, ())
    if _get(doc, "tax_group") not in allowed:
        _set(doc, "tax_group", allowed[0] if allowed else None)
