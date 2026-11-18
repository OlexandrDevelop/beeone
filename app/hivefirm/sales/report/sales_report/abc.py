"""PRD-172: ABC analysis of the Sales Report.

Source: docs/продажі/звіт-продажі.md (Варіанти звіту, «ABC-аналіз»). The rows are sorted by `share_percent`
descending; `cumulative_percent` includes the current row; class A while the cumulative share is within
`a_percent`, B within `b_percent`, otherwise C; the first row is always A.
"""

import frappe
from frappe import _
from frappe.utils import flt

DEFAULT_A_PERCENT = 80
DEFAULT_B_PERCENT = 95
THRESHOLDS_ERROR = "Пороги ABC некоректні"
PERCENT_PRECISION = 1
# the cumulative sum of rounded shares may drift from the exact threshold by rounding noise
EPSILON = 1e-9


def check_thresholds(a_percent, b_percent):
    """`0 < a_percent < b_percent <= 100`, otherwise an error."""
    try:
        a_percent, b_percent = float(a_percent), float(b_percent)
    except (TypeError, ValueError):
        frappe.throw(_(THRESHOLDS_ERROR))
    if not 0 < a_percent < b_percent <= 100:
        frappe.throw(_(THRESHOLDS_ERROR))
    return a_percent, b_percent


def abc_classify(rows, a_percent=DEFAULT_A_PERCENT, b_percent=DEFAULT_B_PERCENT) -> list:
    """Rows (dicts with `share_percent`) sorted by the share descending, each with `cumulative_percent` and
    `abc_class`. The input rows are not changed."""
    a_percent, b_percent = check_thresholds(a_percent, b_percent)
    ordered = sorted((dict(row) for row in rows), key=lambda row: -float(row.get("share_percent") or 0))
    cumulative = 0.0
    for index, row in enumerate(ordered):
        cumulative += float(row.get("share_percent") or 0)
        row["cumulative_percent"] = flt(cumulative, PERCENT_PRECISION)
        if index == 0 or cumulative <= a_percent + EPSILON:
            row["abc_class"] = "A"
        elif cumulative <= b_percent + EPSILON:
            row["abc_class"] = "B"
        else:
            row["abc_class"] = "C"
    return ordered
