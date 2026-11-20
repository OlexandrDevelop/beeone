# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Register «Special Wear In Use» (MAI-036): control of negative balances and the queries of lots.

A lot is one line of a posted special wear issue (`issue_line`). Read by the return, the write-off, the monthly
write-off of the cost and the special wear in use report.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from hivefirm.core import balances as core_balances

REGISTER = "Special Wear In Use"
KEY_DIMENSIONS = ("organization", "employee", "department", "item", "issue_line")
RESOURCES = ("quantity", "cost", "unexpensed")
QUANTITY_EPSILON = 0.0005
AMOUNT_EPSILON = 0.005


def _number(value):
    """A quantity without extra zeros and with a decimal comma: 12, 2,5."""
    text = f"{flt(value, 3):f}".rstrip("0").rstrip(".")
    return (text or "0").replace(".", ",")


def _rows(movements):
    """The rows of the register: `movements` is either the rows or the dict {register: rows} of the document."""
    if isinstance(movements, dict):
        return movements.get(REGISTER) or []
    return movements or []


def _holder_title(employee, department):
    if employee:
        return frappe.db.get_value("Employee", employee, "title") or employee
    if department:
        return frappe.db.get_value("Business Unit", department, "title") or department
    return ""


def check_special_wear(doc, movements):
    """Check the lots changed by `doc`: `quantity`, `cost` and `unexpensed` may not go below 0, nobody may override.

    Only lots that the document decreases are checked. The register is already written when the check runs, so the
    balance before the document is the balance after it plus the decrease. On cancelling a posting the sign flips.
    """
    unposting = doc.docstatus == 2
    changes = {}
    for row in _rows(movements):
        key = tuple((row.get(d) or None) for d in KEY_DIMENSIONS)
        old = changes.get(key, (0.0, 0.0, 0.0))
        changes[key] = tuple(o + flt(row.get(r)) for o, r in zip(old, RESOURCES, strict=True))

    for values, delta in changes.items():
        if unposting:
            delta = tuple(-v for v in delta)
        if all(v >= 0 for v in delta):
            continue
        key = dict(zip(KEY_DIMENSIONS, values, strict=True))
        after = core_balances.exact_balance(REGISTER, KEY_DIMENSIONS, key, RESOURCES, lock=True)
        if (
            after["quantity"] >= -QUANTITY_EPSILON
            and after["cost"] >= -AMOUNT_EPSILON
            and after["unexpensed"] >= -AMOUNT_EPSILON
        ):
            continue
        taken = max(-delta[0], 0.0)
        frappe.throw(
            _("У {0} немає {1} в кількості {2}: в експлуатації {3}").format(
                _holder_title(key["employee"], key["department"]),
                frappe.db.get_value("Item", key["item"], "item_name") or key["item"],
                _number(taken),
                _number(after["quantity"] + taken),
            ),
            frappe.ValidationError,
        )


def balances(at=None, filters=None, group_by=None):
    """Balances of the register on the end of day `at` grouped by `group_by` (all dimensions when None)."""
    from frappe.beeone.registers.query import balance as register_balance

    return register_balance(REGISTER, at=at, filters=filters, group_by=group_by, resources=list(RESOURCES))


def _lots(at=None, filters=None, only_positive="quantity"):
    """Lots with a positive balance of `only_positive`, enriched with the issue date and the attributes."""
    rows = [r for r in balances(at=at, filters=filters, group_by=list(KEY_DIMENSIONS)) if flt(r.get(only_positive)) > 0]
    if not rows:
        return []
    lines = [r["issue_line"] for r in rows]
    movements = frappe.get_all(
        REGISTER,
        filters={"issue_line": ["in", lines], "posting_date": ["<=", getdate(at)]},
        fields=[
            "issue_line",
            "direction",
            "posting_date",
            "posting_time",
            "writeoff_method",
            "useful_life_months",
            "months_done",
            "income_expense_item",
        ],
        order_by="posting_date asc, posting_time asc, creation asc",
    )
    info = {}
    for m in movements:
        lot = info.setdefault(m.issue_line, {"issue_date": None, "months_done": 0})
        if m.direction == "receipt" and lot["issue_date"] is None:
            lot["issue_date"] = m.posting_date
            lot["issue_time"] = m.posting_time
            for f in ("writeoff_method", "useful_life_months", "income_expense_item"):
                lot[f] = m.get(f)
        lot["months_done"] = max(lot["months_done"], m.months_done or 0)
    for r in rows:
        lot = info.get(r["issue_line"], {})
        r.update(
            issue_date=lot.get("issue_date"),
            issue_time=lot.get("issue_time"),
            writeoff_method=lot.get("writeoff_method"),
            useful_life_months=lot.get("useful_life_months"),
            months_done=lot.get("months_done", 0),
            income_expense_item=lot.get("income_expense_item"),
        )
    rows.sort(key=lambda r: (r["issue_date"] is None, r["issue_date"], str(r["issue_time"] or ""), r["issue_line"]))
    return rows


