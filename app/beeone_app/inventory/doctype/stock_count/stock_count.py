# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Stock Count document, «Інвентаризація запасів» (SKL-020): structure, numbering, rights.

Header and row behavior and the checks (stock_count_form.py) are SKL-021…SKL-023; posting is SKL-024.

States: none (STATUS_MACHINES entry: «немає»); the calculated list mark is form.count_status (not_posted /
posted_not_processed / processed). Posting writes no registers (make_movements is empty).
"""

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ІНВ"


class StockCount(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_validate(self):
        # the server recalculates the deviations of the rows (А20); the totals are recalculated by the form hook
        from beeone_app.inventory.doctype.stock_count.stock_count_form import recalc_row

        for row in self.get("inventory") or []:
            recalc_row(row)

    def validate(self):
        from beeone_app.inventory.doctype.stock_count import stock_count_form as form

        form.check_header(self)
        form.check_rows(self)

    def before_submit(self):
        from beeone_app.inventory.doctype.stock_count import stock_count_form as form

        form.check_on_post(self)

    def make_movements(self):
        # the document writes to no register: posting only fixes the result
        return {}

    def before_cancel(self):
        from beeone_app.inventory.doctype.stock_count import stock_count_form as form

        form.check_no_consequences(self)

    def before_update_after_submit(self):
        # editing a posted count in place (П17) is allowed only without posted consequence documents
        from beeone_app.inventory.doctype.stock_count import stock_count_form as form

        form.check_no_consequences(self)
        form.check_rows(self)
        form.calc_stock_count_totals(self)

    def onload(self):
        # availability of the commands «Створити на підставі» (the registry `onload_flag`, SKL-025)
        from beeone_app.inventory.doctype.stock_count import stock_count_form as form

        self.set_onload("count_basis", form.basis_flags(self))

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user


@frappe.whitelist()
def make_transfer_from_count(source_name):
    """Stock Transfer between the bins of a posted Stock Count: surplus bin -> shortage bin by position (SKL-025)."""
    from beeone_app.inventory.doctype.stock_count import stock_count_form as form

    count = frappe.get_doc("Stock Count", source_name)
    count.check_permission("read")
    form.check_posted_basis(count)
    pairs = form.transfer_pairs(count)
    if not pairs:
        frappe.throw(form.NO_BIN_PAIRS, frappe.ValidationError)
    doc = frappe.new_doc("Stock Transfer")
    doc.organization = count.organization
    doc.operation_kind = "between_warehouses"
    doc.warehouse_from = doc.warehouse_to = count.warehouse
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    for surplus, shortage, qty in pairs:
        factor = float(surplus.get("conversion_factor") or 1) or 1.0
        doc.append(
            "inventory",
            {
                "item": surplus.item,
                "item_variant": surplus.get("item_variant"),
                "batch": surplus.get("batch"),
                "bin_from": surplus.bin,
                "bin_to": shortage.bin,
                "uom_doctype": surplus.get("uom_doctype"),
                "uom": surplus.get("uom"),
                "conversion_factor": factor,
                "qty": round(qty / factor, form.QTY_PRECISION),
            },
        )
    return doc
