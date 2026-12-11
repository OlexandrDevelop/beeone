"""The forecast layer over the register «Платіжний календар»: no doubling with the plan and the payments, the delays of
the customers, the scenarios «що як», the cash gaps (docs/гроші/звіт-платіжний-календар.md)."""

import hashlib
import json

import frappe
from frappe.utils import add_days, flt, getdate

from beeone_app.money.cash_forecast import sources

CENT = 0.005
DELAY_HISTORY_DAYS = 365
PAYMENT_REGISTRARS = ("Cash Receipt", "Bank Receipt", "Card Payment")


# ---------------------------------------------------------------- keys and scenarios


def item_key(item):
    """A stable identifier of a plan row: it survives the rebuild of the report (the date is the planned one)."""
    original = item.get("original_date") or item["payment_date"]
    raw = "|".join(
        str(item.get(field) or "")
        for field in ("source", "organization", "direction", "cash_flow_item", "counterparty", "planning_document_type", "planning_document")
    ) + "|" + str(getdate(original))
    return hashlib.md5(raw.encode("utf-8"), usedforsecurity=False).hexdigest()[:12]


def parse_scenario(scenario):
    """{"move": {key: date}, "exclude": [key]} from the filter (a JSON string or a dict)."""
    if isinstance(scenario, str):
        scenario = json.loads(scenario) if scenario.strip() else {}
    scenario = scenario or {}
    return {"move": dict(scenario.get("move") or {}), "exclude": set(scenario.get("exclude") or [])}


def apply_scenario(items, scenario):
    """The temporary changes of the user; the documents stay as they are. A moved row keeps its `original_date`."""
    scenario = parse_scenario(scenario)
    if not scenario["move"] and not scenario["exclude"]:
        return items
    result = []
    for item in items:
        key = item["key"]
        if key in scenario["exclude"]:
            continue
        moved = scenario["move"].get(key)
        if moved:
            item = {**item, "payment_date": getdate(moved), "moved": 1}
        result.append(item)
    return result


# ---------------------------------------------------------------- no doubling


def _month(date):
    return getdate(date).strftime("%Y-%m")


def _guard_keys(item):
    if item.get("counterparty"):
        return [("cp", item["counterparty"])]
    if not str(item.get("cash_flow_item") or "").startswith(sources.PSEUDO_PREFIX) and item.get("cash_flow_item"):
        return [("item", item["cash_flow_item"])]
    return []


def planned_pool(items):
    """Rests of the register plan (not the automatic rows) by (organization, direction, key, month) — only for the
    organizations of the guarded items."""
    from frappe.beeone.registers import query

    pool = {}
    for organization in {i["organization"] for i in items if i.get("guard")}:
        for row in query.balance(
            "Payment Calendar",
            at="9999-12-31",
            filters={"organization": organization},
            group_by=["payment_date", "organization", "direction", "cash_flow_item", "counterparty"],
            resources=["amount"],
        ):
            amount = flt(row.get("amount"))
            if amount <= 0:
                continue
            for key in (("cp", row.get("counterparty")), ("item", row.get("cash_flow_item"))):
                if key[1]:
                    slot = (organization, row.get("direction"), key, _month(row["payment_date"]))
                    pool[slot] = pool.get(slot, 0) + amount
    return pool


def paid_pool(items, today):
    """Cash movements of the counterparty from the start of the current month to today by (organization, direction, key,
    month)."""
    pool = {}
    start = getdate(today).replace(day=1)
    for organization in {i["organization"] for i in items if "paid" in i.get("guard", ())}:
        for row in frappe.db.sql(
            """select counterparty,
                coalesce(sum(case when amount < 0 then -amount else 0 end), 0) as paid_out,
                coalesce(sum(case when amount > 0 then amount else 0 end), 0) as paid_in
            from `tabCash Balance`
            where organization = %s and counterparty is not null and counterparty <> ''
              and posting_date between %s and %s
            group by counterparty""",
            (organization, start, getdate(today)),
            as_dict=True,
        ):
            for direction, value in (("payment", row.paid_out), ("receipt", row.paid_in)):
                pool[(organization, direction, ("cp", row.counterparty), _month(today))] = flt(value)
    return pool


def apply_guard(items, today):
    """Takes off the automatic rows what a planning document of the same counterparty (item) in the same month and the
    payments of the month already cover; a row that is covered fully disappears."""
    guarded = [i for i in items if i.get("guard")]
    if not guarded:
        return items
    planned, paid = planned_pool(guarded), paid_pool(guarded, today)
    result = []
    for item in sorted(items, key=lambda i: (i["payment_date"], i.get("planning_document") or "")):
        if item.get("guard"):
            amount = item["amount"]
            for pool, kind in ((planned, "plan"), (paid, "paid")):
                if kind not in item["guard"]:
                    continue
                for key in _guard_keys(item):
                    slot = (item["organization"], item["direction"], key, _month(item["payment_date"]))
                    taken = min(amount, pool.get(slot, 0))
                    if taken > 0:
                        pool[slot] -= taken
                        amount -= taken
            if amount <= CENT:
                continue
            item = {**item, "amount": flt(amount, 2)}
        result.append(item)
    return result


