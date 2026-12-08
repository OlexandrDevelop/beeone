# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Automatic discounts: one mechanism of applying them to a sales document (CIN-016).

Source of truth: docs/ціноутворення/автоматичні-знижки.md (sections «Алгоритм застосування знижок», «Права»).
The server runs it on every save of a sales document, with or without a client. The result depends only on the document
and the catalog, so a repeated call gives the same rows and the same `auto_discount_detail` (no discount is added twice).
Money is counted in Decimal.
"""

import importlib
from datetime import date as date_type
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import get_time, getdate

TABLE = "inventory"
# the services of a customer order are in their own table (T-2755); a detail row of a service has `service_row` = 1
SERVICES = "services"
DETAIL = "auto_discount_detail"
HUNDRED = Decimal(100)
CENT = Decimal("0.01")
PERCENT_PLACES = Decimal("0.000001")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_START = get_time("00:00:00")
DAY_END = get_time("23:59:59")
COMPARE = {
    "ge": lambda a, b: a >= b,
    "gt": lambda a, b: a > b,
    "eq": lambda a, b: a == b,
    "le": lambda a, b: a <= b,
    "lt": lambda a, b: a < b,
}


def _get(obj, field, default=None):
    value = obj.get(field) if hasattr(obj, "get") else getattr(obj, field, None)
    return default if value is None else value


def _set(obj, field, value):
    if hasattr(obj, "set") and callable(obj.set):
        obj.set(field, value)
    elif isinstance(obj, dict):
        obj[field] = value
    else:
        setattr(obj, field, value)


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _round2(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _enabled() -> bool:
    from beeone_app.company.settings import is_enabled

    return is_enabled("use_discounts") and is_enabled("use_automatic_discounts")


def _rate(doc) -> Decimal:
    """Accounting-currency units per one unit of the document currency, on the document date."""
    from beeone_app.company.settings import get_setting

    currency = _get(doc, "currency")
    if not currency or currency == get_setting("accounting_currency"):
        return Decimal(1)
    rate = _dec(_get(doc, "exchange_rate"))
    if rate > 0:
        return rate
    found = frappe.db.get_value(
        "Currency Rate",
        {"currency": currency, "rate_date": ["<=", _get(doc, "posting_date")]},
        ["rate", "multiplicity"],
        order_by="rate_date desc",
    )
    if found and _dec(found[0]) > 0:
        return _dec(found[0]) / (_dec(found[1]) or Decimal(1))
    return Decimal(1)


# ---------------------------------------------------------------- the rows of the document


class _Line:
    """A row of «Запаси» with what the engine needs: the amount before discounts and the quantity in base units."""

    def __init__(self, number, row, service=False):
        self.number = number
        self.row = row
        self.service = service
        self.key = (service, number)
        self.item = _get(row, "item")
        self.variant = _get(row, "item_variant")
        self.category = frappe.db.get_value("Item", self.item, "category") if self.item else None
        qty = _dec(_get(row, "qty"))
        self.base_qty = qty * (_dec(_get(row, "conversion_factor", 1)) or Decimal(1))
        self.amount = _round2(qty * _dec(_get(row, "price")))


def _lines(doc) -> list[_Line]:
    return [
        _Line(number, row, table == SERVICES)
        for table in (TABLE, SERVICES)
        for number, row in enumerate(_get(doc, table, []) or [], start=1)
    ]


# ---------------------------------------------------------------- step 1: validity and schedule


def _in_period(discount, day: date_type) -> bool:
    if discount.start_date and day < getdate(discount.start_date):
        return False
    return not (discount.end_date and day > getdate(discount.end_date))


def _in_schedule(discount, day: date_type, moment) -> bool:
    rows = list(discount.schedule or [])
    if not rows:
        return True
    weekday = WEEKDAYS[day.weekday()]
    for row in rows:
        if row.weekday != weekday:
            continue
        start = get_time(row.time_from) if row.time_from else DAY_START
        end = get_time(row.time_to) if row.time_to else DAY_END
        if start <= moment <= end:
            return True
    return False


def _document_moment(doc):
    value = _get(doc, "posting_time")
    if isinstance(value, timedelta):
        value = (datetime.min + value).time()
    return get_time(value) if value else DAY_START


# ---------------------------------------------------------------- step 3: the rows in scope


def _in_scope(discount, line: _Line) -> bool:
    if discount.scope_kind != "listed_items":
        return True
    for entry in discount.scope or []:
        target = entry.item_or_group
        if not target:
            continue
        if entry.item_type == "Item Category":
            if line.category != target:
                continue
        elif line.item != target:
            continue
        if entry.item_variant and entry.item_variant != line.variant:
            continue
        return True
    return False


# ---------------------------------------------------------------- step 2: conditions


def _segment_has(segment, counterparty, day: date_type) -> bool:
    if not (segment and counterparty):
        return False
    end_of_day = datetime.combine(day, datetime.max.time())
    return bool(
        frappe.db.sql(
            "select 1 from `tabCounterparty Segment Member` where parent = %s and parenttype = 'Counterparty Segment' "
            "and counterparty = %s and (added_on is null or added_on <= %s) limit 1",
            (segment, counterparty, end_of_day),
        )
    )


def _conditions_ok(discount, doc, lines, scope_lines, day, document_amount, line=None) -> bool:
    """Result of the «Умови надання» table; `line` is set when the quantity is judged per row (all_items)."""
    results = []
    for cond in discount.conditions or []:
        kind = cond.condition_kind
        if kind in ("document_amount", "item_quantity"):
            compare = COMPARE.get(cond.comparison or "ge")
            if kind == "document_amount":
                actual = document_amount
            else:
                rows = [line] if line is not None else scope_lines
                actual = sum((item.base_qty for item in rows), Decimal(0))
            results.append(bool(compare and compare(actual, _dec(cond.value))))
        elif kind == "counterparty_segment":
            results.append(_segment_has(cond.segment, _get(doc, "counterparty"), day))
        elif kind == "card_type":
            card = _get(doc, "discount_card")
            card_type = frappe.db.get_value("Discount Card", card, "card_type") if card else None
            results.append(bool(card_type) and card_type == cond.card_type)
    if not results:
        return True
    return all(results) if discount.conditions_match else any(results)


# ---------------------------------------------------------------- step 4: the percent of every row from one discount


def _percents_of(discount, doc, lines, day, moment, document_amount, rate) -> dict[tuple, Decimal]:
    """{row key (is service, number): percent} that the automatic discount gives, or {} when it does not apply."""
    if discount.disabled or not _in_period(discount, day) or not _in_schedule(discount, day, moment):
        return {}
    scope_lines = [line for line in lines if _in_scope(discount, line)]
    if not scope_lines:
        return {}
    per_row = any(c.condition_kind == "item_quantity" for c in discount.conditions or []) and (
        discount.scope_kind != "listed_items"
    )
    if per_row:
        scope_lines = [
            line
            for line in scope_lines
            if _conditions_ok(discount, doc, lines, scope_lines, day, document_amount, line)
        ]
    elif not _conditions_ok(discount, doc, lines, scope_lines, day, document_amount):
        return {}
    if not scope_lines:
        return {}
    if discount.assignment == "percent":
        percent = _dec(discount.percent)
        return {line.key: percent for line in scope_lines} if percent > 0 else {}
    return _allocate_amount(_dec(discount.amount) / rate, scope_lines)


def _allocate_amount(total: Decimal, scope_lines: list[_Line]) -> dict[tuple, Decimal]:
    """The fixed amount shared by the row amounts; the rounding remainder goes to the last row."""
    base = sum((line.amount for line in scope_lines), Decimal(0))
    total = min(_round2(total), base)
    if total <= 0 or base <= 0:
        return {}
    shares: dict[tuple, Decimal] = {}
    given = Decimal(0)
    for line in scope_lines[:-1]:
        share = _round2(total * line.amount / base)
        shares[line.key] = share
        given += share
    shares[scope_lines[-1].key] = total - given
    return {
        line.key: min(shares[line.key] / line.amount * HUNDRED, HUNDRED)
        for line in scope_lines
        if line.amount > 0 and shares[line.key] > 0
    }


# ---------------------------------------------------------------- step 5: manual, card and automatic sources


def _manual_percent(doc) -> Decimal:
    name = _get(doc, "discount_type")
    if not name:
        return Decimal(0)
    found = frappe.db.get_value("Discount Type", name, ["nature", "percent", "disabled"])
    nature, percent, disabled = found or (None, 0, 1)
    return _dec(percent) if nature == "discount" and not disabled else Decimal(0)


def _card_percent(doc, day: date_type) -> Decimal:
    name = _get(doc, "discount_card")
    if not name:
        return Decimal(0)
    found = frappe.db.get_value("Discount Card", name, ["current_percent", "valid_until", "disabled"])
    percent, valid_until, disabled = found or (0, None, 1)
    if disabled or (valid_until and day > getdate(valid_until)):
        return Decimal(0)
    return _dec(percent)


def combine(method, percents) -> Decimal:
    """The resulting percent of a row; `percents` are in the normative order: manual, card, automatic by code."""
    percents = [p for p in percents if p > 0]
    if not percents:
        return Decimal(0)
    if method == "sum":
        return min(sum(percents, Decimal(0)), HUNDRED)
    if method == "sequential":
        rest = Decimal(1)
        for percent in percents:
            rest *= 1 - percent / HUNDRED
        return (1 - rest) * HUNDRED
    return max(percents)


def _active_discounts() -> list:
    names = frappe.get_all("Automatic Discount", filters={"disabled": 0}, fields=["name", "code"], order_by="code asc")
    return [frappe.get_doc("Automatic Discount", item.name) for item in names]


# ---------------------------------------------------------------- step 6: write the result


def apply_automatic_discounts(doc) -> None:
    """Apply the automatic discounts to the rows of the document and rewrite `auto_discount_detail`.

    Does nothing when `use_discounts` or `use_automatic_discounts` is off. The rows without any source of discount
    (no manual type, no card, no automatic discount, no earlier detail row) keep their own `discount_percent`.
    """
    if not _enabled():
        return
    from beeone_app.company.settings import get_setting

    method = get_setting("discount_apply_method") or "max"
    day = getdate(_get(doc, "posting_date") or frappe.utils.today())
    moment = _document_moment(doc)
    lines = _lines(doc)
    rate = _rate(doc)
    document_amount = sum((line.amount for line in lines), Decimal(0)) * rate

    # per row: [(discount, percent)] by code ascending, which is the order of sequential
    found: dict[tuple, list] = {line.key: [] for line in lines}
    for discount in _active_discounts():
        for key, percent in _percents_of(discount, doc, lines, day, moment, document_amount, rate).items():
            found[key].append((discount, percent))

    manual = _manual_percent(doc)
    card = _card_percent(doc, day)
    had_detail = {
        (bool(_get(entry, "service_row", 0)), int(_get(entry, "inventory_row", 0) or 0)) for entry in _get(doc, DETAIL, []) or []
    }
    detail = []
    for line in lines:
        autos = found[line.key]
        if not (autos or manual or card or line.key in had_detail):
            continue
        percents = [manual, card, *[percent for _, percent in autos]]
        result = combine(method, percents)
        winner_percent = max((percent for _, percent in autos), default=None)
        winner_taken = False
        for discount, percent in autos:
            if method == "max":
                # the highest percent wins, an equal percent goes to the lower code (autos are in code order)
                is_winner = percent == winner_percent and not winner_taken and percent >= max(manual, card)
                winner_taken = winner_taken or is_winner
            else:
                is_winner = True
            entry = {
                "inventory_row": line.number,
                "discount": discount.name,
                "percent": float(percent.quantize(PERCENT_PLACES)),
                "amount": float(_round2(line.amount * percent / HUNDRED)),
                "is_winner": 1 if is_winner else 0,
            }
            if line.service:
                entry["service_row"] = 1
            detail.append(entry)
        _set(line.row, "discount_percent", float(result.quantize(PERCENT_PLACES)))
        _recalc_row(doc, line.row)
    _set(doc, DETAIL, [])
    for entry in detail:
        if isinstance(doc, dict):
            doc[DETAIL].append(entry)
        else:
            doc.append(DETAIL, entry)
    _recalc_totals(doc)


recalc_auto_discounts = apply_automatic_discounts


def _recalc_row(doc, row) -> None:
    pricing = importlib.import_module("beeone_app.sales.doctype.customer_order.pricing")
    pricing.recalc_row(doc, row)


def _recalc_totals(doc) -> None:
    pricing = importlib.import_module("beeone_app.sales.doctype.customer_order.pricing")
    pricing.recalc_totals(doc)
