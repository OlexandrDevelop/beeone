# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Shipment: editing and cancelling a posted document — the used quantity is protected (PRD-070).

Source of truth: docs/продажі/видаткова-накладна.md («Скасування проведення і повторне проведення»).
A posted tax invoice (rows of `Tax Invoice Item` with this shipment as the event document and `source_row` = the row
number, or a summary invoice with the shipment among its bases) and a posted commission agent report (the
register «Запаси, передані/прийняті на комісію»: the reports expense `transferred` / `on_hand` under the contract of the
transfer) refer to the shipment. While they exist the quantity of a row cannot be reduced below the used one and the
document cannot be unposted; the text is the same: «За документом оформлено {док}; зменшити кількість неможливо».
The unposting in a closed period is refused by `check_unpost` of PRD-065. Cancelling and rewriting the movements of a
posted document, and the sequence of the cost of the closing of the month, are done by the platform.
"""

from decimal import Decimal

import frappe
from frappe.utils import cint

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_shipment.sales_shipment_items_form import TABLE
from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import save_check
from beeone_app.sales.doctype.sales_shipment.sales_shipment_stock_movements import DOCTYPE, _base_qty

COMMISSION_TRANSFER = "commission_transfer"
COMMISSION_REPORT = "Commission Agent Report"
CONSIGNMENT = "Consignment Stock"
TAX_INVOICE_LABEL = "Податкова накладна"
REPORT_LABEL = "Звіт комісіонера"
MESSAGE = "За документом оформлено {document}; зменшити кількість неможливо"


def _tax_invoice_used(doc) -> tuple[dict, str | None]:
    """({row number: qty of the posted tax invoices}, the first posted tax invoice that refers to the shipment)."""
    rows = frappe.db.sql(
        "select t.name, i.source_row, i.qty from `tabTax Invoice Item` i join `tabTax Invoice` t on t.name = i.parent "
        "where t.docstatus = 1 and coalesce(nullif(i.event_document_type, ''), t.base_document_type) = %s "
        "and coalesce(nullif(i.event_document, ''), t.base_document) = %s order by t.creation, t.name",
        (DOCTYPE, doc.name),
    )
    used: dict = {}
    first = None
    for name, source_row, qty in rows:
        first = first or name
        used[cint(source_row)] = used.get(cint(source_row), Decimal(0)) + pricing._dec(qty)
    if not first:
        first = frappe.db.sql(
            "select t.name from `tabTax Invoice Base` b join `tabTax Invoice` t on t.name = b.parent "
            "where t.docstatus = 1 and b.document_type = %s and b.document = %s order by t.creation limit 1",
            (DOCTYPE, doc.name),
        )
        first = first[0][0] if first else None
    return used, first


def _report_sums(doc, key) -> tuple[Decimal, Decimal, str | None]:
    """(quantity transferred by the other documents, quantity used by the reports, the last report) of the key."""
    conditions = ["`organization` = %(organization)s", "`counterparty` = %(counterparty)s", "`contract` = %(contract)s"]
    values = {
        "organization": doc.get("organization"),
        "counterparty": doc.get("counterparty"),
        "contract": doc.get("contract"),
        "own": doc.name,
        "own_type": DOCTYPE,
        "report": COMMISSION_REPORT,
    }
    for field, value in zip(("item", "item_variant", "batch"), key):
        if value:
            conditions.append(f"`{field}` = %({field})s")
            values[field] = value
        else:
            conditions.append(f"(`{field}` IS NULL OR `{field}` = '')")
    where = " and ".join(conditions) + " and `kind` = 'transferred' and `state` = 'on_hand'"
    others = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0) from `tabConsignment Stock` where {where} "
        "and (`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s) "
        "and (`registrar_type` IS NULL OR `registrar_type` != %(report)s)",
        values,
    )[0][0]
    used = frappe.db.sql(
        f"select coalesce(-sum(`qty`), 0), max(`registrar`) from `tabConsignment Stock` where {where} "
        "and `registrar_type` = %(report)s",
        values,
    )[0]
    return Decimal(str(others or 0)), Decimal(str(used[0] or 0)), used[1]


def _transfer_keys(doc) -> dict:
    """{(item, variant, batch): quantity in base units} of the rows of a transfer to a commission agent."""
    keys: dict = {}
    for row in doc.get(TABLE) or []:
        if not row.get("item"):
            continue
        key = (row.item, row.get("item_variant") or None, row.get("batch") or None)
        keys[key] = keys.get(key, Decimal(0)) + _base_qty(row)
    return keys


def _blocked_by_report(doc, keys) -> str | None:
    """The last commission agent report when the quantity of a key would fall below the one it used."""
    for key, qty in keys.items():
        others, used, report = _report_sums(doc, key)
        if used > 0 and others + qty < used:
            return report
    return None


def _throw(label, name):
    frappe.throw(MESSAGE.format(document=f"{label} {name}"))


@save_check
def check_posted_edit(doc):
    """Editing in place: the quantity of a row below the used one is refused."""
    # документ з 1С (перенесення й обмін): 1С — головна для своїх документів, перепроведення в ній цього не забороняє
    if frappe.flags.get("in_migration_utp"):
        return
    before = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    if before is None or before.docstatus != 1 or doc.docstatus != 1:
        return
    used, invoice = _tax_invoice_used(doc)
    rows = {cint(row.idx): pricing._dec(row.get("qty")) for row in doc.get(TABLE) or []}
    for source_row, qty in used.items():
        if source_row and rows.get(source_row, Decimal(0)) < qty:
            _throw(TAX_INVOICE_LABEL, invoice)
    if doc.get("operation_kind") == COMMISSION_TRANSFER:
        report = _blocked_by_report(doc, _transfer_keys(doc))
        if report:
            _throw(REPORT_LABEL, report)


def check_unpost(doc, method=None):
    """Unposting is refused while a posted tax invoice or commission agent report refers to the shipment."""
    # документ з 1С (перенесення й обмін): 1С — головна для своїх документів, перепроведення в ній цього не забороняє
    if frappe.flags.get("in_migration_utp"):
        return
    _used, invoice = _tax_invoice_used(doc)
    if invoice:
        _throw(TAX_INVOICE_LABEL, invoice)
    if doc.get("operation_kind") == COMMISSION_TRANSFER:
        for key in _transfer_keys(doc):
            _others, used, report = _report_sums(doc, key)
            if used > 0:
                _throw(REPORT_LABEL, report)
