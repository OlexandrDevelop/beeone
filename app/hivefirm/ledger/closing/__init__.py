# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Period closing helpers (BUH-009): the aggregate state of the closing steps."""

# from the worst to the best; «skipped» is not counted
WORST_FIRST = ("error", "pending", "warning", "done")


def worst_state(states) -> str:
    """The worst state of the steps: error > pending > warning > done; skipped steps are ignored, all skipped -> skipped."""
    states = list(states)
    for state in WORST_FIRST:
        if state in states:
            return state
    return "skipped"
