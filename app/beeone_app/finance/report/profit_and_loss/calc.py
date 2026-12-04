"""Profit And Loss, source «Доходи і витрати» (FIN-361): register totals by business line, item and result group."""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.finance.enums import result_group_of
from beeone_app.finance.report.profit_and_loss.closed_months import IS_CLOSING_ALLOCATION, fetch_closing_allocations

AMOUNT_PRECISION = 2


def _month_sql() -> str:
    """The first day of the month of `ie.posting_date` as text 'YYYY-MM-01' on both databases."""
    if frappe.db.db_type == "postgres":
        return "to_char(ie.posting_date, 'YYYY-MM-01')"
    return "date_format(ie.posting_date, '%%Y-%%m-01')"


def fetch_register_totals(filters):
    """Σ income / expense of the Income Expense register per (business line, item) for the period and filters."""
    from beeone_app.finance.report.profit_and_loss.profit_and_loss import expand_item_group

    conditions = ["ie.posting_date between %(period_from)s and %(period_to)s", f"not {IS_CLOSING_ALLOCATION}"]
    values = {"period_from": filters.get("period_from"), "period_to": filters.get("period_to")}
    for field in ("organization", "business_line", "department"):
        if filters.get(field):
            conditions.append(f"ie.{field} = %({field})s")
            values[field] = filters.get(field)
    if filters.get("income_expense_item"):
        items = expand_item_group(filters.income_expense_item)
        if not items:
            return []
        conditions.append("ie.income_expense_item in %(items)s")
        values["items"] = tuple(items)

    return frappe.db.sql(
        f"""
        select ie.business_line, bl.title as business_line_title,
            ie.department, bu.title as department_title,
            ie.income_expense_item as item, item.title as item_title, item.code as item_code,
            item.item_kind, item.expense_class, item.predefined_id,
            sum(ie.income) as income, sum(ie.expense) as expense
        from `tabIncome Expense` ie
        join `tabIncome Expense Item` item on item.name = ie.income_expense_item
        left join `tabBusiness Line` bl on bl.name = ie.business_line
        left join `tabBusiness Unit` bu on bu.name = ie.department
        where {" and ".join(conditions)}
        group by ie.business_line, bl.title, ie.department, bu.title,
            ie.income_expense_item, item.title, item.code,
            item.item_kind, item.expense_class, item.predefined_id
        order by bl.title, item.code
        """,
        values,
        as_dict=True,
    )


def classify(record):
    """Result group, signed result (+income / −expense) and amount shown for a register total.

    Expenses are shown positive; with allocate_indirect = 0 an indirect expense stays a direct one (FIN-010).
    """
    group = result_group_of(record.item_kind, record.expense_class, record.predefined_id)
    if record.item_kind == "income":
        amount = flt(record.income, AMOUNT_PRECISION)
        sign = 1
    else:
        amount = flt(record.expense, AMOUNT_PRECISION)
        sign = -1
    return group, sign, amount


def allocate_indirect_enabled(filters):
    """The parameter «Розподіляти непрямі витрати»: on by default."""
    value = filters.get("allocate_indirect")
    return value is None or str(value) not in ("0", "", "False", "false")


def fetch_month_totals(filters):
    """Register totals per (organization, month, business line, item) over the whole organization for the period.

    The bases of the distribution do not depend on the item / line / department filters of the report.
    """
    conditions = ["ie.posting_date between %(period_from)s and %(period_to)s", f"not {IS_CLOSING_ALLOCATION}"]
    values = {"period_from": filters.get("period_from"), "period_to": filters.get("period_to")}
    if filters.get("organization"):
        conditions.append("ie.organization = %(organization)s")
        values["organization"] = filters.get("organization")
    return frappe.db.sql(
        f"""
        select ie.organization, {_month_sql()} as month,
            ie.business_line, bl.title as business_line_title, bl.is_overhead,
            ie.income_expense_item as item, item.title as item_title,
            item.item_kind, item.expense_class, item.predefined_id, item.distribution_method,
            sum(ie.income) as income, sum(ie.expense) as expense
        from `tabIncome Expense` ie
        join `tabIncome Expense Item` item on item.name = ie.income_expense_item
        join `tabBusiness Line` bl on bl.name = ie.business_line
        where {" and ".join(conditions)}
        group by ie.organization, {_month_sql()}, ie.business_line, bl.title,
            bl.is_overhead, ie.income_expense_item, item.title, item.item_kind, item.expense_class,
            item.predefined_id, item.distribution_method
        """,
        values,
        as_dict=True,
    )


