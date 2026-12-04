"""Income Expense Cash Report: variants «За статтями» (FIN-321), «За напрямами», «За кварталами» (FIN-322), extra groupings.

Reads the register `Income Expense Cash Basis`: «Доходи» = Σ income, «Витрати» = Σ expense, «Результат» = income − expense.
Amounts are written by the register without VAT, in the accounting currency; storno entries are negative and reduce the sum.
"""

import frappe
from frappe import _
from frappe.utils import add_months, flt, get_first_day, get_last_day, getdate

AMOUNT_PRECISION = 2
TOTAL = "total"
VARIANT_ITEMS = "За статтями"
VARIANT_QUARTERS = "За кварталами"
VARIANT_LINES = "За напрямами"
EXTRA_GROUPINGS = ("counterparty", "payment_document", "registrar")
NO_LINE = "Без напряму"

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


def ytd_enabled(filters):
    return str(filters.get("cumulative_ytd") or 0) not in ("0", "", "False", "false")


def get_report_columns(filters):
    """Row label, one column per period, «Всього»; with `cumulative_ytd` also «З початку року» and «Частка ліміту»."""
    columns = [{"fieldname": "row_label", "label": _("Item"), "fieldtype": "Data", "width": 280}]
    for key, label in period_columns(filters):
        columns.append(
            {"fieldname": f"period_{key}", "label": label, "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 130}
        )
    columns.append(
        {"fieldname": TOTAL, "label": _("Total"), "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140}
    )
    if ytd_enabled(filters):
        for key, label in period_columns(filters):
            columns.append(
                {"fieldname": f"ytd_{key}", "label": f"{_('Year To Date')} {label}", "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 130}
            )
        columns.append(
            {"fieldname": "ytd", "label": _("Year To Date"), "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140}
        )
        columns.append({"fieldname": "limit_share", "label": _("Limit Share"), "fieldtype": "Percent", "precision": 1, "width": 120})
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


def fetch_records(filters, date_from=None):
    """Register records (date, item, income, expense) of the period (from `date_from` if given) and the filters."""
    organizations = filters.get("organizations")
    if organizations is not None and not organizations:
        return []
    conditions = ["posting_date between %(period_from)s and %(period_to)s"]
    values = {"period_from": date_from or filters.period_from, "period_to": filters.period_to}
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
            from beeone_app.finance.report.income_expense_cash_report.income_expense_cash_report import expand_item_group

            items = expand_item_group(filters.income_expense_item)
        if not items:
            return []
        conditions.append("income_expense_item in %(items)s")
        values["items"] = tuple(items)

    records = frappe.db.sql(
        f"""
        select posting_date, posting_time, business_line, income_expense_item, income, expense,
            payment_document_type, payment_document, settlement_document_type, settlement_document,
            registrar_type, registrar
        from `tabIncome Expense Cash Basis`
        where {" and ".join(conditions)}
        """,
        values,
        as_dict=True,
    )
    if filters.get("counterparty") or "counterparty" in extra_groupings(filters):
        cache = {}
        for record in records:
            record["counterparty"] = record_counterparty(record, cache)
        if filters.get("counterparty"):
            records = [r for r in records if r["counterparty"] == filters.counterparty]
    return records


def extra_groupings(filters):
    """Additional groupings chosen by the user (`extra_grouping`: list or comma-separated), in the fixed order."""
    if filters.get("_extra_levels") is not None:
        return list(filters._extra_levels)  # the levels of the tab «Структура», in the user's order
    chosen = filters.get("extra_grouping") or []
    if isinstance(chosen, str):
        chosen = [c.strip() for c in chosen.split(",")]
    return [g for g in EXTRA_GROUPINGS if g in chosen]


def variant_of(filters):
    return filters.get("variant") or VARIANT_ITEMS


def apply_variant(filters):
    """«За кварталами» is always by quarter, whatever `periodicity` says."""
    if variant_of(filters) == VARIANT_QUARTERS:
        filters.periodicity = "quarter"
    return filters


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


def _section_rows(items, tree, keys, indent, details=None):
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
        for key, by_period in sorted((details or {}).get(node, {}).items()):
            label, extra = _detail_row(key)
            rows.append(_row(label, by_period, keys, level + 1, item=node, **extra))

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


def _detail_label(field, value):
    if not value:
        return _("Без контрагента") if field == "counterparty" else _("Без документа")
    return value


def _registrar_key(record):
    from beeone_app.administration.report import registrar_level

    return f"{record.registrar_type}{registrar_level.SEP}{record.registrar}" if record.get("registrar") else ""


def _detail_key(record, groupings, titles=None):
    from beeone_app.administration.report import registrar_level

    """The key of a detail row: the label; with «Документ-реєстратор» (registrar_level) a tuple (order, label,
    registrar key) so the documents go in their order and the row opens its document."""
    parts, order = [], []
    for field in groupings:
        if field == "counterparty":
            parts.append(_detail_label(field, record.get("counterparty")))
            order.append(parts[-1].casefold())
        elif field == "registrar":
            key = _registrar_key(record)
            parts.append((titles or {}).get(key) or _detail_label(field, None))
            order.append(registrar_level.moment([{"_reg_date": str(record.posting_date), "_reg_time": record.get("posting_time")}])
                         if key else (0, "", ""))
        else:
            doc = record.get("payment_document")
            parts.append(_detail_label(field, f"{record.payment_document_type} {doc}" if doc else None))
            order.append(parts[-1].casefold())
    label = " / ".join(parts)
    if "registrar" not in groupings:
        return label
    return (tuple(order), label, _registrar_key(record))


def _detail_row(key):
    """(label, extra fields) of a detail row by its key (see `_detail_key`)."""
    if not isinstance(key, tuple):
        return key, {}
    from beeone_app.administration.report import registrar_level

    _order, label, registrar = key
    extra = {registrar_level.KEY: registrar}
    if registrar:
        extra["bo_document"] = registrar_level.document(registrar, label)
    return label, extra


def aggregate_details(records, periodicity, groupings, signed=False):
    """{kind or None: {item: {label: {period: amount}}}} of the extra groupings under the item rows."""
    result = {}
    titles, first = None, {}
    if "registrar" in groupings:
        from beeone_app.administration.report import registrar_level

        titles = registrar_level.titles({_registrar_key(r) for r in records})
        # the moment of a document is its first record: one key per document
        for record in sorted(records, key=lambda r: registrar_level.moment(
                [{"_reg_date": str(r.posting_date), "_reg_time": r.get("posting_time")}])):
            first.setdefault(_registrar_key(record), record)
    for record in records:
        key = period_key(getdate(record.posting_date), periodicity)
        if titles is not None:
            record = frappe._dict(record, posting_date=first[_registrar_key(record)].posting_date,
                                  posting_time=first[_registrar_key(record)].get("posting_time"))
        label = _detail_key(record, groupings, titles)
        for kind in ("income", "expense"):
            amount = flt(record.get(kind))
            if amount:
                target = None if signed else kind
                if signed and kind == "expense":
                    amount = -amount
                by_period = result.setdefault(target, {}).setdefault(record.income_expense_item, {}).setdefault(label, {})
                by_period[key] = by_period.get(key, 0.0) + amount
    return result


def build_rows(aggregated, tree, keys, details=None):
    """«Доходи» with its items, «Витрати» with its items, «Результат» = income − expense (loss is `negative`)."""
    rows = []
    sums = {}
    for kind, title in (("income", _("Доходи")), ("expense", _("Витрати"))):
        items = {i: p for i, p in aggregated[kind].items() if any(flt(a, AMOUNT_PRECISION) for a in p.values())}
        sums[kind] = _sum_periods(items)
        rows.append(_row(title, sums[kind], keys, 0, is_total=1, bold=1, type=kind))
        rows += _section_rows(items, tree, keys, 1, (details or {}).get(kind))
    result = {k: sums["income"].get(k, 0.0) - sums["expense"].get(k, 0.0) for k in set(sums["income"]) | set(sums["expense"])}
    row = _row(_("Результат"), result, keys, 0, is_total=1, bold=1, type="result")
    row["negative_columns"] = [c for c in [TOTAL] + [f"period_{k}" for k in keys] if row.get(c, 0) < 0]
    row["negative"] = 1 if row[TOTAL] < 0 else 0
    rows.append(row)
    return rows


def aggregate_signed(records, periodicity, line_of=None):
    """{group: {item: {period: income − expense}}}; `group` is the business line when `line_of` is given, else None."""
    result = {}
    for record in records:
        key = period_key(getdate(record.posting_date), periodicity)
        amount = flt(record.income) - flt(record.expense)
        if not amount:
            continue
        group = (record.business_line or "") if line_of else None
        by_period = result.setdefault(group, {}).setdefault(record.income_expense_item, {})
        by_period[key] = by_period.get(key, 0.0) + amount
    return result


def _result_row(label, by_period, keys, indent, **extra):
    row = _row(label, by_period, keys, indent, **extra)
    row["negative_columns"] = [c for c in [TOTAL] + [f"period_{k}" for k in keys] if row.get(c, 0) < 0]
    row["negative"] = 1 if row[TOTAL] < 0 else 0
    return row


def build_rows_by_lines(signed, tree, keys, details=None):
    """«За напрямами»: business line → items (result = income − expense), «Результат» at the end."""
    titles = dict(frappe.get_all("Business Line", fields=["name", "title"], as_list=True))
    rows, grand = [], {}
    for line in sorted(signed, key=lambda g: (g == "", titles.get(g) or g)):
        items = {i: p for i, p in signed[line].items() if any(flt(a, AMOUNT_PRECISION) for a in p.values())}
        if not items:
            continue
        sums = _sum_periods(items)
        _add(grand, sums)
        rows.append(_result_row(titles.get(line) or line or _(NO_LINE), sums, keys, 0, is_total=1, bold=1, business_line=line or None))
        rows += _result_rows(items, tree, keys, 1, (details or {}).get(None))
    rows.append(_result_row(_("Результат"), grand, keys, 0, is_total=1, bold=1, type="result"))
    return rows


def _result_rows(items, tree, keys, indent, details):
    rows = _section_rows(items, tree, keys, indent, details)
    for row in rows:
        row["negative_columns"] = [c for c in [TOTAL] + [f"period_{k}" for k in keys] if row.get(c, 0) < 0]
        row["negative"] = 1 if row[TOTAL] < 0 else 0
    return rows


def build_rows_by_quarters(signed, tree, keys, details=None):
    """«За кварталами»: items × quarter columns (result = income − expense), «Результат» at the end."""
    items = {i: p for i, p in signed.get(None, {}).items() if any(flt(a, AMOUNT_PRECISION) for a in p.values())}
    rows = _result_rows(items, tree, keys, 0, (details or {}).get(None))
    rows.append(_result_row(_("Результат"), _sum_periods(items), keys, 0, is_total=1, bold=1, type="result"))
    return rows


def _build(records, filters, keys):
    """Rows of the chosen variant from the records; `keys` are the period columns."""
    periodicity = filters.get("periodicity") or "month"
    groupings = extra_groupings(filters)
    variant = filters.get("_layout") or variant_of(filters)
    tree = _item_tree()
    if variant == VARIANT_LINES:
        details = aggregate_details(records, periodicity, groupings, signed=True) if groupings else None
        return build_rows_by_lines(aggregate_signed(records, periodicity, line_of=True), tree, keys, details)
    if variant == VARIANT_QUARTERS:
        details = aggregate_details(records, periodicity, groupings, signed=True) if groupings else None
        return build_rows_by_quarters(aggregate_signed(records, periodicity), tree, keys, details)
    details = aggregate_details(records, periodicity, groupings) if groupings else None
    return build_rows(aggregate(records, periodicity), tree, keys, details)


def _row_paths(rows):
    """[(path, row)]: the path is the chain of (label, item) from the top row down, so equal rows of different parents differ."""
    stack, result = [], []
    for row in rows:
        del stack[row["indent"]:]
        stack.append((row["row_label"], row.get("item"), row.get("type")))
        result.append((tuple(stack), row))
    return result


def period_end(key, periodicity, period_to):
    """Last day of the period `key`, not later than `period_to`."""
    year = int(key[:4])
    if periodicity == "month":
        end = get_last_day(getdate(f"{key}-01"))
    elif periodicity == "quarter":
        end = get_last_day(getdate(f"{year}-{int(key[-1]) * 3:02d}-01"))
    else:
        end = getdate(f"{year}-12-31")
    return min(end, getdate(period_to))


def _year_start(day):
    return getdate(day).replace(month=1, day=1)


def _add_ytd(rows, filters, keys, records, periodicity):
    """Fill `ytd_<period>` and `ytd` of the rows: accumulation from 1 January of the year of the period to its end."""
    period_to = getdate(filters.period_to)
    plain = frappe._dict(filters, periodicity="none")
    index = {path: row for path, row in _row_paths(rows)}

    def merge(target_key, subset):
        for path, ytd_row in _row_paths(_build(subset, plain, [])):
            row = index.get(path)
            if row is not None:
                row[target_key] = flt(ytd_row[TOTAL], AMOUNT_PRECISION)

    for row in rows:
        row["ytd"] = 0.0
        for key in keys:
            row[f"ytd_{key}"] = 0.0
    for key in keys:
        end = period_end(key, periodicity, period_to)
        start = _year_start(end)
        merge(f"ytd_{key}", [r for r in records if start <= getdate(r.posting_date) <= end])
    start = _year_start(period_to)
    merge("ytd", [r for r in records if start <= getdate(r.posting_date) <= period_to])
    return rows


def _add_limit_share(rows, filters):
    """«Частка ліміту» in the total row «Доходи»: only for one organization with a limited group."""
    from beeone_app.finance.report.income_expense_cash_report.limits import get_income_limit, limit_share

    organizations = filters.get("organizations") or []
    for row in rows:
        row["limit_share"] = None
    if len(organizations) != 1:
        return rows
    limit = get_income_limit(organizations[0], filters.period_to)
    for row in rows:
        if row.get("type") == "income" and row.get("is_total"):
            row["limit_share"] = limit_share(row.get("ytd"), limit)
    return rows


def calculate(filters):
    """Rows of the chosen variant for the filters validated by `validate_filters`."""
    apply_variant(filters)
    periodicity = filters.get("periodicity") or "month"
    keys = [key for key, _label in period_columns(filters)]
    records = fetch_records(filters)
    rows = _build(records, filters, keys)
    if ytd_enabled(filters):
        year_records = fetch_records(filters, date_from=_year_start(filters.period_from))
        _add_ytd(rows, filters, keys, year_records, periodicity)
        _add_limit_share(rows, filters)
    return rows
