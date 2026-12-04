"""ZAK-011 report structure: Supplier Orders Analysis.

Data selection, grouping and totals belong to the behavior tasks;
this module defines the shared filter and column contract only.
"""

from copy import deepcopy


FILTERS = [
    {
        "fieldname": "date_from",
        "label": "Period From",
        "fieldtype": "Date",
        "reqd": 1
    },
    {
        "fieldname": "date_to",
        "label": "Period To",
        "fieldtype": "Date",
        "reqd": 1
    },
    {
        "fieldname": "organization",
        "label": "Organization",
        "fieldtype": "Link",
        "options": "Organization"
    },
    {
        "fieldname": "counterparty",
        "label": "Supplier",
        "fieldtype": "MultiSelectList",
        "options": "Counterparty"
    },
    {
        "fieldname": "responsible",
        "label": "Responsible",
        "fieldtype": "Link",
        "options": "Employee"
    },
    {
        "fieldname": "order_state",
        "label": "State",
        "fieldtype": "MultiSelectList",
        "options": "Supplier Order State"
    },
    {
        "fieldname": "state_group",
        "label": "State Group",
        "fieldtype": "Select",
        "options": "\nopen\nin_progress\ncompleted\ncanceled"
    },
    {
        "fieldname": "item",
        "label": "Item",
        "fieldtype": "Link",
        "options": "Item"
    },
    {
        "fieldname": "receipt_warehouse",
        "label": "Receipt Warehouse",
        "fieldtype": "Link",
        "options": "Business Unit"
    },
    {
        "fieldname": "only_overdue",
        "label": "Only Overdue",
        "fieldtype": "Check",
        "default": 0
    },
    {
        "fieldname": "display_currency",
        "label": "Display Currency",
        "fieldtype": "Link",
        "options": "Currency"
    }
]

COLUMNS = [
    {
        "fieldname": "order",
        "label": "Order",
        "fieldtype": "Link",
        "options": "Supplier Order",
        "width": 160
    },
    {
        "fieldname": "order_state",
        "label": "State",
        "fieldtype": "Link",
        "options": "Supplier Order State",
        "width": 140
    },
    {
        "fieldname": "order_amount",
        "label": "Order Amount",
        "fieldtype": "Currency",
        "width": 130
    },
    {
        "fieldname": "ordered_qty",
        "label": "Ordered Qty",
        "fieldtype": "Float",
        "width": 110,
        "precision": 3
    },
    {
        "fieldname": "received_qty",
        "label": "Received Qty",
        "fieldtype": "Float",
        "width": 110,
        "precision": 3
    },
    {
        "fieldname": "unreceived_qty",
        "label": "Remaining To Receive",
        "fieldtype": "Float",
        "width": 130,
        "precision": 3
    },
    {
        "fieldname": "received_percent",
        "label": "Received, %",
        "fieldtype": "Percent",
        "width": 100
    },
    {
        "fieldname": "received_amount",
        "label": "Received Amount",
        "fieldtype": "Currency",
        "width": 130
    },
    {
        "fieldname": "paid_amount",
        "label": "Paid",
        "fieldtype": "Currency",
        "width": 120
    },
    {
        "fieldname": "paid_percent",
        "label": "Paid, %",
        "fieldtype": "Percent",
        "width": 90
    },
    {
        "fieldname": "unpaid_amount",
        "label": "To Pay",
        "fieldtype": "Currency",
        "width": 120
    },
    {
        "fieldname": "expected_date",
        "label": "Expected Date",
        "fieldtype": "Date",
        "width": 110
    },
    {
        "fieldname": "overdue_days",
        "label": "Overdue Days",
        "fieldtype": "Int",
        "width": 100
    }
]


import frappe
from frappe.utils import flt, getdate, nowdate


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


from beeone_app.administration.report import registrar_level

REPORT = "Supplier Orders Analysis"
DETAIL = "order"
SUMS = ("order_amount", "ordered_qty", "received_qty", "unreceived_qty", "received_amount", "paid_amount",
        "unpaid_amount")
QTY_FIELDS = ("ordered_qty", "received_qty", "unreceived_qty")