def estimated_allocations(filters):
    """Allocations of indirect expenses for every organization and month of the period without a closing."""
    from frappe.utils import getdate

    from beeone_app.finance.report.profit_and_loss.allocation_estimate import estimate

    by_month = {}
    for record in fetch_month_totals(filters):
        by_month.setdefault((record.organization, str(record.month)), []).append(record)

    titles = {r.item: r.item_title for records in by_month.values() for r in records}
    line_titles = {r.business_line: r.business_line_title for records in by_month.values() for r in records}
    allocations = []
    for (organization, month), records in sorted(by_month.items()):
        if not _is_open_month(organization, getdate(month)):
            continue
        allocations += estimate(records, month)
    return allocations, titles, line_titles


def _is_open_month(organization, month):
    from beeone_app.finance.report.profit_and_loss.closed_months import is_closed

    return not is_closed(organization, month)


def apply_allocations(lines, filters):
    """Moves the estimated indirect expenses from the overhead line to the recipients (group «Розподілені непрямі витрати»)."""
    if filters.get("department"):
        return lines  # the register has no department in the bases: the estimate is only for the whole organization
    from beeone_app.finance.report.profit_and_loss.profit_and_loss import expand_item_group

    allocations, titles, line_titles = estimated_allocations(filters)
    items = set(expand_item_group(filters.income_expense_item)) if filters.get("income_expense_item") else None

    for allocation in allocations:
        if items is not None and allocation["item"] not in items:
            continue
        source, target = allocation["source_line"], allocation["business_line"]
        if not filters.get("business_line") or filters.business_line == source:
            _add_amount(lines, source, "direct_expense", allocation["item"], -allocation["amount"], titles, line_titles)
        if not filters.get("business_line") or filters.business_line == target:
            _add_amount(lines, target, "allocated_expense", allocation["item"], allocation["amount"], titles, line_titles)

    for name in list(lines):
        lines[name]["items"] = [i for i in lines[name]["items"] if i["amount"]]
        if not lines[name]["items"]:
            del lines[name]
    return dict(sorted(lines.items(), key=lambda pair: pair[1]["title"]))


def _add_amount(lines, business_line, group, item, amount, titles, line_titles):
    line = lines.setdefault(business_line, {"title": line_titles.get(business_line) or business_line, "items": []})
    for entry in line["items"]:
        if entry["group"] == group and entry["item"] == item:
            entry["amount"] = flt(entry["amount"] + amount, AMOUNT_PRECISION)
            return
    line["items"].append(
        {"group": group, "sign": -1, "amount": flt(amount, AMOUNT_PRECISION), "item": item, "item_title": titles.get(item)}
    )


def add_closing_allocations(lines, filters):
    """Closed months: the distribution of the closing (register records of the step) instead of the estimate.

    Accruals on the recipient lines are «Розподілені непрямі витрати»; the reversal on the overhead line
    reduces the amount of its item. Zero items are dropped.
    """
    for row in fetch_closing_allocations(filters):
        group = "direct_expense" if row.is_overhead else "allocated_expense"
        titles = {row.item: row.item_title}
        _add_amount(lines, row.business_line, group, row.item, flt(row.expense, AMOUNT_PRECISION), titles,
                    {row.business_line: row.business_line_title})
    for name in list(lines):
        lines[name]["items"] = [i for i in lines[name]["items"] if i["amount"]]
        if not lines[name]["items"]:
            del lines[name]
    return dict(sorted(lines.items(), key=lambda pair: pair[1]["title"]))


def _merge_items(items):
    merged = {}
    for i in items:
        key = (i["group"], i["item"])
        if key in merged:
            merged[key]["amount"] = flt(merged[key]["amount"] + i["amount"], AMOUNT_PRECISION)
        else:
            merged[key] = dict(i)
    return list(merged.values())


