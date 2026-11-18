"""Income Expense Cash Report, variant «За статтями» (FIN-321): type → item rows, period columns, result.

Reads the register `Income Expense Cash Basis`: «Доходи» = Σ income, «Витрати» = Σ expense, «Результат» = income − expense.
Amounts are written by the register without VAT, in the accounting currency; storno entries are negative and reduce the sum.
"""

import frappe
from frappe import _
from frappe.utils import add_months, flt, get_first_day, getdate

AMOUNT_PRECISION = 2
TOTAL = "total"

MONTHS_UK = [
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
]


def period_key(day, periodicity):
    """Key of the period of `day`; `none` has the only column «Всього»."""
    if periodicity == "month":
        return f"{day.year}-{day.month:02d}"
    if periodicity == "quarter":
        return f"{day.year}-Q{(day.month - 1) // 3 + 1}"
    if periodicity == "year":
        return str(day.year)
    return TOTAL


def period_columns(filters):
    """[(key, label)] of the period columns between period_from and period_to (edge periods are partial)."""
    periodicity = filters.get("periodicity") or "month"
    if periodicity == "none":
        return []
    start, end = getdate(filters.period_from), getdate(filters.period_to)
    step = {"month": 1, "quarter": 3, "year": 12}[periodicity]
    cursor = get_first_day(start)
    if periodicity == "quarter":
        cursor = cursor.replace(month=3 * ((cursor.month - 1) // 3) + 1)
    elif periodicity == "year":
        cursor = cursor.replace(month=1)
    several_years = start.year != end.year
    columns = []
    while cursor <= end:
        if periodicity == "month":
            label = MONTHS_UK[cursor.month - 1] + (f" {cursor.year}" if several_years else "")
        elif periodicity == "quarter":
            label = f"{(cursor.month - 1) // 3 + 1} кв. {cursor.year}"
        else:
            label = str(cursor.year)
        columns.append((period_key(cursor, periodicity), label))
        cursor = add_months(cursor, step)
    return columns


def get_report_columns(filters):
    """Row label, one column per period, «Всього»."""
    columns = [{"fieldname": "row_label", "label": _("Item"), "fieldtype": "Data", "width": 280}]
    for key, label in period_columns(filters):
        columns.append(
            {"fieldname": f"period_{key}", "label": label, "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 130}
        )
    columns.append(
        {"fieldname": TOTAL, "label": _("Total"), "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140}
    )
    return columns


def _document_counterparty(doctype, name):
    if not (doctype and name and frappe.db.exists("DocType", doctype)):
        return None
    if not frappe.get_meta(doctype).has_field("counterparty"):
        return None
    return frappe.db.get_value(doctype, name, "counterparty")


def record_counterparty(record, cache):
    """Counterparty of a register record: of the payment document, else of the settlement document."""
    for doctype, name in (
        (record.payment_document_type, record.payment_document),
        (record.settlement_document_type, record.settlement_document),
    ):
        key = (doctype, name)
        if key not in cache:
            cache[key] = _document_counterparty(doctype, name)
        if cache[key]:
            return cache[key]
    return None


def fetch_records(filters):
    """Register records (date, item, income, expense) of the period and the filters."""
    organizations = filters.get("organizations")
    if organizations is not None and not organizations:
        return []
    conditions = ["posting_date between %(period_from)s and %(period_to)s"]
    values = {"period_from": filters.period_from, "period_to": filters.period_to}
    if organizations is not None:
        conditions.append("organization in %(organizations)s")
        values["organizations"] = tuple(organizations)
    for field in ("business_line", "payment_document_type", "payment_document"):
        if filters.get(field):
            conditions.append(f"{field} = %({field})s")
            values[field] = filters.get(field)
    if filters.get("income_expense_item"):
        items = filters.get("income_expense_items")
        if items is None:
            from hivefirm.finance.report.income_expense_cash_report.income_expense_cash_report import expand_item_group

            items = expand_item_group(filters.income_expense_item)
        if not items:
            return []
        conditions.append("income_expense_item in %(items)s")
        values["items"] = tuple(items)

    records = frappe.db.sql(
        f"""
        select posting_date, income_expense_item, income, expense,
            payment_document_type, payment_document, settlement_document_type, settlement_document
        from `tabIncome Expense Cash Basis`
        where {" and ".join(conditions)}
        """,
        values,
        as_dict=True,
    )
    if filters.get("counterparty"):
        cache = {}
        records = [r for r in records if record_counterparty(r, cache) == filters.counterparty]
    return records


def _item_tree():
    """{item: {title, code, parent}} of all items."""
    items = frappe.get_all("Income Expense Item", fields=["name", "title", "code", "parent_item"])
    return {i.name: {"title": i.title, "code": i.code or "", "parent": i.parent_item} for i in items}


def aggregate(records, periodicity):
    """{"income"|"expense": {item: {period_key: amount}}}; storno (negative) reduces the amount."""
    result = {"income": {}, "expense": {}}
    for record in records:
        key = period_key(getdate(record.posting_date), periodicity)
        for kind in ("income", "expense"):
            amount = flt(record.get(kind))
            if amount:
                by_period = result[kind].setdefault(record.income_expense_item, {})
                by_period[key] = by_period.get(key, 0.0) + amount
    return result


def _add(target, source):
    for key, amount in source.items():
        target[key] = target.get(key, 0.0) + amount


def _section_rows(items, tree, keys, indent):
    """Rows of one type: items under their groups, groups carry the sum of their members."""
    totals = {}  # node → {period: amount} including descendants
    children = {}  # parent → set of nodes
    for item, by_period in items.items():
        node = item
        while node:
            _add(totals.setdefault(node, {}), by_period)
            parent = (tree.get(node) or {}).get("parent")
            children.setdefault(parent, set()).add(node)
            node = parent

    def order(node):
        info = tree.get(node) or {}
        return (info.get("code", ""), node)

    rows = []

    def emit(node, level):
        info = tree.get(node) or {"title": node}
        is_group = bool(children.get(node))
        rows.append(_row(info["title"], totals[node], keys, level, item=node, is_group_row=1 if is_group else 0))
        for child in sorted(children.get(node, ()), key=order):
            emit(child, level + 1)

    for root in sorted(children.get(None, ()), key=order):
        emit(root, indent)
    return rows


def _row(label, by_period, keys, indent, **extra):
    row = {"row_label": label, "indent": indent}
    for key in keys:
        row[f"period_{key}"] = flt(by_period.get(key, 0.0), AMOUNT_PRECISION)
    total = flt(sum(by_period.values()), AMOUNT_PRECISION)
    row[TOTAL] = total
    row.update(extra)
    return row


def _sum_periods(items):
    result = {}
    for by_period in items.values():
        _add(result, by_period)
    return result


def build_rows(aggregated, tree, keys):
    """«Доходи» with its items, «Витрати» with its items, «Результат» = income − expense (loss is `negative`)."""
    rows = []
    sums = {}
    for kind, title in (("income", _("Доходи")), ("expense", _("Витрати"))):
        items = {i: p for i, p in aggregated[kind].items() if any(flt(a, AMOUNT_PRECISION) for a in p.values())}
        sums[kind] = _sum_periods(items)
        rows.append(_row(title, sums[kind], keys, 0, is_total=1, bold=1, type=kind))
        rows += _section_rows(items, tree, keys, 1)
    result = {k: sums["income"].get(k, 0.0) - sums["expense"].get(k, 0.0) for k in set(sums["income"]) | set(sums["expense"])}
    row = _row(_("Результат"), result, keys, 0, is_total=1, bold=1, type="result")
    row["negative_columns"] = [c for c in [TOTAL] + [f"period_{k}" for k in keys] if row.get(c, 0) < 0]
    row["negative"] = 1 if row[TOTAL] < 0 else 0
    rows.append(row)
    return rows


def calculate(filters):
    """Rows of the variant «За статтями» for the filters validated by `validate_filters`."""
    periodicity = filters.get("periodicity") or "month"
    keys = [key for key, _label in period_columns(filters)]
    aggregated = aggregate(fetch_records(filters), periodicity)
    return build_rows(aggregated, _item_tree(), keys)
