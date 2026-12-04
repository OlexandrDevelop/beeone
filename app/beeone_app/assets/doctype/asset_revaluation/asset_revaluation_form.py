# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Asset Revaluation: the choice of the asset (MAI-076).

Source of truth: docs/майно/переоцінка-майна.md (section «Поведінка полів», field `asset`).
The checks of the record (date, accrued depreciation, balances, fair value) are in the controller.
"""

from beeone_app.assets.doctype.asset_revaluation.asset_revaluation import DOCTYPE, ONCE_METHODS
from beeone_app.core.choice import choice


@choice(DOCTYPE, "asset", message="Актив «{значення}» не можна переоцінити")
def choose_asset(doc, row=None):
    """Assets in use; the low-value group without the methods «100 %» and «50 % + 50 %» (written off at once)."""
    # the methods «100 %» and «50 % + 50 %» exist only in the low-value group, so the method filter is enough
    return {"asset_state": "in_use", "is_group": 0, "depreciation_method": ["not in", list(ONCE_METHODS)]}
