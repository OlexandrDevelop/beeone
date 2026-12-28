# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Контрагенти» — the catalog of counterparties with the settlements, sales, purchases and the accounting balance.

The page stores nothing. One list of the counterparties of a group (with its subgroups): who owes whom by the registers
«Розрахунки з покупцями» / «Розрахунки з постачальниками» (debt minus advance), the balance of the settlement accounts
(36x, 37x, 63x, 68x) with a flag of the difference, sales and purchases of 30 days and 12 months, the last deal;
a card of one counterparty for the side panel and the form (contracts with the credit limit, contacts, bank accounts,
monthly sales and purchases, top items, last documents).
"""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.utils import add_days, add_months, flt, getdate, today

CUSTOMER_REGISTER = "Customer Settlements"
SUPPLIER_REGISTER = "Supplier Settlements"
SALES_REGISTER = "Sales Register"
PURCHASES_REGISTER = "Purchases Register"
LEDGER_REGISTER = "Ledger Entry"
SETTLEMENT_PREFIXES = ("36", "37", "63", "68")
FLAGS = ("customers", "suppliers", "owes_us", "we_owe", "active", "sleeping", "ledger_diff", "no_code", "no_phone")
SORTS = ("title", "code", "receivable", "payable", "balance", "sales_30", "sales_year", "purchases_year", "last_deal", "acc_balance")
ACTIVE_DAYS = 90
MONTHS = 12
EPS = 0.005
SEARCH_LENGTH = 100
SEARCH_FIELDS = ("counterparty_name", "full_name", "code", "edrpou", "itn", "main_phone", "main_email")


def _read(register, **kwargs):
    """Rows of a register by get_list (its row level security); none when the user may not read the register —
    the catalog shows the rest instead of failing (a cashier has no right to the purchases, a storekeeper to the sales)."""
    if not frappe.has_permission(register, "read"):
        return []
    return frappe.get_list(register, **kwargs)


def _parse(value, default):
    if value in (None, ""):
        return default
    return json.loads(value) if isinstance(value, str) else value


def _check_read():
    if not frappe.has_permission("Counterparty", "read"):
        frappe.throw(_("No permission to read {0}").format(_("Counterparty")), exc=frappe.PermissionError)


def rights():
    can = lambda doctype: bool(frappe.has_permission(doctype, "read"))  # noqa: E731
    return {
        "customers": can(CUSTOMER_REGISTER),
        "suppliers": can(SUPPLIER_REGISTER),
        "sales": can(SALES_REGISTER),
        "purchases": can(PURCHASES_REGISTER),
        "ledger": can(LEDGER_REGISTER),
        "create": bool(frappe.has_permission("Counterparty", "create")),
    }


# ---------------------------------------------------------------- context


@frappe.whitelist()
def get_context():
    _check_read()
    return {"tree": tree(), "rights": rights(), "today": today()}


def tree():
    rows = frappe.get_all(
        "Counterparty",
        fields=["name", "counterparty_name", "parent_counterparty", "is_group", "deletion_mark"],
        order_by="counterparty_name",
        limit_page_length=0,
    )
    groups = {r.name: r for r in rows if r.is_group}
    count = dict.fromkeys(groups, 0)
    root = 0
    for r in rows:
        if r.is_group or r.deletion_mark:
            continue
        root += 1
        parent, seen = r.parent_counterparty, set()
        while parent in groups and parent not in seen:
            seen.add(parent)
            count[parent] += 1
            parent = groups[parent].parent_counterparty
    return {
        "count": root,
        "groups": [
            {
                "name": g.name,
                "title": g.counterparty_name or g.name,
                "parent": g.parent_counterparty if g.parent_counterparty in groups else None,
                "count": count[g.name],
            }
            for g in groups.values()
        ],
    }


# ---------------------------------------------------------------- rows


def search(text):
    words = [w for w in (text or "")[:SEARCH_LENGTH].split() if w]
    if not words:
        return None
    found = None
    for word in words:
        like = f"%{word}%"
        names = set(frappe.get_all("Counterparty", or_filters=[[f, "like", like] for f in SEARCH_FIELDS], pluck="name"))
        found = names if found is None else found & names
    return found or set()


def _all_counterparties():
    return frappe.get_all(
        "Counterparty",
        fields=[
            "name", "counterparty_name", "code", "counterparty_kind", "edrpou", "itn", "is_customer", "is_supplier",
            "is_other_party", "main_phone", "main_email", "responsible", "deletion_mark", "parent_counterparty", "is_group",
        ],
        limit_page_length=0,
    )


NAME_FILTER_LIMIT = 200


def _query(fn, register, **kwargs):
    """A platform balance / turnover of a register (its totals tables, as 1C; the row level rights); none when the
    user may not read the register."""
    from frappe.beeone.registers import query as register_query

    if not frappe.has_permission(register, "read"):
        return []
    return getattr(register_query, fn)(register, **kwargs)


def settlements(register, names, date):
    """{counterparty: {"debt", "advance"}} of a settlements register at the end of the date (the platform balance:
    the register keeps the amount with the sign of its movement)."""
    if not names:
        return {}
    filters = {"counterparty": list(names)} if len(names) <= NAME_FILTER_LIMIT else {}
    wanted = set(names)
    out = {}
    for r in _query("balance", register, at=date, filters=filters, group_by=["counterparty", "settlement_type"], resources=["amount"]):
        if r["counterparty"] in wanted:
            kind = "debt" if r["settlement_type"] == "debt" else "advance"
            out.setdefault(r["counterparty"], {"debt": 0.0, "advance": 0.0})[kind] += flt(r["amount"])
    return out


def _position(cs, ss):
    """(owes us, we owe, balance) of the customer and supplier settlements: each side nets its debt with its advance."""
    customer = cs["debt"] - cs["advance"]  # > 0: the customer owes us; < 0: the advance we received
    supplier = ss["debt"] - ss["advance"]  # > 0: we owe the supplier; < 0: the advance we paid
    return max(customer, 0) + max(-supplier, 0), max(-customer, 0) + max(supplier, 0), customer - supplier


def _signed(row):
    """The amount of a settlements row with the sign of its movement (the register keeps it by the direction)."""
    return abs(flt(row.amount)) * (-1 if row.direction == "expense" else 1)


def turnover(register, names, date_from, date_to):
    """{counterparty: amount} of the sales / purchases register within the dates (the platform turnover)."""
    if not names:
        return {}
    filters = {"counterparty": list(names)} if len(names) <= NAME_FILTER_LIMIT else {}
    wanted = set(names)
    return {
        r["counterparty"]: flt(r["amount"], 2)
        for r in _query("turnover", register, start=date_from, end=date_to, filters=filters, group_by=["counterparty"], resources=["amount"])
        if r["counterparty"] in wanted
    }


LAST_DEAL_DAYS = 400


def last_deal(names, date):
    """{counterparty: the date of the last sale or purchase}: the movements of the recent days; the month of an older
    one from the monthly totals and its date from the movements of that month only."""
    from frappe.beeone import db
    from frappe.beeone.registers import totals
    from frappe.beeone.registers.meta import get_register

    out = {}
    wanted = set(names)

    def keep(cp, value):
        if cp in wanted and value and (cp not in out or getdate(value) > getdate(out[cp])):
            out[cp] = getdate(value)

    recent = add_days(date, -LAST_DEAL_DAYS)
    for register in (SALES_REGISTER, PURCHASES_REGISTER):
        if not names or not frappe.has_permission(register, "read"):
            continue
        for r in _read(
            register,
            filters={"posting_date": ["between", [recent, date]]},
            fields=["counterparty", {"MAX": "posting_date", "as": "last"}],
            group_by="counterparty",
            order_by="",
            limit_page_length=0,
        ):
            keep(r.counterparty, r.last)
    older = [n for n in names if n not in out]
    for register in (SALES_REGISTER, PURCHASES_REGISTER):
        if not older or not frappe.has_permission(register, "read"):
            continue
        reg = get_register(register)
        if not totals.has_totals(reg):
            continue
        q = db.quote
        months = frappe.db.sql(
            f"SELECT {q('counterparty')}, MAX({q('period')}) FROM {q(totals.totals_table(register))} "
            f"WHERE {q('period')} < %s GROUP BY {q('counterparty')}",
            [recent],
        )
        by_month = {}
        for cp, month in months:
            if cp in older and month:
                by_month.setdefault(getdate(month), []).append(cp)
        for month, cps in by_month.items():
            for r in _read(
                register,
                filters={"counterparty": ["in", cps], "posting_date": ["between", [month, add_days(add_months(month, 1), -1)]]},
                fields=["counterparty", {"MAX": "posting_date", "as": "last"}],
                group_by="counterparty",
                order_by="",
                limit_page_length=0,
            ):
                keep(r.counterparty, r.last)
    return out


def settlement_accounts():
    """Balance accounts of the settlements (36x, 37x, 63x, 68x) with the counterparty as the first subconto."""
    names = frappe.get_all(
        "Ledger Account Subconto",
        filters={"parenttype": "Ledger Account", "subconto_kind": "counterparty", "idx": 1},
        pluck="parent",
    )
    names = [n for n in names if n.startswith(SETTLEMENT_PREFIXES)]
    accounts = frappe.get_all(
        "Ledger Account", filters={"name": ["in", names or [""]], "off_balance": 0}, fields=["name", "parent_account"]
    )
    chosen = {a.name for a in accounts}
    return sorted(a.name for a in accounts if a.parent_account not in chosen)


def ledger(names, date, by_account=False):
    """{counterparty: Дт − Кт} (or {(counterparty, account): …}) of the settlement accounts at the end of the date."""
    from beeone_app.ledger import queries

    wanted = set(names)
    accounts = settlement_accounts()
    out = {}
    if not accounts or not wanted:
        return out
    for organization in frappe.get_all("Organization", pluck="name"):
        for row in queries.balance(organization, accounts, date, levels=(1,)):
            cp = (tuple(row["levels"]) + (None,))[0]
            if cp not in wanted:
                continue
            key = (cp, row["account"]) if by_account else cp
            out[key] = out.get(key, 0.0) + flt(row["amount"])
    return out


def _passes(row, flags):
    checks = {
        "customers": lambda r: r["is_customer"],
        "suppliers": lambda r: r["is_supplier"],
        "owes_us": lambda r: r["receivable"] > EPS,
        "we_owe": lambda r: r["payable"] > EPS,
        "active": lambda r: r["active"],
        "sleeping": lambda r: not r["active"] and r["last_deal"],
        "ledger_diff": lambda r: r["ledger_diff"],
        "no_code": lambda r: not r["tax_code"],
        "no_phone": lambda r: not r["phone"],
    }
    return all(checks[f](row) for f in flags)


def _sort_key(sort):
    if sort in ("title", "code"):
        return lambda r: (str(r[sort] or "").lower(), r["name"])
    if sort == "last_deal":
        return lambda r: (r["last_deal"] is None, str(r["last_deal"] or ""))
    return lambda r: (r[sort] is None, r[sort] if r[sort] is not None else 0)


def _base_rows(date):
    """Every counterparty (not a group, the marked too) with its figures; {"rows": {name: row}, "parents": {...}}."""
    r = rights()
    every = _all_counterparties()
    parents = {c.name: c.parent_counterparty for c in every}
    cps = [c for c in every if not c.is_group]
    names = [c.name for c in cps]
    cust = settlements(CUSTOMER_REGISTER, names, date) if r["customers"] else {}
    supp = settlements(SUPPLIER_REGISTER, names, date) if r["suppliers"] else {}
    sales_30 = turnover(SALES_REGISTER, names, add_days(date, -29), date) if r["sales"] else {}
    sales_year = turnover(SALES_REGISTER, names, add_days(add_months(date, -12), 1), date) if r["sales"] else {}
    purch_year = turnover(PURCHASES_REGISTER, names, add_days(add_months(date, -12), 1), date) if r["purchases"] else {}
    deals = last_deal(names, date)
    acc = ledger(names, date) if r["ledger"] else {}
    employees = dict(
        frappe.get_all("Employee", filters={"name": ["in", [c.responsible for c in cps if c.responsible] or [""]]}, fields=["name", "title"], as_list=True)
    )
    active_from = add_days(date, -ACTIVE_DAYS)
    rows = {}
    for c in cps:
        cs = cust.get(c.name, {"debt": 0.0, "advance": 0.0})
        ss = supp.get(c.name, {"debt": 0.0, "advance": 0.0})
        receivable, payable, balance = _position(cs, ss)
        acc_balance = acc.get(c.name, 0.0) if r["ledger"] else None
        last = deals.get(c.name)
        rows[c.name] = {
            "name": c.name,
            "title": c.counterparty_name or c.name,
            "code": c.code,
            "kind": c.counterparty_kind,
            "tax_code": c.edrpou or c.itn,
            "is_customer": c.is_customer,
            "is_supplier": c.is_supplier,
            "is_other": c.is_other_party,
            "phone": c.main_phone,
            "email": c.main_email,
            "responsible": employees.get(c.responsible) or c.responsible,
            "marked": c.deletion_mark,
            "receivable": receivable,
            "payable": payable,
            "balance": balance,
            "acc_balance": acc_balance,
            "ledger_diff": bool(r["ledger"] and (r["customers"] or r["suppliers"]) and abs(acc_balance - balance) > 0.01),
            "sales_30": sales_30.get(c.name, 0.0),
            "sales_year": sales_year.get(c.name, 0.0),
            "purchases_year": purch_year.get(c.name, 0.0),
            "last_deal": last,
            "active": bool(last and getdate(last) >= active_from),
        }
    return {"rows": rows, "parents": parents}


def _in_group(name, group, parents):
    seen = set()
    parent = parents.get(name)
    while parent and parent not in seen:
        if parent == group:
            return True
        seen.add(parent)
        parent = parents.get(parent)
    return False


@frappe.whitelist()
def get_rows(params=None):
    """Rows and totals; the figures come from a shared copy of a minute (core/catalog_cache.py), «Оновити» rebuilds it."""
    from beeone_app.core.catalog_cache import cached

    _check_read()
    params = _parse(params, {})
    date = getdate(params.get("date") or today())
    flags = [f for f in (params.get("flags") or []) if f in FLAGS]
    base = cached("counterparties", [str(date)], lambda: _base_rows(date), refresh=bool(params.get("refresh")))
    group = params.get("group")
    found = search(params.get("search"))
    rows = [
        row
        for row in base["rows"].values()
        if (params.get("show_marked") or not row["marked"])
        and (found is None or row["name"] in found)
        and (not group or _in_group(row["name"], group, base["parents"]))
        and _passes(row, flags)
    ]
    sort = params.get("sort") if params.get("sort") in SORTS else "title"
    rows.sort(key=_sort_key(sort), reverse=bool(params.get("desc")))
    totals = {f: sum(flt(x[f]) for x in rows) for f in ("receivable", "payable", "balance", "acc_balance", "sales_30", "sales_year", "purchases_year")}
    totals["count"] = len(rows)
    totals["ledger_diff"] = sum(1 for x in rows if x["ledger_diff"])
    return {"rows": rows, "totals": totals, "rights": rights()}


# ---------------------------------------------------------------- card


def _titles(doctype, names, field):
    names = [n for n in set(names) if n]
    if not names:
        return {}
    return dict(frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", field], as_list=True))


def _by_contract(register, cp, date):
    out = {}
    for r in _query("balance", register, at=date, filters={"counterparty": cp}, group_by=["contract", "settlement_type"], resources=["amount"]):
        kind = "debt" if r["settlement_type"] == "debt" else "advance"
        out.setdefault(r["contract"] or "", {"debt": 0.0, "advance": 0.0})[kind] += flt(r["amount"])
    return out


def contracts_of(cp, date, r, marked=False):
    """The contracts with their balance, the newest first; `marked` adds the ones marked for deletion."""
    contracts = frappe.get_all(
        "Counterparty Contract",
        filters={"counterparty": cp} if marked else {"counterparty": cp, "deletion_mark": 0},
        fields=["name", "organization", "deletion_mark", "contract_name", "contract_kind", "contract_number", "contract_date", "valid_until", "payment_term_days", "credit_limit", "settlement_currency"],
        order_by="contract_date desc, creation desc",
    )
    cust = _by_contract(CUSTOMER_REGISTER, cp, date) if r["customers"] else {}
    supp = _by_contract(SUPPLIER_REGISTER, cp, date) if r["suppliers"] else {}
    out = []
    for c in contracts:
        cs = cust.get(c.name, {"debt": 0.0, "advance": 0.0})
        ss = supp.get(c.name, {"debt": 0.0, "advance": 0.0})
        balance = (cs["debt"] - cs["advance"]) - (ss["debt"] - ss["advance"])
        out.append({**c, "balance": balance, "expired": bool(c.valid_until and getdate(c.valid_until) < getdate(date))})
    return out


def _monthly(register, cp, date, months=MONTHS):
    first = getdate(date).replace(day=1)
    keys, y, m = [], first.year, first.month
    for _i in range(months):
        keys.append(f"{y:04d}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    keys.reverse()
    rows = _read(
        register,
        filters={"counterparty": cp, "posting_date": ["between", [getdate(keys[0] + "-01"), date]]},
        fields=["posting_date", "amount"],
        order_by="",
        limit_page_length=0,
    )
    out = dict.fromkeys(keys, 0.0)
    for row in rows:
        k = str(row.posting_date)[:7]
        if k in out:
            out[k] += flt(row.amount)
    return [{"month": k, "amount": v} for k, v in out.items()]


def _top_items(register, cp, date, days=365, limit=8):
    rows = _read(
        register,
        filters={"counterparty": cp, "posting_date": ["between", [add_days(date, -days + 1), date]]},
        fields=["item", {"SUM": "qty", "as": "qty"}, {"SUM": "amount", "as": "amount"}],
        group_by="item",
        order_by="",
        limit_page_length=0,
    )
    rows = sorted((x for x in rows if flt(x.amount) > EPS), key=lambda x: -flt(x.amount))[:limit]
    items = {i.name: i for i in frappe.get_all("Item", filters={"name": ["in", [x.item for x in rows] or [""]]}, fields=["name", "item_name", "stock_uom"])}
    return [
        {"item": x.item, "title": items[x.item].item_name if x.item in items else x.item, "uom": items[x.item].stock_uom if x.item in items else "", "qty": flt(x.qty), "amount": flt(x.amount)}
        for x in rows
    ]


def _documents(cp, r, limit=12):
    """The last documents of the settlements (sales, payments, receipts) of the counterparty, newest first."""
    docs = {}
    for register, on in ((CUSTOMER_REGISTER, r["customers"]), (SUPPLIER_REGISTER, r["suppliers"])):
        if not on:
            continue
        rows = _read(
            register,
            filters={"counterparty": cp},
            fields=["registrar_type", "registrar", "posting_date", "settlement_type", "direction", {"SUM": "amount", "as": "amount"}],
            group_by="registrar_type, registrar, posting_date, settlement_type, direction",
            order_by="",
            limit_page_length=0,
        )
        sign = 1 if register == CUSTOMER_REGISTER else -1
        for row in rows:
            key = (row.registrar_type, row.registrar)
            d = docs.setdefault(key, {"doctype": row.registrar_type, "name": row.registrar, "date": row.posting_date, "amount": 0.0})
            # the effect on «owes us»: a debt adds, an advance subtracts; the supplier side is the reverse
            d["amount"] += sign * (1 if row.settlement_type == "debt" else -1) * _signed(row)
    out = sorted(docs.values(), key=lambda d: (str(d["date"] or ""), d["name"]), reverse=True)[:limit]
    return out


def _group_path(parent):
    path, seen = [], set()
    while parent and parent not in seen:
        seen.add(parent)
        row = frappe.db.get_value("Counterparty", parent, ["counterparty_name", "parent_counterparty"], as_dict=True)
        if not row:
            break
        path.insert(0, {"name": parent, "title": row.counterparty_name or parent})
        parent = row.parent_counterparty
    return path


@frappe.whitelist()
def get_card(counterparty, full=0):
    """Everything about one counterparty: the side panel of the catalog; `full` adds the history for the form."""
    _check_read()
    doc = frappe.get_doc("Counterparty", counterparty)
    doc.check_permission("read")
    date = getdate(today())
    r = rights()
    cust = settlements(CUSTOMER_REGISTER, [doc.name], date).get(doc.name, {"debt": 0.0, "advance": 0.0}) if r["customers"] else None
    supp = settlements(SUPPLIER_REGISTER, [doc.name], date).get(doc.name, {"debt": 0.0, "advance": 0.0}) if r["suppliers"] else None
    cs = cust or {"debt": 0.0, "advance": 0.0}
    ss = supp or {"debt": 0.0, "advance": 0.0}
    receivable, payable, balance = _position(cs, ss)
    accounting = []
    if r["ledger"]:
        by_acc = ledger([doc.name], date, by_account=True)
        accounting = [{"account": acc, "balance": v} for (_c, acc), v in sorted(by_acc.items(), key=lambda kv: kv[0][1]) if abs(v) > EPS]
    contracts = contracts_of(doc.name, date, r)
    limit = sum(flt(c["credit_limit"]) for c in contracts if c["contract_kind"] in ("with_customer", "with_commission_agent"))
    contacts = frappe.get_all(
        "Contact Person",
        filters={"counterparty": doc.name, "deletion_mark": 0},
        fields=["name", "contact_name", "position", "main_phone", "main_email", "is_main"],
        order_by="is_main desc, contact_name",
    )
    banks = frappe.get_all(
        "Bank Account",
        filters={"owner_type": "counterparty", "owner": doc.name, "deletion_mark": 0},
        fields=["name", "iban", "bank", "currency", "is_closed"],
        order_by="is_closed, creation",
    )
    bank_titles = _titles("Bank", [b.bank for b in banks], "title") if frappe.db.exists("DocType", "Bank") else {}
    for b in banks:
        b["bank_title"] = bank_titles.get(b.bank) or b.bank
    sales_30 = turnover(SALES_REGISTER, [doc.name], add_days(date, -29), date).get(doc.name, 0.0) if r["sales"] else None
    sales_year = turnover(SALES_REGISTER, [doc.name], add_days(add_months(date, -12), 1), date).get(doc.name, 0.0) if r["sales"] else None
    purch_year = turnover(PURCHASES_REGISTER, [doc.name], add_days(add_months(date, -12), 1), date).get(doc.name, 0.0) if r["purchases"] else None
    out = {
        "name": doc.name,
        "title": doc.counterparty_name,
        "full_name": doc.full_name if doc.full_name and doc.full_name != doc.counterparty_name else None,
        "code": doc.code,
        "kind": doc.counterparty_kind,
        "edrpou": doc.edrpou,
        "itn": doc.itn,
        "roles": {
            "customer": doc.is_customer, "supplier": doc.is_supplier, "other": doc.is_other_party,
            "consignor": doc.is_consignor, "commission_agent": doc.is_commission_agent,
        },
        "phone": doc.main_phone,
        "email": doc.main_email,
        "address": doc.legal_address,
        "responsible": frappe.db.get_value("Employee", doc.responsible, "title") if doc.responsible else None,
        "marked": doc.deletion_mark,
        "group_path": _group_path(doc.parent_counterparty),
        "customer": cust,
        "supplier": supp,
        "balance": balance,
        "receivable": receivable,
        "payable": payable,
        "credit_limit": limit,
        "accounting": accounting,
        "acc_balance": sum(a["balance"] for a in accounting) if r["ledger"] else None,
        "contracts": contracts,
        "contacts": contacts,
        "banks": banks,
        "sales_30": sales_30,
        "sales_year": sales_year,
        "purchases_year": purch_year,
        "last_deal": last_deal([doc.name], date).get(doc.name),
        "documents": _documents(doc.name, r),
        "rights": r,
    }
    if int(full or 0):
        out["sales_monthly"] = _monthly(SALES_REGISTER, doc.name, date) if r["sales"] else []
        out["purchases_monthly"] = _monthly(PURCHASES_REGISTER, doc.name, date) if r["purchases"] else []
        out["top_sold"] = _top_items(SALES_REGISTER, doc.name, date) if r["sales"] else []
        out["top_bought"] = _top_items(PURCHASES_REGISTER, doc.name, date) if r["purchases"] else []
    return out
