# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Stock Write-off document, «Списання запасів» (SKL-036): structure, numbering, rights.

Header and row behavior (SKL-037, SKL-038), the checks on save and posting (SKL-039); the movements are SKL-040.
Source: docs/склад/списання-запасів.md («Перевірки при записі і проведенні»).
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "СП"
PERIOD_MESSAGE = "Дата документа в закритому періоді"


class StockWriteOff(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        from hivefirm.inventory.doctype.stock_write_off import stock_write_off_form as form

        form.check_header(self)
        form.check_rows(self)

    def before_submit(self):
        from hivefirm.inventory.doctype.stock_write_off import stock_write_off_form as form

        form.check_on_post(self)

    def before_cancel(self):
        from frappe.beeone.registers import posting

        if posting.period_locked(self):
            frappe.throw(PERIOD_MESSAGE)


@frappe.whitelist()
def make_from_count(source_name):
    """Stock Write-off on the basis of a posted Stock Count (SKL-041, А16); registered in `BASIS` by SKL-025."""
    from hivefirm.inventory.doctype.stock_write_off import stock_write_off_form as form

    form.check_count_basis(source_name)
    count = frappe.db.get_value("Stock Count", source_name, ["organization", "warehouse", "department"], as_dict=True)
    doc = frappe.new_doc("Stock Write-off")
    doc.organization = count.organization
    doc.warehouse = count.warehouse
    doc.department = count.department
    doc.stock_count = source_name
    doc.operation_kind = "shortage"
    doc.expense_item = form._default_expense_item("shortage")
    doc.business_line = form._main_business_line()
    doc.culprit = None
    doc.compensation_amount = None
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    form._fill_by_stock_count(doc, source_name)
    return doc
