# A posted Debt Offset is edited in place (П17); its changes are logged.
POSTED_EDITABLE = ["Debt Offset"]
CHANGE_LOG = ["Debt Offset"]

DESK = {
    "settlements": [
        {"doctype": "Debt Offset", "subsection": "Взаємозалік і коригування боргу"},
        {"doctype": "Packaging Return", "subsection": "Зворотна тара"},
    ],
}

POSTED_EDITABLE = [*POSTED_EDITABLE, "Packaging Return"]


# VZR-035: Packaging Return on the basis of a Purchase Receipt («Постачальнику») or a Sales Shipment («Від покупця»).
import frappe
from frappe.utils import flt

_RETURN_BASIS = {
    "Purchase Receipt": ("to_supplier", "make_packaging_return_from_receipt"),
    "Sales Shipment": ("from_customer", "make_packaging_return_from_shipment"),
}


def _make_packaging_return(source_doctype, source_name):
    """A new Packaging Return (not saved): the packaging rows of the invoice limited by the register balance."""
    from beeone_app.settlements import packaging

    kind = _RETURN_BASIS[source_doctype][0]
    source = frappe.get_doc(source_doctype, source_name)
    doc = frappe.new_doc("Packaging Return")
    doc.operation_kind = kind
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    for field in ("organization", "counterparty", "contract", "warehouse"):
        if source.get(field):
            doc.set(field, source.get(field))
    from beeone_app.settlements.doctype.packaging_return import packaging_return as _pr

    direction = _pr.direction_of(kind)
    quantities = {}
    for row in source.get("packaging") or []:
        if row.get("item"):
            quantities[row.item] = quantities.get(row.item, 0.0) + flt(row.get("quantity"), 3)
    for item, quantity in quantities.items():
        filters = {"direction": direction, "counterparty": source.counterparty, "item": item}
        for field in ("organization", "contract"):
            if source.get(field):
                filters[field] = source.get(field)
        left = sum(flt(r.get("quantity"), 3) for r in packaging.balances(filters=filters, group_by=["item"]))
        take = min(quantity, left)
        if take > 0:
            doc.append("packaging", {"item": item, "quantity": take})
    if not doc.get("packaging"):
        frappe.throw(frappe._("Немає тари із залишком до повернення"), frappe.ValidationError)
    from beeone_app.settlements.doctype.packaging_return.packaging_return import recalc_amounts

    recalc_amounts(doc)
    return doc


@frappe.whitelist()
def make_packaging_return_from_receipt(source_name):
    return _make_packaging_return("Purchase Receipt", source_name)


@frappe.whitelist()
def make_packaging_return_from_shipment(source_name):
    return _make_packaging_return("Sales Shipment", source_name)


BASIS = [
    {
        "source": source,
        "target": "Packaging Return",
        "label": "Повернення тари",
        "method": f"beeone_app.settlements.platform.{method}",
        "args": {"source_name": "{name}"},
        "submitted": True,
    }
    for source, (_kind, method) in _RETURN_BASIS.items()
]

# T-2548: «Коригування боргу» and the settlements reports without a menu command
DESK["settlements"].append({"doctype": "Debt Adjustment", "subsection": "Взаємозалік і коригування боргу"})
DESK["settlements"].append({"doctype": "Returnable Packaging", "subsection": "Зворотна тара"})
DESK["settlements"].append({"doctype": "Settlements By Documents", "subsection": "Розрахунки з покупцями і постачальниками", "column": "reps"})
DESK["settlements"].append({"doctype": "Receivables Aging", "subsection": "Розрахунки з покупцями і постачальниками", "column": "reps"})
DESK["settlements"].append({"doctype": "Returnable Packaging Report", "subsection": "Зворотна тара", "column": "reps"})

# T-2779: payment terms, credit lines of the contracts, payment schedules of the documents
# (docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md)
_SCHEDULE = "beeone_app.settlements.payment_schedule"
_CONTROL = "beeone_app.settlements.credit_control.check_supplier_document"
DOC_EVENTS = {
    **{doctype: {"validate": f"{_SCHEDULE}.on_validate"} for doctype in ("Customer Order", "Supplier Order")},
    **{
        doctype: {"validate": f"{_SCHEDULE}.on_validate", "before_submit": [f"{_SCHEDULE}.check_schedule"]}
        for doctype in ("Sales Invoice for Payment", "Sales Shipment", "Supplier Invoice for Payment", "Purchase Receipt")
    },
}
for _doctype in ("Supplier Order", "Supplier Invoice for Payment", "Purchase Receipt"):
    DOC_EVENTS.setdefault(_doctype, {}).setdefault("before_submit", []).append(_CONTROL)

for _section in ("sales", "purchases", "money"):
    DESK.setdefault(_section, [])
    DESK[_section].append({"doctype": "Payment Terms", "subsection": "Графік платежів і кредитні лінії"})
    DESK[_section].append({"doctype": "Payment Terms Bulk Setup", "type": "page", "target": "payment_terms_bulk_setup", "subsection": "Графік платежів і кредитні лінії"})
    for _report in ("Payment Schedule Report", "Debt Aging By Currency", "Credit Line Usage"):
        DESK[_section].append({"doctype": _report, "subsection": "Графік платежів і кредитні лінії", "column": "reps"})