def calculate(filters):
    """{outer_key: {"title", "items": [{group, sign, amount, item, item_title}]}} ordered by title."""
    if filters.get("source") == "Фінансовий результат":
        from beeone_app.finance.report.profit_and_loss.fin_result_source import calculate as calculate_fin_result

        return calculate_fin_result(filters)

    from beeone_app.finance.report.profit_and_loss.variants import NO_DEPARTMENT, resolve_outer_group, validate_filters

    validate_filters(filters)
    outer = resolve_outer_group(filters)
    records = fetch_register_totals(filters)

    if outer == "department":
        lines = {}
        for record in records:
            group, sign, amount = classify(record)
            dept_key = record.department or ""
            dept_title = record.department_title or record.department or _(NO_DEPARTMENT)
            line = lines.setdefault(
                dept_key, {"title": dept_title, "department": record.department, "items": []}
            )
            line["items"].append(
                {"group": group, "sign": sign, "amount": amount, "item": record.item, "item_title": record.item_title}
            )
        for line in lines.values():
            line["items"] = _merge_items(line["items"])
        return dict(sorted(lines.items(), key=lambda pair: (pair[0] == "" or pair[0] is None, pair[1]["title"])))

    if outer is None:
        items = []
        for record in records:
            group, sign, amount = classify(record)
            items.append(
                {"group": group, "sign": sign, "amount": amount, "item": record.item, "item_title": record.item_title}
            )
        return {None: {"title": None, "items": _merge_items(items)}}

    lines = {}
    for record in records:
        group, sign, amount = classify(record)
        line = lines.setdefault(
            record.business_line, {"title": record.business_line_title or record.business_line, "items": []}
        )
        line["items"].append(
            {"group": group, "sign": sign, "amount": amount, "item": record.item, "item_title": record.item_title}
        )
    for line in lines.values():
        line["items"] = _merge_items(line["items"])
    if allocate_indirect_enabled(filters):
        lines = add_closing_allocations(lines, filters)
        lines = apply_allocations(lines, filters)
    return dict(sorted(lines.items(), key=lambda pair: pair[1]["title"]))


