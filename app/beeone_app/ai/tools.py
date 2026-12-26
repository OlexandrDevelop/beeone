# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Checks and data tools of BeeOne for the AI assistant (hook beeone_ai_tools, frappe.beeone.ai.tools).

The checks are plain queries: the model only chooses them and explains the result; the user may also run
a check with a button, without the model. Each one reads with the rights of the user: the register DocType
must be readable and the organization one the user may use.
"""

import frappe
from frappe import _
from frappe.beeone.ai.tools import link_of
from frappe.utils import add_days, flt, get_first_day, get_last_day, getdate, today

MAX_PROBLEMS = 25
STOCK_DOCS_DAYS = 92
EPS_QTY = 0.0001
EPS_AMOUNT = 0.01


def _organization(organization):
    from beeone_app.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance as osv

    if organization and not frappe.db.exists("Organization", organization):
        found = frappe.get_all("Organization", filters={"title": ("like", f"%{organization}%")}, pluck="name", limit=1)
        organization = found[0] if found else None
    organization = organization or osv._main_organization()
    if not organization:
        frappe.throw(_("Не вказано організацію"))
    allowed = osv._allowed_organizations()
    if allowed is not None and organization not in allowed:
        raise frappe.PermissionError(_("Немає доступу до організації {0}").format(organization))
    return organization


def _need_read(*doctypes):
    for doctype in doctypes:
        if not frappe.has_permission(doctype, "read"):
            raise frappe.PermissionError(_("Немає права читати «{0}»").format(_(doctype)))


def _title(doctype, name, field):
    return frappe.db.get_value(doctype, name, field) or name if name else ""


def _problem(severity, message, doctype=None, name=None, personal=None):
    out = {"severity": severity, "message": message}
    if personal:
        out["_personal"] = [personal]
    if doctype and name:
        out.update(doctype=doctype, name=name, _link=link_of(doctype, name))
    return out


def _cut(problems):
    """At most MAX_PROBLEMS problems of each severity; the rest is counted."""
    out, counts = [], {}
    for p in problems:
        counts[p["severity"]] = counts.get(p["severity"], 0) + 1
        if counts[p["severity"]] <= MAX_PROBLEMS:
            out.append(p)
    hidden = sum(max(0, n - MAX_PROBLEMS) for n in counts.values())
    if hidden:
        out.append(_problem("info", _("Ще {0} рядків не показано: відкрийте звіт, щоб побачити всі").format(hidden)))
    return out, counts


def _summary(counts, ok_text):
    if not counts.get("error") and not counts.get("warning"):
        return ok_text
    parts = []
    if counts.get("error"):
        parts.append(_("помилок: {0}").format(counts["error"]))
    if counts.get("warning"):
        parts.append(_("попереджень: {0}").format(counts["warning"]))
    return _("Знайдено {0}").format(", ".join(parts))


# ------------------------------------------------------------------ stock


def _stock_rows(organization, on_date, warehouse=None, having="", extra_fields=""):
    conditions = ["organization = %(organization)s", "posting_date <= %(on_date)s"]
    if warehouse:
        conditions.append("warehouse = %(warehouse)s")
    return frappe.db.sql(
        f"""select warehouse, item, item_variant, batch, sum(qty) as qty, sum(amount) as amount{extra_fields}
        from `tabStock` where {' and '.join(conditions)}
        group by warehouse, item, item_variant, batch {having}
        order by warehouse, item""",
        {"organization": organization, "on_date": on_date, "warehouse": warehouse},
        as_dict=True,
    )


def _item_label(row):
    label = _title("Item", row.item, "item_name")
    if row.get("item_variant"):
        label += f" ({_title('Item Variant', row.item_variant, 'title') if frappe.get_meta('Item Variant').has_field('title') else row.item_variant})"
    if row.get("batch"):
        label += f", партія {row.batch}"
    return label


def check_stock(organization=None, on_date=None, warehouse=None):
    """Stock balances: negative ones, cost without quantity, the register against the stock accounts, the
    accounting balance against the warehouse one, unposted stock documents."""
    _need_read("Stock")
    organization = _organization(organization)
    on_date = getdate(on_date or today())
    if warehouse and not frappe.db.exists("Business Unit", warehouse):
        found = frappe.get_all("Business Unit", filters={"title": ("like", f"%{warehouse}%")}, pluck="name", limit=1)
        warehouse = found[0] if found else None
    problems = []
    wh = lambda name: _title("Business Unit", name, "title")  # noqa: E731

    for row in _stock_rows(organization, on_date, warehouse, f"having sum(qty) < -{EPS_QTY}"):
        problems.append(
            _problem(
                "error",
                _("Від'ємний залишок: {0} на складі «{1}» — {2} (сума {3})").format(_item_label(row), wh(row.warehouse), flt(row.qty, 3), flt(row.amount, 2)),
                "Item",
                row.item,
            )
        )
    for row in _stock_rows(organization, on_date, warehouse, f"having abs(sum(qty)) < {EPS_QTY} and abs(sum(amount)) >= {EPS_AMOUNT}"):
        problems.append(
            _problem(
                "warning",
                _("Залишилась вартість без кількості: {0} на складі «{1}» — {2} грн; її спише закриття місяця або коригування вартості").format(
                    _item_label(row), wh(row.warehouse), flt(row.amount, 2)
                ),
                "Item",
                row.item,
            )
        )
    for row in _stock_rows(organization, on_date, warehouse, f"having sum(qty) > {EPS_QTY} and sum(amount) < -{EPS_AMOUNT}"):
        problems.append(
            _problem(
                "error",
                _("Від'ємна вартість при додатній кількості: {0} на складі «{1}» — {2} шт., {3} грн").format(
                    _item_label(row), wh(row.warehouse), flt(row.qty, 3), flt(row.amount, 2)
                ),
                "Item",
                row.item,
            )
        )
    checked = [
        _("від'ємні залишки товарів"),
        _("вартість без кількості та від'ємна вартість"),
    ]

    if frappe.has_permission("Stock In Warehouses", "read"):
        checked.append(_("облікові залишки проти залишків на складах (ордерний облік)"))
        cond = "and warehouse = %(warehouse)s" if warehouse else ""
        rows = frappe.db.sql(
            f"""select s.warehouse, s.item, s.v as item_variant, s.q as qty, coalesce(w.q, 0) as wh_qty from
            (select warehouse, item, coalesce(item_variant, '') v, sum(qty) q from `tabStock`
             where organization = %(organization)s and posting_date <= %(on_date)s {cond} group by warehouse, item, coalesce(item_variant, '')) s
            left join
            (select warehouse, item, coalesce(item_variant, '') v, sum(qty) q from `tabStock In Warehouses`
             where organization = %(organization)s and posting_date <= %(on_date)s {cond} group by warehouse, item, coalesce(item_variant, '')) w
            on s.warehouse = w.warehouse and s.item = w.item and s.v = w.v
            where abs(s.q - coalesce(w.q, 0)) > {EPS_QTY}
            and exists (select 1 from `tabStock In Warehouses` x where x.organization = %(organization)s and x.warehouse = s.warehouse)""",
            {"organization": organization, "on_date": on_date, "warehouse": warehouse},
            as_dict=True,
        )
        for row in rows:
            problems.append(
                _problem(
                    "warning",
                    _("Розбіжність облікового і складського залишку: {0} на складі «{1}» — за обліком {2}, на складі {3}").format(
                        _item_label(row), wh(row.warehouse), flt(row.qty, 3), flt(row.wh_qty, 3)
                    ),
                    "Item",
                    row.item,
                )
            )

    if not warehouse and frappe.has_permission("Ledger Account", "read"):
        from beeone_app.ledger import express_check
        from beeone_app.ledger.queries import balance

        checked.append(_("вартість у регістрі запасів проти рахунків обліку запасів (20, 22, 26, 28)"))
        accounts = [
            a.name
            for a in frappe.get_all("Ledger Account", filters={"is_group": 0, "off_balance": 0}, fields=["name", "code"])
            if (a.code or a.name).startswith(express_check.STOCK_PREFIXES)
        ]
        register = flt(frappe.db.sql("select sum(amount) from `tabStock` where organization = %s and posting_date <= %s", (organization, on_date))[0][0], 2)
        ledger = flt(sum(r.get("amount") or 0 for r in balance(organization, accounts, on_date)), 2) if accounts else 0
        if abs(register - ledger) >= 1:
            problems.append(
                _problem(
                    "warning",
                    _(
                        "Вартість запасів у регістрі ({0} грн) не дорівнює сальдо рахунків запасів ({1} грн), різниця {2} грн. "
                        "Так буває до закриття місяця (собівартість списання ще оцінкова) або коли документи не проведені в бухобліку"
                    ).format(register, ledger, flt(register - ledger, 2)),
                )
            )

    registrars = [r[0] for r in frappe.db.sql("select distinct registrar_type from `tabStock`") if r[0]]
    since = add_days(on_date, -STOCK_DOCS_DAYS)
    checked.append(_("непроведені складські документи за останні 3 місяці"))
    for doctype in registrars:
        meta = frappe.get_meta(doctype)
        date_field = next((f for f in ("posting_date", "document_date", "date") if meta.has_field(f)), None)
        if not meta.is_submittable or not date_field or not frappe.has_permission(doctype, "read"):
            continue
        filters = {"docstatus": 0, date_field: ("between", [since, on_date])}
        if meta.has_field("organization"):
            filters["organization"] = organization
        for name in frappe.get_list(doctype, filters=filters, pluck="name", order_by=f"{date_field} asc", limit_page_length=MAX_PROBLEMS + 1):
            problems.append(_problem("warning", _("Не проведено: {0} {1}").format(_(doctype), name), doctype, name))

    problems, counts = _cut(problems)
    return {
        "organization": organization,
        "on_date": str(on_date),
        "warehouse": warehouse,
        "checked": checked,
        "summary": _summary(counts, _("Залишки в порядку: проблем не знайдено")),
        "problems": problems,
    }


def find_items(text, limit=20):
    """Item names (the internal ids) of what a user calls an item: the code with or without its leading zeros
    («1165» is 000001165), the article, a barcode, the id, or a part of the name. [] when nothing matches."""
    text = (text or "").strip()
    if not text:
        return []
    if frappe.db.exists("Item", text):
        return [text]
    found = frappe.db.sql(
        """select name from `tabItem`
        where item_code = %(t)s or sku = %(t)s
           or (%(digits)s and trim(leading '0' from item_code) = trim(leading '0' from %(t)s) and trim(leading '0' from %(t)s) <> '')
        limit %(limit)s""",
        {"t": text, "digits": text.isdigit(), "limit": limit},
        pluck=True,
    )
    if not found and frappe.db.exists("DocType", "Item Barcode"):
        found = frappe.get_all("Item Barcode", filters={"barcode": text}, pluck="item", limit=limit)
    if not found:
        found = frappe.get_all("Item", filters={"item_name": ("like", f"%{text}%"), "is_group": 0}, pluck="name", limit=limit)
    return list(dict.fromkeys(found))


def stock_balance(item=None, warehouse=None, on_date=None, organization=None, limit=30):
    """Quantity and cost of the goods on the warehouses."""
    _need_read("Stock")
    organization = _organization(organization)
    on_date = getdate(on_date or today())
    conditions = ["s.organization = %(organization)s", "s.posting_date <= %(on_date)s"]
    values = {"organization": organization, "on_date": on_date}
    if item:
        names = find_items(item)
        if names:
            conditions.append("s.item in %(items)s")
            values["items"] = tuple(names)
        else:
            conditions.append("(s.item = %(item)s or i.item_name ilike %(like)s)")
            values.update(item=item, like=f"%{item}%")
    if warehouse:
        conditions.append("(s.warehouse = %(warehouse)s or b.title ilike %(wlike)s)")
        values.update(warehouse=warehouse, wlike=f"%{warehouse}%")
    rows = frappe.db.sql(
        f"""select s.item, i.item_name, s.warehouse, b.title as warehouse_name, sum(s.qty) as qty, sum(s.amount) as amount
        from `tabStock` s left join `tabItem` i on i.name = s.item left join `tabBusiness Unit` b on b.name = s.warehouse
        where {' and '.join(conditions)}
        group by s.item, i.item_name, s.warehouse, b.title having abs(sum(s.qty)) > {EPS_QTY} or abs(sum(s.amount)) >= {EPS_AMOUNT}
        order by sum(s.amount) desc limit {max(1, min(int(limit or 30), 100))}""",
        values,
        as_dict=True,
    )
    for r in rows:
        r["qty"], r["amount"] = flt(r.qty, 3), flt(r.amount, 2)
        r["_link"] = link_of("Item", r.item)
    return {"organization": organization, "on_date": str(on_date), "rows": rows, "note": "amount is the cost in the organization's currency"}


MOVES_SHOWN = 15


def stock_movements(item, warehouse=None, organization=None, on_date=None):
    """The movements of one item by warehouse with the running balance: where it went below zero and by which document.

    For «why is the balance negative»: the register «Запаси на складах» in the order of the moments, the balance after
    every movement, the first movement after which it became negative (the document, how much it took, how much there
    was before) and the last movements; the document types in Ukrainian with links."""
    _need_read("Stock In Warehouses")
    organization = _organization(organization)
    on_date = getdate(on_date or today())
    names = find_items(item)
    if not names:
        return {"error": "not_found", "message": _("Товар «{0}» не знайдено").format(item)}
    if len(names) > 1:
        return {
            "error": "ambiguous",
            "message": _("Знайдено кілька товарів, уточніть код"),
            "items": [{"item": n, "title": frappe.db.get_value("Item", n, "item_name"), "_link": link_of("Item", n)} for n in names[:10]],
        }
    name = names[0]
    meta = frappe.db.get_value("Item", name, ["item_name", "item_code", "stock_uom"], as_dict=True)
    conditions = ["item = %(item)s", "organization = %(organization)s", "posting_date <= %(on_date)s"]
    values = {"item": name, "organization": organization, "on_date": on_date}
    if warehouse:
        conditions.append("warehouse = %(warehouse)s")
        values["warehouse"] = warehouse
    rows = frappe.db.sql(
        f"""select warehouse, posting_date, posting_time, registrar_type, registrar, sum(qty) as qty, min(creation) as written
        from `tabStock In Warehouses` where {' and '.join(conditions)}
        group by warehouse, posting_date, posting_time, registrar_type, registrar
        order by warehouse, posting_date, posting_time, written""",
        values,
        as_dict=True,
    )
    titles = dict(frappe.get_all("Business Unit", fields=["name", "title"], as_list=True))
    result = []
    by_wh = {}
    for r in rows:
        by_wh.setdefault(r.warehouse, []).append(r)
    for wh, moves in by_wh.items():
        balance, first_negative, shown = 0.0, None, []
        for r in moves:
            before = balance
            balance = flt(balance + flt(r.qty), 3)
            entry = {
                "date": str(r.posting_date),
                "document": f"{_(r.registrar_type)} {r.registrar}",
                "qty": flt(r.qty, 3),
                "balance_before": flt(before, 3),
                "balance_after": balance,
                "_link": link_of(r.registrar_type, r.registrar),
            }
            if first_negative is None and balance < -EPS_QTY and before >= -EPS_QTY:
                first_negative = entry
            shown.append(entry)
        result.append({
            "warehouse": titles.get(wh) or wh,
            "balance": balance,
            "went_negative": first_negative,
            "movements": len(moves),
            "last_movements": shown[-MOVES_SHOWN:],
        })
    return {
        "item": meta.item_name,
        "code": meta.item_code,
        "unit": meta.stock_uom,
        "organization": organization,
        "on_date": str(on_date),
        "_link": link_of("Item", name),
        "warehouses": result,
        "note": "qty and balances are in the unit of the item; went_negative is the first movement after which the balance became negative (the expense took more than balance_before)",
    }


def slow_moving_stock(organization=None, warehouse=None, min_days=90, on_date=None, limit=25):
    """Items lying in warehouses without sales for at least `min_days` days, with frozen cost and break-even discount."""
    from beeone_app.sales.sales_register_queries import COST_RIGHT, _can_see_cost

    _need_read("Stock")
    if not _can_see_cost() and "System Manager" not in frappe.get_roles():
        raise frappe.PermissionError(_("Немає права «{0}»").format(COST_RIGHT))
    organization = _organization(organization)
    on_date = getdate(on_date or today())
    min_days = max(1, int(min_days or 90))
    limit = max(1, min(int(limit or 25), 50))
    if warehouse and not frappe.db.exists("Business Unit", warehouse):
        found = frappe.get_all("Business Unit", filters={"title": ("like", f"%{warehouse}%")}, pluck="name", limit=1)
        warehouse = found[0] if found else None

    wh_cond = "AND warehouse = %(warehouse)s" if warehouse else ""
    all_rows = frappe.db.sql(
        f"""
        WITH stock_bal AS (
            SELECT
                warehouse,
                item,
                sum(qty) AS qty,
                sum(amount) AS amount,
                max(CASE WHEN qty < -{EPS_QTY} THEN posting_date END) AS last_out_date,
                max(CASE WHEN qty > {EPS_QTY} THEN posting_date END) AS last_receipt_date
            FROM `tabStock`
            WHERE organization = %(organization)s AND posting_date <= %(on_date)s {wh_cond}
            GROUP BY warehouse, item
            HAVING sum(qty) > {EPS_QTY}
        ),
        last_sale AS (
            SELECT DISTINCT ON (item)
                item,
                posting_date AS last_sale_date,
                CASE WHEN qty > {EPS_QTY} THEN amount / qty END AS last_sale_price
            FROM `tabSales Register`
            WHERE organization = %(organization)s AND posting_date <= %(on_date)s AND qty > {EPS_QTY}
            ORDER BY item, posting_date DESC, posting_time DESC
        ),
        list_price AS (
            SELECT DISTINCT ON (ip.item)
                ip.item,
                ip.price AS list_price
            FROM `tabItem Price` ip
            JOIN `tabPrice Type` pt ON pt.name = ip.price_type
            WHERE coalesce(pt.for_sale, 0) = 1 AND ip.period <= %(on_date)s
            ORDER BY ip.item, ip.period DESC
        ),
        aged AS (
            SELECT
                sb.warehouse,
                coalesce(bu.title, sb.warehouse) AS warehouse_name,
                sb.item,
                coalesce(it.item_name, sb.item) AS item_name,
                sb.qty,
                sb.amount,
                sb.amount / nullif(sb.qty, 0) AS unit_cost,
                coalesce(ls.last_sale_date, sb.last_out_date) AS last_sale_date,
                sb.last_receipt_date,
                (%(on_date)s::date - coalesce(ls.last_sale_date, sb.last_out_date, sb.last_receipt_date))::integer AS days_since_sale,
                lp.list_price,
                ls.last_sale_price
            FROM stock_bal sb
            LEFT JOIN `tabItem` it ON it.name = sb.item
            LEFT JOIN `tabBusiness Unit` bu ON bu.name = sb.warehouse
            LEFT JOIN last_sale ls ON ls.item = sb.item
            LEFT JOIN list_price lp ON lp.item = sb.item
        )
        SELECT * FROM aged
        WHERE days_since_sale >= %(min_days)s
        ORDER BY amount DESC, days_since_sale DESC
        """,
        {"organization": organization, "on_date": on_date, "warehouse": warehouse, "min_days": min_days},
        as_dict=True,
    )

    buckets = {"90_180": {"items": 0, "amount": 0.0}, "181_365": {"items": 0, "amount": 0.0}, "over_365": {"items": 0, "amount": 0.0}}
    total_frozen = 0.0
    problems = []
    for r in all_rows:
        amt = flt(r.amount, 2)
        qty = flt(r.qty, 3)
        unit_cost = flt(r.unit_cost, 2)
        days = int(r.days_since_sale or 0)
        total_frozen += amt
        bkey = "over_365" if days > 365 else "181_365" if days > 180 else "90_180"
        buckets[bkey]["items"] += 1
        buckets[bkey]["amount"] = flt(buckets[bkey]["amount"] + amt, 2)

        sale_price = r.list_price if r.list_price is not None else r.last_sale_price
        price_source = "price_list" if r.list_price is not None else ("last_sale" if r.last_sale_price is not None else None)
        sale_price = flt(sale_price, 2) if sale_price is not None else None
        max_disc = flt((sale_price - unit_cost) / sale_price * 100, 1) if sale_price and sale_price > 0 else None

        r.update(
            qty=qty,
            amount=amt,
            unit_cost=unit_cost,
            sale_price=sale_price,
            price_source=price_source,
            max_break_even_discount_pct=max_disc,
            last_sale_date=str(r.last_sale_date) if r.last_sale_date else None,
            last_receipt_date=str(r.last_receipt_date) if r.last_receipt_date else None,
            _link=link_of("Item", r.item),
        )
        r.pop("list_price", None)
        r.pop("last_sale_price", None)
        if amt >= EPS_AMOUNT:
            disc_note = _(", макс. знижка без збитку {0}%").format(max_disc) if max_disc is not None else ""
            problems.append(
                _problem(
                    "warning",
                    _("{0} («{1}»): {2} дн. без продажу, залишок {3}, заморожено {4} грн{5}").format(
                        r.item_name, r.warehouse_name, days, qty, amt, disc_note
                    ),
                    "Item",
                    r.item,
                )
            )

    problems, counts = _cut(problems)
    total_frozen = flt(total_frozen, 2)
    return {
        "organization": organization,
        "on_date": str(on_date),
        "min_days": min_days,
        "checked": [_("неліквідні запаси без продажів {0}+ днів, заморожені кошти, націнка для знижки").format(min_days)],
        "summary": (
            _("Знайдено {0} неліквідних позицій на суму {1} грн").format(len(all_rows), total_frozen)
            if all_rows
            else _("Неліквідних товарів понад {0} днів не знайдено").format(min_days)
        ),
        "totals": {"items": len(all_rows), "frozen_amount": total_frozen, "buckets": buckets},
        "rows": all_rows[:limit],
        "problems": problems,
    }


# ------------------------------------------------------------------ settlements


SETTLEMENTS = {"customer": "Customer Settlements", "supplier": "Supplier Settlements"}


def counterparty_balances(kind="customer", counterparty=None, on_date=None, organization=None, limit=20):
    """Debts and advances by counterparties: for customers a debt is what they owe us, for suppliers what we owe."""
    doctype = SETTLEMENTS.get(kind) or frappe.throw(_("Невідомий вид розрахунків"))
    _need_read(doctype)
    organization = _organization(organization)
    on_date = getdate(on_date or today())
    conditions = ["s.organization = %(organization)s", "s.posting_date <= %(on_date)s"]
    values = {"organization": organization, "on_date": on_date}
    if counterparty:
        conditions.append("(s.counterparty = %(cp)s or c.counterparty_name ilike %(like)s)")
        values.update(cp=counterparty, like=f"%{counterparty}%")
    rows = frappe.db.sql(
        f"""select s.counterparty, c.counterparty_name,
            sum(case when s.settlement_type = 'debt' then s.amount else 0 end) as debt,
            sum(case when s.settlement_type = 'advance' then s.amount else 0 end) as advance
        from `tab{doctype}` s left join `tabCounterparty` c on c.name = s.counterparty
        where {' and '.join(conditions)}
        group by s.counterparty, c.counterparty_name
        having abs(sum(case when s.settlement_type = 'debt' then s.amount else 0 end)) >= {EPS_AMOUNT}
            or abs(sum(case when s.settlement_type = 'advance' then s.amount else 0 end)) >= {EPS_AMOUNT}
        order by sum(case when s.settlement_type = 'debt' then s.amount else 0 end)
            - sum(case when s.settlement_type = 'advance' then s.amount else 0 end) desc
        limit {max(1, min(int(limit or 20), 100))}""",
        values,
        as_dict=True,
    )
    for r in rows:
        r["debt"], r["advance"] = flt(r.debt, 2), flt(r.advance, 2)
        # what is really owed: a debt and an advance of one counterparty that are not offset yet cancel each other
        r["net_debt"] = flt(r.debt - r.advance, 2)
        r["_link"] = link_of("Counterparty", r.counterparty)
    meaning = (
        "net_debt = what the customer really owes us (debt minus the advance not offset yet; below zero: we owe the customer); "
        "rank and judge by net_debt, mention debt and advance only to explain that an offset is missing"
        if kind == "customer"
        else "net_debt = what we really owe the supplier (debt minus our advance not offset yet; below zero: the supplier owes us); "
        "rank and judge by net_debt"
    )
    return {"organization": organization, "on_date": str(on_date), "kind": kind, "meaning": meaning, "rows": rows}


def check_settlements(organization=None, on_date=None):
    """Debts and advances of one counterparty not offset; negative debts and advances."""
    organization = _organization(organization)
    on_date = getdate(on_date or today())
    problems, checked = [], []
    for kind, doctype in SETTLEMENTS.items():
        if not frappe.has_permission(doctype, "read"):
            continue
        who = _("покупець") if kind == "customer" else _("постачальник")
        checked.append(_("розрахунки: {0}").format(_(doctype)))
        rows = counterparty_balances(kind, on_date=on_date, organization=organization, limit=100)["rows"]
        for r in rows:
            name = r.counterparty_name or r.counterparty
            if r.debt >= EPS_AMOUNT and r.advance >= EPS_AMOUNT:
                problems.append(
                    _problem(
                        "warning",
                        _("{0} «{1}»: одночасно борг {2} і аванс {3} — зробіть залік авансу").format(who, name, r.debt, r.advance),
                        "Counterparty",
                        r.counterparty,
                        name,
                    )
                )
            if r.debt <= -EPS_AMOUNT:
                problems.append(_problem("error", _("{0} «{1}»: від'ємний борг {2}").format(who, name, r.debt), "Counterparty", r.counterparty, name))
            if r.advance <= -EPS_AMOUNT:
                problems.append(_problem("error", _("{0} «{1}»: від'ємний аванс {2}").format(who, name, r.advance), "Counterparty", r.counterparty, name))
    if not checked:
        raise frappe.PermissionError(_("Немає права читати розрахунки з контрагентами"))
    problems, counts = _cut(problems)
    return {
        "organization": organization,
        "on_date": str(on_date),
        "checked": checked,
        "summary": _summary(counts, _("Розрахунки в порядку: проблем не знайдено")),
        "problems": problems,
    }


# ------------------------------------------------------------------ accounting


def check_accounting(organization=None, date_from=None, date_to=None, groups=None):
    """The report «Експрес-перевірка ведення обліку» for a period (the current month by default)."""
    from beeone_app.ledger import express_check
    from beeone_app.ledger.report.accounting_express_check import accounting_express_check as report

    report.check_access()
    organization = _organization(organization)
    day = getdate(date_to or today())
    date_from = getdate(date_from or get_first_day(day))
    date_to = getdate(date_to or get_last_day(day))
    groups = [g for g in (groups or express_check.GROUPS) if g in express_check.GROUPS] or list(express_check.GROUPS)
    severity = {express_check.SEVERITY_ERROR: "error", express_check.SEVERITY_WARNING: "warning"}
    problems = [
        _problem(severity.get(p["severity"], "warning"), f"{_(p['group'])}: {p.get('message') or _(p['code'])}", p.get("document_type"), p.get("document"))
        for p in express_check.run_checks(organization, date_from, date_to, set(groups))
    ]
    problems, counts = _cut(problems)
    return {
        "organization": organization,
        "period": f"{date_from} — {date_to}",
        "checked": [_(g) for g in groups],
        "summary": _summary(counts, _("Помилок ведення обліку не знайдено")),
        "problems": problems,
        "report": "Accounting Express Check",
    }


# ------------------------------------------------------------------ the list for the hook


def _schema(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required)}


ORG = {"type": "string", "description": "Organization code or name; empty = the user's main organization"}
DATE = {"type": "string", "description": "YYYY-MM-DD; empty = today"}


def tools():
    """The tools of the accounting; in the simple mode «ФОП» its checks are not offered as buttons of the assistant (T-3117):
    a sole proprietor on the single tax keeps no stock accounting and no ledger of the extended mode (docs/фоп/режим-фоп.md §4).
    The model may still call them by name."""
    from beeone_app.company.fop_mode import is_fop_mode

    out = _tools()
    if is_fop_mode():
        for tool in out:
            if tool.get("check"):
                tool["check"] = {**tool["check"], "listed": False}
    return out


def _tools():
    return [
        {
            "name": "check_stock",
            "description": "Check the stock balances: negative balances, cost without quantity, negative cost, accounting vs warehouse balances, the stock register vs the stock accounts 20/22/26/28, unposted stock documents.",
            "parameters": _schema({"organization": ORG, "on_date": DATE, "warehouse": {"type": "string", "description": "Warehouse code or name; empty = all"}}),
            "fn": check_stock,
            "data": True,
            "check": {"label": _("Перевірка товарних залишків"), "words": "залишки товари склад запаси мінус від'ємні собівартість", "hint": _("Від'ємні залишки, вартість без кількості, розбіжності з бухобліком, непроведені документи")},
        },
        {
            "name": "check_settlements",
            "description": "Check settlements with customers and suppliers: debts and advances of one counterparty not offset, negative debts or advances.",
            "parameters": _schema({"organization": ORG, "on_date": DATE}),
            "fn": check_settlements,
            "data": True,
            "check": {"label": _("Перевірка розрахунків з контрагентами"), "words": "розрахунки борги аванси покупці постачальники дебіторка кредиторка залік", "hint": _("Незакриті аванси, від'ємні борги")},
        },
        {
            "name": "check_accounting",
            "description": "Run the accounting express check for a period: unposted documents, documents without entries, red balances, VAT, settlements, month closing, depreciation, provisions, cash limit.",
            "parameters": _schema(
                {
                    "organization": ORG,
                    "date_from": DATE,
                    "date_to": DATE,
                    "groups": {"type": "array", "items": {"type": "string", "enum": ["Документи", "Сальдо", "ПДВ", "Розрахунки", "Закриття", "Майно", "Резерви", "Гроші"]}},
                }
            ),
            "fn": check_accounting,
            "data": True,
            "check": {"label": _("Експрес-перевірка ведення обліку"), "words": "облік бухоблік перевірка помилки проводки закриття місяця пдв амортизація каса", "hint": _("Бухгалтерські помилки поточного місяця")},
        },
        {
            "name": "stock_balance",
            "description": "Quantity and cost of goods on the warehouses (by item and warehouse), largest cost first.",
            "parameters": _schema(
                {
                    "item": {"type": "string", "description": "What the user calls the item: its code as typed (with or without the leading zeros), article, barcode or a part of the name"},
                    "warehouse": {"type": "string", "description": "Warehouse code or part of its name"},
                    "on_date": DATE,
                    "organization": ORG,
                    "limit": {"type": "integer"},
                }
            ),
            "fn": stock_balance,
            "data": True,
            "label": _("Прочитав залишки товарів"),
        },
        {
            "name": "stock_movements",
            "description": "The movements of ONE item by warehouse with the running balance: the first document after which the balance became negative (how much it took, how much there was), the last movements, links. Use it for «why is the balance negative / where did the stock go».",
            "parameters": _schema(
                {
                    "item": {"type": "string", "description": "What the user calls the item: its code as typed (with or without the leading zeros), article, barcode or a part of the name"},
                    "warehouse": {"type": "string", "description": "Warehouse id, optional"},
                    "organization": ORG,
                    "on_date": DATE,
                },
                required=("item",),
            ),
            "fn": stock_movements,
            "data": True,
            "label": _("Переглянув рух товару"),
        },
        {
            "name": "slow_moving_stock",
            "description": "Slow-moving / dead stock lying without sales for at least min_days (default 90): frozen cost total and by age buckets, unit cost, sale price and max break-even discount %, largest frozen amount first.",
            "parameters": _schema(
                {
                    "organization": ORG,
                    "warehouse": {"type": "string", "description": "Warehouse code or name; empty = all"},
                    "min_days": {"type": "integer", "description": "Minimum days without sales (default 90)"},
                    "on_date": DATE,
                    "limit": {"type": "integer", "description": "Max rows returned (default 25, max 50)"},
                }
            ),
            "fn": slow_moving_stock,
            "data": True,
            "check": {"label": _("Неліквідні запаси (90+ днів)"), "words": "неліквіди неліквідні лежать 90 днів оборотність заморожені кошти знижки розпродаж", "hint": _("Товари без продажів понад 90 днів, заморожені кошти й запас для знижки")},
        },
        {
            "name": "counterparty_balances",
            "description": "What customers really owe us (kind=customer) or what we owe suppliers (kind=supplier): net_debt = debt minus the advance not offset yet, largest first; also the debt and the advance apart.",
            "parameters": _schema(
                {
                    "kind": {"type": "string", "enum": ["customer", "supplier"]},
                    "counterparty": {"type": "string", "description": "Code or part of the name"},
                    "on_date": DATE,
                    "organization": ORG,
                    "limit": {"type": "integer"},
                },
                ["kind"],
            ),
            "fn": counterparty_balances,
            "data": True,
            "label": _("Прочитав борги контрагентів"),
        },
    ]
