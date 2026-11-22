"""VZR-036: Returnable Packaging Report (1C: «Ведомость по возвратной таре»).

Quantity (opening, receipt, expense, closing) and deposit amount at the end of the period from the
Returnable Packaging register. Rows: direction -> counterparty -> packaging item (optionally by contract).
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from hivefirm.settlements.enums import PackagingDirection

REGISTER = "Returnable Packaging"
DIRECTIONS = ("ours_at_counterparty", "counterparty_at_us")
VARIANTS = {
    "Our Packaging At Customers": "ours_at_counterparty",
    "Suppliers Packaging": "counterparty_at_us",
}
MEASURES = ("qty_opening", "qty_in", "qty_out", "qty_closing", "amount")


def get_filters():
    return [
        {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization", "reqd": 1},
        {"fieldname": "date_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
        {"fieldname": "date_to", "label": "Period To", "fieldtype": "Date", "reqd": 1, "default": "Today"},
        {"fieldname": "variant", "label": "Report Variant", "fieldtype": "Select",
         "options": "\n" + "\n".join(VARIANTS)},
        {"fieldname": "direction", "label": "Packaging Direction", "fieldtype": "Select",
         "options": "\n" + "\n".join(DIRECTIONS)},
        {"fieldname": "counterparty", "label": "Counterparty", "fieldtype": "Link", "options": "Counterparty"},
        {"fieldname": "item", "label": "Packaging", "fieldtype": "Link", "options": "Item"},
        {"fieldname": "by_contract", "label": "By Contract", "fieldtype": "Check", "default": "0"},
    ]


def get_columns(by_contract=False):
    def num(fieldname, label, precision):
        return {"fieldname": fieldname, "label": label, "fieldtype": "Float" if precision == 3 else "Currency",
                "precision": precision, "width": 130}

    columns = [
        {"fieldname": "name", "label": "Group", "fieldtype": "Data", "width": 280},
        {"fieldname": "direction", "label": "Packaging Direction", "fieldtype": "Data", "hidden": 1},
        {"fieldname": "counterparty", "label": "Counterparty", "fieldtype": "Link", "options": "Counterparty",
         "hidden": 1},
        {"fieldname": "contract", "label": "Contract", "fieldtype": "Link", "options": "Counterparty Contract",
         "width": 160 if by_contract else 0, "hidden": 0 if by_contract else 1},
        {"fieldname": "item", "label": "Packaging", "fieldtype": "Link", "options": "Item", "hidden": 1},
    ]
    return columns + [
        num("qty_opening", "Quantity Opening", 3),
        num("qty_in", "Transferred / Received", 3),
        num("qty_out", "Returned", 3),
        num("qty_closing", "Quantity Closing", 3),
        num("amount", "Deposit Amount Closing", 2),
    ]


def _validate(filters):
    filters.date_from = filters.get("date_from") or nowdate()[:8] + "01"
    filters.date_to = filters.get("date_to") or nowdate()
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_("Period From must not be later than Period To"))
    if not filters.get("organization"):
        frappe.throw(_("Organization is required"))
    if filters.get("variant"):
        variant_direction = VARIANTS.get(filters.variant)
        if variant_direction and not filters.get("direction"):
            filters.direction = variant_direction
    if filters.get("item") and not frappe.db.get_value("Item", filters.item, "is_returnable_packaging"):
        frappe.throw(_("Item {0} is not a returnable packaging").format(filters.item))


def _register_rows(filters, by_contract):
    """Register rows summed by direction, counterparty, (contract) and item, without the all-zero ones."""
    conditions = ["organization = %(organization)s", "posting_date <= %(date_to)s"]
    values = {"organization": filters.organization, "date_to": filters.date_to, "date_from": filters.date_from}
    for field in ("direction", "counterparty", "item"):
        if filters.get(field):
            conditions.append(f"{field} = %({field})s")
            values[field] = filters[field]
    contract_select = "contract," if by_contract else ""
    contract_group = ", contract" if by_contract else ""
    rows = frappe.db.sql(
        f"""
        select direction, counterparty, {contract_select} item,
            sum(case when posting_date < %(date_from)s then
                (case when movement = 'receipt' then quantity else -quantity end) else 0 end) as qty_opening,
            sum(case when posting_date >= %(date_from)s and movement = 'receipt' then quantity else 0 end) as qty_in,
            sum(case when posting_date >= %(date_from)s and movement = 'expense' then quantity else 0 end) as qty_out,
            sum(case when movement = 'receipt' then quantity else -quantity end) as qty_closing,
            sum(case when movement = 'receipt' then amount else -amount end) as amount
        from `tabReturnable Packaging`
        where {' and '.join(conditions)}
        group by direction, counterparty{contract_group}, item
        order by direction, counterparty, item
        """,
        values,
        as_dict=True,
    )
    return [r for r in rows if any(flt(r[m]) for m in MEASURES)]


def get_data(filters):
    """Aggregate register rows by direction, counterparty, (contract) and item; Python-side group rows."""
    rows = _register_rows(filters, cint(filters.get("by_contract")))

    data = []
    for direction in DIRECTIONS:
        d_rows = [r for r in rows if r.direction == direction]
        if not d_rows:
            continue
        data.append(_group(PackagingDirection.label(direction), d_rows, 0, direction=direction))
        for counterparty in dict.fromkeys(r.counterparty for r in d_rows):
            c_rows = [r for r in d_rows if r.counterparty == counterparty]
            data.append(_group(counterparty, c_rows, 1, direction=direction, counterparty=counterparty))
            for r in c_rows:
                data.append({
                    "name": r.item, "direction": direction, "counterparty": counterparty,
                    "contract": r.get("contract"), "item": r.item, "indent": 2,
                    **{m: flt(r[m], 3 if m != "amount" else 2) for m in MEASURES},
                })
    return data


def _group(name, rows, indent, **keys):
    return {"name": name, "indent": indent, "is_group": 1, **keys,
            **{m: flt(sum(flt(r[m]) for r in rows), 2 if m == "amount" else 3) for m in MEASURES}}


REPORT = "Returnable Packaging Report"
DIMENSIONS = (
    ("direction", "Packaging Direction"),
    ("counterparty", "Counterparty"),
    ("contract", "Contract"),
    ("item", "Packaging"),
)


def get_report_structure(filters=None):
    """The tab «Структура»: direction → counterparty → packaging, as the rows are by default; the resources are the
    quantity at the start over the one at the end and the transferred over the returned."""
    from hivefirm.ledger.report import structure

    return structure.declare(
        DIMENSIONS,
        ["direction", "counterparty", "item"],
        [
            ("quantity", "Quantity", (("qty_opening", "Opening"), ("qty_closing", "Closing"))),
            ("movement", "Movement", (("qty_in", "Transferred / Received"), ("qty_out", "Returned"))),
        ],
    )


def _grouped(filters, chosen):
    """The register rows under the levels the user chose, with the totals of every group (the text in «Group»)."""
    from hivefirm.finance.report import levels

    rows = [
        {**r, **{m: flt(r[m], 3 if m != "amount" else 2) for m in MEASURES}}
        for r in _register_rows(filters, "contract" in chosen)
    ]
    dimensions = {
        "direction": (
            lambda r: DIRECTIONS.index(r["direction"]) if r["direction"] in DIRECTIONS else len(DIRECTIONS),
            lambda r: PackagingDirection.label(r["direction"]),
        ),
        "counterparty": levels.link("counterparty", "Counterparty"),
        "contract": levels.link("contract", "Counterparty Contract"),
        "item": levels.link("item", "Item"),
    }
    data = levels.group_rows(rows, chosen, dimensions, dict.fromkeys(MEASURES, "sum")) or []
    for row in data:
        row["name"] = row.pop(levels.GROUP_FIELD)
    return data


def execute(filters=None):
    from hivefirm.finance.report import levels
    from hivefirm.ledger.report import structure

    filters = frappe._dict(filters or {})
    _validate(filters)
    declared, settings = get_report_structure(filters), structure.settings_of(REPORT)
    chosen = levels.chosen(declared, settings)
    if chosen:
        columns, data = get_columns(cint(filters.get("by_contract")) or "contract" in chosen), _grouped(filters, chosen)
    else:
        columns, data = get_columns(cint(filters.get("by_contract"))), get_data(filters)
    return structure.stack(columns, data, declared, settings)