# ---------------------------------------------------------------- customer delays


def customer_delays(counterparties, today, limit):
    """Weighted average actual delay of the payment in days by counterparty: the date of the payment (a movement
    «Видаток» of the plan made by a receipt) minus the planned date over the last year; 0 … `limit`."""
    if not counterparties or limit <= 0:
        return {}
    rows = frappe.db.sql(
        """select counterparty, payment_date, posting_date, amount from `tabPayment Calendar`
        where direction = 'receipt' and movement = 'expense' and counterparty in %(cp)s
          and registrar_type in %(types)s and posting_date >= %(since)s""",
        {"cp": tuple(counterparties), "types": PAYMENT_REGISTRARS, "since": add_days(getdate(today), -DELAY_HISTORY_DAYS)},
        as_dict=True,
    )
    total, weight = {}, {}
    for row in rows:
        days = max(0, (getdate(row.posting_date) - getdate(row.payment_date)).days)
        size = abs(flt(row.amount))
        total[row.counterparty] = total.get(row.counterparty, 0) + days * size
        weight[row.counterparty] = weight.get(row.counterparty, 0) + size
    return {cp: min(limit, int(round(total[cp] / weight[cp]))) for cp in total if weight[cp] > 0}


def apply_delays(items, today, settings):
    """Shifts the future receipts of a counterparty by its average delay (overdue rows are not shifted)."""
    receipts = {i["counterparty"] for i in items if i["direction"] == "receipt" and i.get("counterparty")}
    delays = customer_delays(receipts, today, int(settings.max_delay_days or 0))
    result = []
    for item in items:
        days = delays.get(item.get("counterparty")) if item["direction"] == "receipt" else 0
        if days and days >= 1 and item["payment_date"] >= getdate(today) and item["amount"] > 0:
            item = {**item, "original_date": item["payment_date"], "payment_date": add_days(item["payment_date"], days), "delay_days": days}
        result.append(item)
    return result


# ---------------------------------------------------------------- the whole layer


def finalize(register_items, organizations, today, date_to, filters, settings):
    """Register rows + the automatic ones, without doubling, with the delays, with the scenario of the user."""
    today = getdate(today)
    items = [{**i, "source": "register", "guard": ()} for i in register_items]
    if not int(filters.get("exclude_auto") or 0):
        orgs = organizations if organizations is not None else frappe.get_all("Organization", pluck="name")
        if filters.get("organization"):
            orgs = [filters.organization]
        auto = sources.collect(sorted(orgs), today, date_to, settings)
        items.extend(apply_guard(auto, today))
    for item in items:
        item["key"] = item_key(item)
    if int(settings.use_customer_delays or 0):
        moved = set(parse_scenario(filters.get("scenario"))["move"])
        shifted = apply_delays([i for i in items if i["key"] not in moved], today, settings)
        items = shifted + [i for i in items if i["key"] in moved]
    return apply_scenario(items, filters.get("scenario"))


# ---------------------------------------------------------------- cash gaps


def analyze(opening, flows, date_from, date_to, receipts=None):
    """The cash gaps by days. `flows` — {date: Σ receipts − payments}, `receipts` — {date: Σ receipts} (optional).
    Returns {"series": [(date, balance)], "gaps": [{from, to, min_balance, min_date, shortfall, recovery_date,
    recovery_amount}], first_gap, deepest, shortfall, minimum: {balance, date}}. A gap is an unbroken run of days with a
    balance below zero; it is closed on `recovery_date` (the next day, None when the gap lasts to `date_to`) by the
    receipts of that day (T-2804: the receipt that closes the gap, the net flow of the day without `receipts`)."""
    day, end, balance = getdate(date_from), getdate(date_to), flt(opening)
    series, gaps, current = [], [], None
    while day <= end:
        balance += flows.get(day, 0)
        series.append((day, round(balance, 2)))
        if round(balance, 2) < 0:
            if current is None:
                current = {"from": day, "to": day, "min_balance": round(balance, 2), "min_date": day}
                gaps.append(current)
            current["to"] = day
            if round(balance, 2) < current["min_balance"]:
                current["min_balance"], current["min_date"] = round(balance, 2), day
        else:
            current = None
        day = add_days(day, 1)
    for gap in gaps:
        gap["shortfall"] = -gap["min_balance"]
        recovery = add_days(gap["to"], 1)
        gap["recovery_date"] = recovery if recovery <= end else None
        if gap["recovery_date"]:
            gap["recovery_amount"] = round(flt((receipts if receipts is not None else flows).get(recovery, 0)), 2)
        else:
            gap["recovery_amount"] = None
    deepest = min(gaps, key=lambda g: g["min_balance"]) if gaps else None
    lowest = min(series, key=lambda point: point[1]) if series else None
    return {
        "series": series,
        "minimum": {"date": lowest[0], "balance": lowest[1]} if lowest else None,
        "gaps": gaps,
        "first_gap": gaps[0] if gaps else None,
        "deepest": deepest,
        "shortfall": deepest["shortfall"] if deepest else 0.0,
        "has_flows": bool(flows),
    }