def period_parts(filters):
    """[(key, label, period_from, period_to)] for the periodicity; the edge periods are cut to the range (FIN-365)."""
    from frappe.utils import add_months, get_first_day, get_last_day, getdate

    from beeone_app.finance.report.profit_and_loss.profit_and_loss import month_label

    if (filters.get("variant") or "") == "Динаміка за місяцями":
        periodicity = "month"
    else:
        periodicity = filters.get("periodicity") or "month"
    if periodicity == "none" or not (filters.get("period_from") and filters.get("period_to")):
        return []
    start, end = getdate(filters.period_from), getdate(filters.period_to)
    step = {"month": 1, "quarter": 3, "year": 12}[periodicity]
    cursor = get_first_day(start)
    if periodicity == "quarter":
        cursor = cursor.replace(month=3 * ((cursor.month - 1) // 3) + 1)
    elif periodicity == "year":
        cursor = cursor.replace(month=1)

    parts = []
    while cursor <= end:
        last = get_last_day(add_months(cursor, step - 1))
        if periodicity == "month":
            key, label = cursor.strftime("%Y-%m"), month_label(cursor)
        elif periodicity == "quarter":
            quarter = (cursor.month - 1) // 3 + 1
            key, label = f"{cursor.year}-Q{quarter}", f"{quarter} кв. {cursor.year}"
        else:
            key, label = str(cursor.year), str(cursor.year)
        parts.append((key, label, str(max(cursor, start)), str(min(last, end))))
        cursor = add_months(cursor, step)
    return parts


def calculate_periods(filters):
    """{period key: lines} for every period of the periodicity plus «total» over the whole range."""
    result = {"total": calculate(filters)}
    for key, _label, period_from, period_to in period_parts(filters):
        result[key] = calculate(frappe._dict(filters, period_from=period_from, period_to=period_to))
    return result


def compare_sources(filters=None):
    """Compare net financial result between «Доходи і витрати» and «Фінансовий результат» (FIN-364)."""
    from beeone_app.finance.report.profit_and_loss.fin_result_source import compare_sources as compare

    return compare(filters)



ESTIMATED_ALLOCATION = "Розподіл непрямих витрат (оцінка)"


def fetch_registrar_totals(filters, with_closing):
    """Σ income / expense of the register per (business line, department, item, document, date) for the period and
    the filters; `with_closing` keeps the records of the closing allocation (flag `is_closing`)."""
    from beeone_app.finance.report.profit_and_loss.profit_and_loss import expand_item_group

    conditions = ["ie.posting_date between %(period_from)s and %(period_to)s"]
    if not with_closing:
        conditions.append(f"not {IS_CLOSING_ALLOCATION}")
    values = {"period_from": filters.get("period_from"), "period_to": filters.get("period_to")}
    for field in ("organization", "business_line", "department"):
        if filters.get(field):
            conditions.append(f"ie.{field} = %({field})s")
            values[field] = filters.get(field)
    if filters.get("income_expense_item"):
        items = expand_item_group(filters.income_expense_item)
        if not items:
            return []
        conditions.append("ie.income_expense_item in %(items)s")
        values["items"] = tuple(items)
    return frappe.db.sql(
        f"""
        select ie.business_line, ie.department, ie.income_expense_item as item, item.item_kind, item.expense_class,
            item.predefined_id, bl.is_overhead, case when {IS_CLOSING_ALLOCATION} then 1 else 0 end as is_closing,
            ie.registrar_type, ie.registrar, ie.posting_date, min(ie.posting_time) as posting_time,
            sum(ie.income) as income, sum(ie.expense) as expense
        from `tabIncome Expense` ie
        join `tabIncome Expense Item` item on item.name = ie.income_expense_item
        left join `tabBusiness Line` bl on bl.name = ie.business_line
        where {" and ".join(conditions)}
        group by ie.business_line, ie.department, ie.income_expense_item, item.item_kind, item.expense_class,
            item.predefined_id, bl.is_overhead, case when {IS_CLOSING_ALLOCATION} then 1 else 0 end,
            ie.registrar_type, ie.registrar, ie.posting_date
        """,
        values,
        as_dict=True,
    )


def add_registrars(data, filters):
    """«Документ-реєстратор» (administration/report/registrar_level): under every item row its documents in their order,
    with the amount of the period and of every period column (turnovers, no balances). The estimated allocation of the
    indirect expenses of an open month has no document: it is the row «Розподіл непрямих витрат (оцінка)». A row of a
    document opens it (`bo_document`)."""
    from frappe.utils import getdate

    from beeone_app.administration.report import registrar_level
    from beeone_app.finance.report.profit_and_loss.variants import resolve_outer_group

    outer = resolve_outer_group(filters)
    allocations = outer == "business_line" and allocate_indirect_enabled(filters)
    parts = [(key, getdate(start), getdate(end)) for key, _label, start, end in period_parts(filters)]
    movements = []
    for record in fetch_registrar_totals(filters, allocations):
        if record.is_closing:
            group, amount = ("direct_expense" if record.is_overhead else "allocated_expense"), record.expense
        else:
            group, _sign, amount = classify(record)
        if not flt(amount, AMOUNT_PRECISION):
            continue
        day = getdate(record.posting_date)
        movements.append(frappe._dict(
            group=group, item=record.item, business_line=record.business_line, department=record.department,
            key=f"{record.registrar_type}{registrar_level.SEP}{record.registrar}", amount=flt(amount),
            period=next((k for k, start, end in parts if start <= day <= end), None),
            moment=registrar_level.moment([{"_reg_date": str(day), "_reg_time": record.posting_time}]),
        ))
    titles = registrar_level.titles({m.key for m in movements})
    period_fields = [f"period_{k}" for k, _s, _e in parts]

    out, block = [], None  # block: (dimension, value) of the line the rows are under; None for «Усього» / no lines
    for row in data:
        out.append(row)
        if row.get("is_line_row"):
            block = next(((d, row.get(d)) for d in ("department", "business_line") if d in row and outer == d), None)
            continue
        if row.get("is_total") or row.get("is_group_row") or not row.get("income_expense_item"):
            continue
        documents = {}
        for m in movements:
            if m.group != row.get("result_group") or m.item != row["income_expense_item"]:
                continue
            if block and (m.get(block[0]) or None) != (block[1] or None):
                continue
            doc = documents.setdefault(m.key, {"moment": m.moment, "amount": 0.0, **dict.fromkeys(period_fields, 0.0)})
            doc["moment"] = min(doc["moment"], m.moment)
            doc["amount"] += m.amount
            if m.period:
                doc[f"period_{m.period}"] += m.amount
        common = {k: row[k] for k in ("business_line", "department", "result_group", "income_expense_item") if k in row}
        rest = {f: flt(row.get(f)) for f in ("amount", *period_fields)}
        for key, doc in sorted(documents.items(), key=lambda pair: pair[1]["moment"]):
            amounts = {f: flt(doc[f], AMOUNT_PRECISION) for f in ("amount", *period_fields)}
            for f in rest:
                rest[f] -= amounts[f]
            out.append({
                **common, "row_label": titles.get(key, key), "indent": (row.get("indent") or 0) + 1, **amounts,
                "total": amounts["amount"], registrar_level.KEY: key, "bo_document": registrar_level.document(key, titles.get(key)),
            })
        if abs(rest["amount"]) >= 0.005:
            amounts = {f: flt(v, AMOUNT_PRECISION) for f, v in rest.items()}
            out.append({**common, "row_label": _(ESTIMATED_ALLOCATION), "indent": (row.get("indent") or 0) + 1,
                        **amounts, "total": amounts["amount"], registrar_level.KEY: ""})
    return out
