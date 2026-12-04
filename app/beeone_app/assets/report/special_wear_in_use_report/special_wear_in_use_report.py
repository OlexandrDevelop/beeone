# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""MAI-051 report «Special Wear In Use Report» (1C: «Ведомость по спецодежде и спецоснастке в эксплуатации»).

Rows: holder (employee or department) → item → lot, over the register «Special Wear In Use»
(docs/майно/звіт-спецодяг-в-експлуатації.md). A lot is a line of a posted issue; it opens the issue document.
"""

import frappe
from frappe import _
from frappe.utils import add_months, flt, getdate

from beeone_app.assets import special_wear

BY_EMPLOYEE = "By Employees"
BY_ITEM = "By Items"
TERM_EXPIRED = "Term Expired"
VARIANTS = (BY_EMPLOYEE, BY_ITEM, TERM_EXPIRED)
SUMS = ("quantity", "cost", "written_off", "remaining")


def _currency(fieldname, label, width=130):
    return {"fieldname": fieldname, "label": label, "fieldtype": "Currency", "width": width, "precision": 2}


COLUMNS = [
    {"fieldname": "group", "label": "Holder / Item / Lot", "fieldtype": "Data", "width": 260},
    {"fieldname": "issue_date", "label": "Issue Date", "fieldtype": "Date", "width": 100},
    {"fieldname": "issue", "label": "Issue Document", "fieldtype": "Link", "options": "Special Wear Issue", "width": 140},
    {"fieldname": "method_term", "label": "Method / Term", "fieldtype": "Data", "width": 160},
    {"fieldname": "quantity", "label": "Quantity", "fieldtype": "Float", "width": 100, "precision": 3},
    _currency("cost", "Cost"),
    _currency("written_off", "Written Off"),
    _currency("remaining", "Remaining Cost"),
    {"fieldname": "term_end", "label": "Term End", "fieldtype": "Date", "width": 100},
]


def get_columns():
    return [dict(c) for c in COLUMNS]


def term_end(lot):
    """Issue date + the term, for the method «Рівномірно» only."""
    if lot.get("writeoff_method") != special_wear.EVEN or not lot.get("issue_date") or not lot.get("useful_life_months"):
        return None
    return add_months(getdate(lot["issue_date"]), lot["useful_life_months"])


def _method_term(lot):
    labels = {"at_once": _("At Once"), "half": _("Half"), "even": _("Evenly")}
    text = labels.get(lot.get("writeoff_method")) or ""
    if lot.get("writeoff_method") == special_wear.EVEN and lot.get("useful_life_months"):
        text = f"{text}, {lot['useful_life_months']} {_('months')}"
    return text


def _holder(lot):
    if lot.get("employee"):
        return "Employee", lot["employee"]
    return "Business Unit", lot.get("department") or ""


def get_lots(filters):
    """The lots on the end of `report_date` with the report fields; the term-expired variant keeps the late ones."""
    filters = frappe._dict(filters or {})
    if not filters.organization:
        frappe.throw(_("Organization is required"))
    at = getdate(filters.report_date or frappe.utils.today())
    register_filters = {"organization": filters.organization}
    for fieldname in ("employee", "department", "item"):
        if filters.get(fieldname):
            register_filters[fieldname] = filters[fieldname]
    rows = []
    for lot in special_wear._lots(at=at, filters=register_filters):
        end = term_end(lot)
        row = frappe._dict(
            lot,
            holder_doctype=_holder(lot)[0],
            holder=_holder(lot)[1],
            issue=str(lot["issue_line"]).rsplit(":", 1)[0],
            method_term=_method_term(lot),
            quantity=flt(lot.get("quantity"), 3),
            cost=flt(lot.get("cost"), 2),
            remaining=flt(lot.get("unexpensed"), 2),
            written_off=flt(flt(lot.get("cost")) - flt(lot.get("unexpensed")), 2),
            term_end=end,
            expired=1 if end and end < at else 0,
        )
        rows.append(row)
    if filters.variant == TERM_EXPIRED:
        rows = [r for r in rows if r.expired]
    return rows


def _title(doctype, name):
    if not name:
        return ""
    return frappe.db.get_value(doctype, name, "title") or name


def _sum(rows):
    return {f: flt(sum(flt(r.get(f)) for r in rows), 3 if f == "quantity" else 2) for f in SUMS}


def _lot_row(lot, indent):
    return {
        "group": lot.issue_line,
        "issue_date": lot.issue_date,
        "issue": lot.issue,
        "method_term": lot.method_term,
        "quantity": lot.quantity,
        "cost": lot.cost,
        "written_off": lot.written_off,
        "remaining": lot.remaining,
        "term_end": lot.term_end,
        "expired": lot.expired,
        "indent": indent,
    }


def _tree(lots, keys, indent=0):
    """Groups `lots` by the first of `keys` (a function giving (label, sort key)), the last level lists the lots."""
    if not keys:
        return [_lot_row(lot, indent) for lot in lots]
    out = []
    groups = {}
    for lot in lots:
        groups.setdefault(keys[0](lot), []).append(lot)
    for (label, _sort), members in sorted(groups.items(), key=lambda kv: kv[0][1]):
        out.append({"group": label, "indent": indent, "is_group": 1, **_sum(members)})
        out.extend(_tree(members, keys[1:], indent + 1))
    return out


def _holder_key(lot):
    title = _title(*_holder(lot))
    return (title, title.lower())


def _item_key(lot):
    title = _title("Item", lot.item)
    return (title, title.lower())


REPORT = "Special Wear In Use Report"
DETAIL = "lot"
DEFAULT_LEVELS = {BY_EMPLOYEE: ["holder", "item", DETAIL], BY_ITEM: ["item", "holder", DETAIL], TERM_EXPIRED: ["holder", DETAIL]}


def get_report_structure(filters=None):
    """The tab «Структура»: the levels are the holder (employee or department), the item and the issue document;
    the lot is the row itself. The default is the grouping of the variant. Resource: the cost, the written-off
    part and the remaining cost one under another."""
    from beeone_app.administration.report import report_structure

    variant = (filters or {}).get("variant") or BY_EMPLOYEE
    return report_structure.build(
        dimensions=[("holder", "Holder"), ("item", "Item"), ("issue", "Issue Document"), (DETAIL, "Lot")],
        default=DEFAULT_LEVELS.get(variant, DEFAULT_LEVELS[BY_EMPLOYEE]),
        resources=[
            ("cost_parts", "Cost", ("cost", "Cost"), ("written_off", "Written Off"), ("remaining", "Remaining Cost")),
        ],
    )


def _structure_rows(lots, levels):
    """The levels of the tab «Структура» over the lots."""
    from beeone_app.administration.report import report_structure

    rows = [{**_lot_row(lot, 0), "holder": _holder(lot), "item": lot.item} for lot in lots]

    def label(key, value):
        if key == "holder":
            return _title(*value) if value and value[1] else frappe._(report_structure.NOT_SPECIFIED)
        if key == "item":
            return _title("Item", value) if value else frappe._(report_structure.NOT_SPECIFIED)
        return value or frappe._(report_structure.NOT_SPECIFIED)

    data = report_structure.group_rows(
        rows, levels, SUMS, detail=DETAIL, label=label, precision={"quantity": 3},
        value=lambda row, key: row.get("group") if key == DETAIL else row.get(key),
    )
    for row in data:
        row.pop("holder", None)
        row.pop("item", None)
    return data


def get_data(filters, levels=None):
    lots = get_lots(filters)
    if levels:
        return _structure_rows(lots, levels)
    variant = (filters or {}).get("variant") or BY_EMPLOYEE
    if variant == BY_ITEM:
        return _tree(lots, [_item_key, _holder_key])
    if variant == TERM_EXPIRED:
        return _tree(lots, [_holder_key])
    return _tree(lots, [_holder_key, _item_key])


def execute(filters=None):
    from beeone_app.administration.report import report_structure

    structure = get_report_structure(filters)
    user_settings = report_structure.settings(REPORT)
    data = get_data(filters, report_structure.chosen_levels(structure, user_settings))
    columns, data = report_structure.stack(get_columns(), data, structure, user_settings)
    return columns, data, None, None, report_summary(filters, data)


def report_summary(filters, data):
    """The header: organization and date."""
    filters = filters or {}
    return [
        {"label": _("Organization"), "value": filters.get("organization") or "", "datatype": "Data"},
        {"label": _("Report Date"), "value": str(getdate(filters.get("report_date") or frappe.utils.today())), "datatype": "Data"},
    ]