def holder_lots(organization, item=None, employee=None, department=None, at=None):
    """Lots of a holder (employee or department) on the end of day `at` by issue date: the oldest first (FIFO).

    Returned and written off by lots in this order. Lots with a zero quantity are not returned.
    """
    filters = {"organization": organization}
    for fieldname, value in (("item", item), ("employee", employee), ("department", department)):
        if value:
            filters[fieldname] = value
    rows = _lots(at=at, filters=filters)
    if employee:
        rows = [r for r in rows if r.get("employee") == employee]
    elif department:
        rows = [r for r in rows if not r.get("employee") and r.get("department") == department]
    return rows


def even_lots(month_end, organization=None):
    """Lots of the method «Рівномірно» with `unexpensed` > 0 on the end of the month (the monthly write-off)."""
    filters = {"organization": organization} if organization else None
    rows = _lots(at=month_end, filters=filters, only_positive="unexpensed")
    return [r for r in rows if r.get("writeoff_method") == "even"]


def holder_balances(at=None, organization=None, item=None):
    """Balances on the end of day `at` by employees and departments (the report)."""
    filters = {k: v for k, v in (("organization", organization), ("item", item)) if v}
    rows = balances(at=at, filters=filters, group_by=["organization", "employee", "department", "item"])
    return [r for r in rows if any(flt(r.get(f)) for f in RESOURCES)]


# ---------------------------------------------------------------- issue to use (MAI-039)

STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
INCOME_EXPENSE = "Income Expense"
MANAGEMENT_ENTRY = "Management Entry"
ISSUE = "Special Wear Issue"
ISSUE_REGISTERS = [STOCK, IN_WAREHOUSES, REGISTER, INCOME_EXPENSE, MANAGEMENT_ENTRY]
HALF = "half"
EVEN = "even"


def lot_name(doc, row):
    """The lot of a line: the document and the line number, `ПЕ-0001:1`."""
    return f"{doc.name}:{row.idx}"


def expensed_for(method, cost):
    """The part of `cost` written off at the issue (А1): all, the half rounded to 0.01, or nothing."""
    cost = flt(cost, 2)
    if method == HALF:
        return flt(round(cost / 2 + 1e-9, 2), 2)
    if method == EVEN:
        return 0.0
    return cost


def _moment(doc):
    return f"{str(doc.get('posting_date') or frappe.utils.today())[:10]} {doc.get('posting_time') or '00:00:00'}"


def issue_lines(doc):
    """The rows of the document with a quantity (the quantity is in the base unit of the item)."""
    return [row for row in doc.get("items") or [] if row.get("item") and flt(row.get("quantity")) > 0]


def calculate_costs(doc):
    """А1: `cost` of every row, the expense of the stock at the cost method of the accounting policy.

    Rows of one position are costed cumulatively, so that the sum of the rows is the cost of their total quantity.
    The balance must not be reduced by this document yet (call before the movements are written).
    """
    from hivefirm.inventory.costing import issue_cost

    taken = {}
    costs = {}
    for row in issue_lines(doc):
        qty = flt(row.quantity)
        before = taken.get(row.item, 0.0)
        taken[row.item] = before + qty

        def cost(total, row=row):
            return issue_cost(doc.organization, doc.warehouse, row.item, total, _moment(doc)) if total else 0.0

        costs[row.name or row.idx] = round(cost(taken[row.item]) - cost(before), 2)
    return costs


def apply_costs(doc, costs):
    """Set `cost` and `expensed` of the rows (and keep them in the database of a saved document)."""
    for row in issue_lines(doc):
        cost = flt(costs.get(row.name or row.idx), 2)
        row.cost = cost
        row.expensed = expensed_for(doc.writeoff_method, cost)
        if row.name and not doc.is_new():
            row.db_set({"cost": row.cost, "expensed": row.expensed}, update_modified=False)