def get_report_structure(filters=None):
    """The tab «Структура»: the levels are the supplier, the organization, the responsible and the order state; the
    order (the default: the list of orders as before) is the row itself. Resources: ordered over received and
    remaining to receive, the order amount over the received amount, paid over to pay."""
    from beeone_app.administration.report import report_structure

    return report_structure.build(
        dimensions=[
            ("counterparty", "Supplier"), ("organization", "Organization"), ("responsible", "Responsible"),
            ("order_state", "State"), (DETAIL, "Order"), registrar_level.dimension(),
        ],
        default=[DETAIL],
        resources=[
            ("qty", "Ordered Qty", ("ordered_qty", "Ordered Qty"), ("received_qty", "Received Qty"),
             ("unreceived_qty", "Remaining To Receive")),
            ("amounts", "Order Amount", ("order_amount", "Order Amount"), ("received_amount", "Received Amount")),
            ("payment", "Paid", ("paid_amount", "Paid"), ("unpaid_amount", "To Pay")),
        ],
    )


def _documents(rows):
    """{order: [document rows]} of «Документ-реєстратор»: the movements of the register «Замовлення постачальникам»
    by the documents that made them (the order itself, the receipts), in the order of the documents."""
    found = {}
    names = [row["order"] for row in rows if row.get("order")] or [""]
    for row in frappe.get_all(
        "Supplier Orders Register", filters={"supplier_order": ["in", names]},
        fields=["supplier_order", "qty", "registrar_type", "registrar", "posting_date", "posting_time"], limit_page_length=0,
    ):
        key = f"{row.registrar_type}{registrar_level.SEP}{row.registrar}"
        moment = (str(row.posting_date or ""), str(row.posting_time or "").zfill(8))
        entry = found.setdefault(row.supplier_order, {}).setdefault(
            key, {registrar_level.KEY: key, "_reg_date": moment[0], "_reg_time": moment[1], "plus": 0.0, "minus": 0.0})
        if moment < (entry["_reg_date"], entry["_reg_time"]):
            entry["_reg_date"], entry["_reg_time"] = moment
        qty = flt(row.qty)
        entry["plus" if qty > 0 else "minus"] += abs(qty)
    return {order: sorted(docs.values(), key=lambda d: registrar_level.moment([d])) for order, docs in found.items()}


def _with_documents(rows):
    """The rows of the orders, each followed by its documents (the level «Документ-реєстратор», as in 1C): the order
    gives the ordered quantity and amount, a receipt the received quantity and amount (at the price of the order);
    the remaining to receive runs from document to document; a double click opens the document."""
    documents = _documents([row for row in rows if not row.get("is_group")])
    titles = registrar_level.titles({d[registrar_level.KEY] for docs in documents.values() for d in docs})
    out = []
    for row in rows:
        out.append(row)
        if row.get("is_group") or not row.get("order"):
            continue
        ordered, amount = flt(row.get("ordered_qty")), flt(row.get("order_amount"))
        remaining = 0.0
        for entry in documents.get(row["order"], []):
            key = entry[registrar_level.KEY]
            doctype, name = registrar_level.split(key)
            own = doctype == "Supplier Order" and name == row["order"]
            received = 0.0 if own else entry["minus"] - entry["plus"]
            remaining = max(0.0, remaining + entry["plus"] - entry["minus"])
            title = titles.get(key, name)
            out.append({
                "group": title, "indent": (row.get("indent") or 0) + 1, "bo_dims": row.get("bo_dims"),
                "bo_document": registrar_level.document(key, title),
                "order_amount": amount if own else 0.0,
                "ordered_qty": ordered if own else 0.0,
                "received_qty": round(received, 3),
                "unreceived_qty": round(remaining, 3),
                "received_amount": round(amount * received / ordered, 2) if ordered else 0.0,
                "paid_amount": 0.0,
                "unpaid_amount": amount if own else 0.0,
            })
    return out


