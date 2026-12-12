# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Stock Cost Adjustment document, «Коригування вартості партій» (user 2026-11-25, as
«Корректировка стоимости товаров» of 1С): the cost of a received batch is changed after the receipt.

Source: docs/склад/коригування-вартості-партій.md. The change of every row goes to «Запаси» (quantity 0, the warehouse of
the row) and to the FIFO layer of the receipt document (finance/month_closing/step_cost.py `_landed_per_unit`, the
estimate of the shipment at posting).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "КВП"
DOCTYPE = "Stock Cost Adjustment"
STOCK = "Stock"
MOVEMENT_REGISTERS = [STOCK]
CENT = Decimal("0.01")


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def ensure_movement_registers():
    if not frappe.db.exists("DocType", "Document Movements") or not frappe.db.exists("Register", STOCK):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if wanted != current:
        from beeone_app.hooks import ensure_document_movements

        ensure_document_movements(DOCTYPE, wanted)


def on_doctype_update():
    ensure_movement_registers()


class StockCostAdjustment(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        total = Decimal(0)
        for row in self.get("items") or []:
            if not row.get("receipt_document_type"):
                row.receipt_document_type = "Purchase Receipt"
            if row.receipt_document and not row.get("warehouse") and frappe.get_meta(row.receipt_document_type).has_field("warehouse"):
                row.warehouse = frappe.db.get_value(row.receipt_document_type, row.receipt_document, "warehouse")
            row.delta = float(_money(row.get("cost_after")) - _money(row.get("cost_before")))
            total += _money(row.delta)
        self.total_delta = float(total)

    def before_submit(self):
        ensure_movement_registers()
        rows = self.get("items") or []
        if not rows or not any(row.delta for row in rows):
            frappe.throw(_("Коригування не змінює вартості партій"))
        for row in rows:
            if frappe.db.get_value(row.receipt_document_type, row.receipt_document, "docstatus") != 1:
                frappe.throw(_("Рядок {0}: документ надходження {1} не проведено").format(row.idx, row.receipt_document))

    def make_movements(self):
        stock = []
        for no, row in enumerate(self.get("items") or [], start=1):
            if not row.delta:
                continue
            stock.append({
                "organization": self.organization, "warehouse": row.warehouse, "item": row.item,
                "item_variant": row.get("item_variant") or None, "batch": row.get("batch") or None,
                "customer_order": None, "production_order": None, "qty": 0, "amount": float(_money(row.delta)),
                "direction": "receipt", "line_no": no,
            })
        from beeone_app.finance.management_documents import with_management

        return with_management(self, {STOCK: stock})


def adjustments(organization, end=None, since=None, receipts=None) -> dict:
    """{(receipt document, item, variant, batch): change of the cost} of the posted adjustments up to `end` (`since`:
    only those dated from it)."""
    if not frappe.db.exists("DocType", DOCTYPE):
        return {}
    conditions = ["a.docstatus = 1", "a.organization = %(organization)s"]
    if end:
        conditions.append("a.posting_date <= %(end)s")
    if since:
        conditions.append("a.posting_date >= %(since)s")
    if receipts is not None:
        if not receipts:
            return {}
        conditions.append("i.receipt_document in %(receipts)s")
    rows = frappe.db.sql(
        f"""select i.receipt_document, i.item, coalesce(i.item_variant, ''), coalesce(i.batch, ''), sum(i.delta)
        from `tabStock Cost Adjustment Item` i join `tabStock Cost Adjustment` a on a.name = i.parent
        where {' and '.join(conditions)}
        group by i.receipt_document, i.item, coalesce(i.item_variant, ''), coalesce(i.batch, '')""",
        {"organization": organization, "end": end, "since": since, "receipts": tuple(receipts or ())},
    )
    return {(receipt, item, variant, batch): Decimal(str(delta or 0)) for receipt, item, variant, batch, delta in rows}
