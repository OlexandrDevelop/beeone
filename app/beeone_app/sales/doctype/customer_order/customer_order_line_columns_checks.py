# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order: the text of the docs for an empty `vat_rate` of a row (PRD-027).

`vat_rate` is mandatory in the child table, so the platform would refuse the row with its own text. The file name sorts
after `customer_order_item_row_checks.py` (PRD-024, choice of the item first) and before
`customer_order_lines_checks.py` (PRD-026, which has its own text for the rate), and the registry runs the checks in that order.
"""

from beeone_app.sales.doctype.customer_order.customer_order_post_checks import _canceled, _missing, numbered_rows
from beeone_app.sales.doctype.customer_order.customer_order_registry import save_check


@save_check
def check_vat_rate_column(doc):
    if _canceled(doc):
        return
    for list_name, no, row in numbered_rows(doc):
        if row.get("item") and not row.get("vat_rate"):
            _missing("Ставка ПДВ", no, list_name)