def _structure(columns, rows):
    """The levels of the tab «Структура» group the orders (a group shows its received and paid percent); the
    stacked layout merges the resources. «Документ-реєстратор» is not a group of orders: the documents of an
    order go under the row of the order."""
    from beeone_app.administration.report import report_structure

    user_settings = report_structure.settings(REPORT)
    structure = get_report_structure()
    levels = report_structure.chosen_levels(structure, user_settings)
    if levels and levels != [DETAIL]:
        by_registrar = registrar_level.KEY in levels
        levels = [level for level in levels if level != registrar_level.KEY]
        if by_registrar and DETAIL not in levels:
            levels.append(DETAIL)
        rows = report_structure.group_rows(
            rows, levels, SUMS, detail=DETAIL, precision={f: 3 for f in QTY_FIELDS},
            label=report_structure.labeller(doctypes={
                "counterparty": "Counterparty", "organization": "Organization", "responsible": "Employee",
            }),
        )
        if by_registrar:
            rows = _with_documents(rows)
        columns = report_structure.with_group_column(columns)
    columns, rows = report_structure.stack(columns, rows, structure, user_settings)
    for row in rows:
        if row.get("is_group"):
            ordered, amount = flt(row.get("ordered_qty")), flt(row.get("order_amount"))
            row["received_percent"] = round(flt(row.get("received_qty")) / ordered * 100, 1) if ordered else 0.0
            row["paid_percent"] = round(flt(row.get("paid_amount")) / amount * 100, 1) if amount else 0.0
    return columns, rows


def execute(filters=None):
    """Analysis of supplier orders (docs/закупівлі/звіт-аналіз-замовлень-постачальникам.md)."""
    filters = frappe._dict(filters or {})
    columns = get_columns()
    if not (filters.get("date_from") and filters.get("date_to")):
        return _structure(columns, [])
    start, end = getdate(filters.date_from), getdate(filters.date_to or nowdate())

    conditions = ["docstatus = 1", "posting_date >= %(start)s and posting_date <= %(end)s"]
    values = {"start": start, "end": end}

    for name in ("organization", "responsible", "receipt_warehouse"):
        if filters.get(name):
            conditions.append(f"{name} = %(f_{name})s")
            values[f"f_{name}"] = filters[name]

    for name in ("counterparty", "order_state"):
        if filters.get(name):
            val = filters[name]
            if isinstance(val, (list, tuple)):
                conditions.append(f"{name} in %(f_{name})s")
            else:
                conditions.append(f"{name} = %(f_{name})s")
            values[f"f_{name}"] = val

    orders = frappe.db.sql(
        f"""select name, order_state, document_amount, receipt_date, counterparty, organization, responsible
            from `tabSupplier Order`
            where {" and ".join(conditions)}
            order by posting_date asc, name asc""",
        values,
        as_dict=True,
    )

    if not orders:
        return _structure(columns, [])

    order_names = [o.name for o in orders]

    ordered_qtys = {}
    for row in frappe.db.sql(
        """select parent, sum(qty) as qty
           from `tabSupplier Order Item`
           where parent in %(names)s
           group by parent""",
        {"names": order_names},
        as_dict=True,
    ):
        ordered_qtys[row.parent] = flt(row.qty)

    reg_balances = {}
    for row in frappe.db.sql(
        """select supplier_order, sum(qty) as qty
           from `tabSupplier Orders Register`
           where supplier_order in %(names)s
           group by supplier_order""",
        {"names": order_names},
        as_dict=True,
    ):
        reg_balances[row.supplier_order] = flt(row.qty)

    rows = []
    for o in orders:
        ordered = ordered_qtys.get(o.name, 0.0)
        unreceived = max(0.0, reg_balances.get(o.name, ordered))
        received = max(0.0, ordered - unreceived)
        rec_percent = round((received / ordered * 100), 1) if ordered else 0.0

        order_amt = flt(o.document_amount)
        rec_amt = round(order_amt * (received / ordered), 2) if ordered else 0.0

        exp_date = o.receipt_date
        overdue_days = 0
        if exp_date and unreceived > 0:
            diff = (end - getdate(exp_date)).days
            if diff > 0:
                overdue_days = diff

        if int(filters.get("only_overdue") or 0) and overdue_days <= 0:
            continue

        rows.append({
            "order": o.name,
            "order_state": o.order_state,
            "order_amount": order_amt,
            "ordered_qty": ordered,
            "received_qty": received,
            "unreceived_qty": unreceived,
            "received_percent": rec_percent,
            "received_amount": rec_amt,
            "paid_amount": 0.0,
            "paid_percent": 0.0,
            "unpaid_amount": order_amt,
            "expected_date": exp_date,
            "overdue_days": overdue_days,
            "counterparty": o.counterparty,
            "organization": o.organization,
            "responsible": o.responsible,
        })

    return _structure(columns, rows)