def issue_movements(doc):
    """The movements of the issue: stock expense, lots in use, expense turnover and the management entries."""
    from hivefirm.company.doctype.opening_balance_entry.opening_balance_ledger import _entry

    chart = frappe.get_doc("Chart of Accounts", {"account_doctype": "Management Account"})
    employee = doc.get("employee") if doc.get("recipient_type") == "employee" else None
    stock, in_warehouses, lots, management = [], [], [], []
    total = 0.0
    for row in issue_lines(doc):
        qty, cost, expensed = flt(row.quantity), flt(row.cost, 2), flt(row.expensed, 2)
        dims = {
            "organization": doc.organization,
            "warehouse": doc.warehouse,
            "item": row.item,
            "item_variant": None,
            "batch": None,
            "line_no": row.idx,
        }
        stock.append(
            {**dims, "customer_order": None, "production_order": None, "qty": -qty, "amount": -cost, "direction": "expense"}
        )
        in_warehouses.append({**dims, "bin": None, "qty": -qty, "direction": "expense"})
        lots.append(
            {
                "organization": doc.organization,
                "employee": employee,
                "department": None if employee else doc.department,
                "item": row.item,
                "issue_line": lot_name(doc, row),
                "quantity": qty,
                "cost": cost,
                "unexpensed": flt(cost - expensed, 2),
                "writeoff_method": doc.writeoff_method,
                "useful_life_months": (doc.useful_life_months or 0) if doc.writeoff_method == EVEN else 0,
                "months_done": 0,
                "income_expense_item": doc.income_expense_item,
                "line_no": row.idx,
                "direction": "receipt",
            }
        )
        total += cost
        if cost:
            management.append(
                _entry(
                    doc,
                    chart,
                    "70",
                    "20.1",
                    cost,
                    "Передача спецодягу в експлуатацію",
                    debit_values=(doc.income_expense_item, doc.business_line, doc.department),
                    credit_values=(doc.warehouse, row.item),
                    quantity_credit=qty,
                )
            )
    total = round(total, 2)
    income = []
    if total:
        income.append(
            {
                "organization": doc.organization,
                "department": doc.department,
                "business_line": doc.business_line,
                "income_expense_item": doc.income_expense_item,
                "expense": total,
                "direction": "expense",
            }
        )
    return {
        STOCK: stock,
        IN_WAREHOUSES: in_warehouses,
        REGISTER: lots,
        INCOME_EXPENSE: income,
        MANAGEMENT_ENTRY: management,
    }


def has_followups(doc_name, lines=None):
    """Whether a return, write-off or monthly write-off of the cost has touched a lot of the document."""
    lots = frappe.get_all(
        REGISTER, filters={"registrar_type": ISSUE, "registrar": doc_name}, pluck="issue_line", ignore_permissions=True
    )
    lots = list(set(lots) | set(lines or []))
    if not lots:
        return False
    return bool(
        frappe.db.count(REGISTER, {"issue_line": ["in", lots], "registrar": ["!=", doc_name]})
        or frappe.db.count(REGISTER, {"issue_line": ["in", lots], "registrar_type": ["!=", ISSUE]})
    )


def check_can_cancel(doc):
    """Cancelling is not allowed once a lot is returned, written off or written off by the month."""
    if has_followups(doc.name, [lot_name(doc, row) for row in issue_lines(doc)]):
        frappe.throw(
            _("Документ не можна скасувати: за ним вже є повернення, списання або списання вартості за місяць"),
            frappe.ValidationError,
        )


def recalculate_issue(doc_name):
    """After the cost correction of the month closing (К1): the sums of the issue follow the stock movements.

    Returns True when recalculated, False when a return or write-off exists (the closing warns with `changed_cost_warning`).
    """
    from frappe.beeone.registers import posting
    from frappe.beeone.registers.record_set import RecordSet, register_write

    doc = frappe.get_doc(ISSUE, doc_name)
    if has_followups(doc.name, [lot_name(doc, row) for row in issue_lines(doc)]):
        return False
    costs = {}
    for line in frappe.get_all(
        STOCK,
        filters={"registrar_type": ISSUE, "registrar": doc.name},
        fields=["line_no", "amount"],
        ignore_permissions=True,
    ):
        costs[line.line_no] = costs.get(line.line_no, 0.0) - flt(line.amount)
    costs = {idx: round(value, 2) for idx, value in costs.items()}
    if all(flt(row.cost, 2) == costs.get(row.idx, 0.0) for row in issue_lines(doc)):
        return True
    apply_costs(doc, costs)
    moment = posting.document_moment(doc)
    rows = issue_movements(doc)
    with register_write():
        for name in (REGISTER, INCOME_EXPENSE, MANAGEMENT_ENTRY):
            RecordSet(name, ISSUE, doc.name, moment).replace(rows[name])
    return True


def changed_cost_warning(doc_name):
    """The warning of the closing for an issue whose cost changed but cannot be recalculated."""
    return _("Собівартість спецодягу в передачі {0} змінилася, а за нею вже є повернення або списання").format(doc_name)
