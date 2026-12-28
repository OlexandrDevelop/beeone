# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Залишки товарів: упр. і бух.» — the balance of every item in the register «Запаси» and on the stock accounts, side by
side, with the difference (docs/бухоблік/звіт-упр-і-бух.md)."""

import frappe
from frappe import _
from frappe.utils import cint, flt

from beeone_app.ledger import both_books as bb

STOCK = "Stock"
# the assets in use (1122, 1322) and the goods given on commission (283) are not in the register «Запаси»
PREFIXES = ("20", "22", "26", "28")
NOT_STOCK = ("283",)
FIELDS = ("m_qty", "a_qty", "d_qty", "m_amount", "a_amount", "d_amount")


def stock_accounts():
    from beeone_app.products.page.item_catalog.item_catalog import item_accounts

    return [a for a in item_accounts() if a.startswith(PREFIXES) and not a.startswith(NOT_STOCK)]


def _show_cost():
    from beeone_app.inventory.report.stock_balance_report.stock_balance_report import has_cost_right

    return has_cost_right()


def get_columns(filters):
    money = {"fieldtype": "Currency", "width": 130, "precision": 2}
    qty = {"fieldtype": "Float", "width": 115, "precision": 3}
    columns = [
        {"fieldname": "title", "label": _("Номенклатура"), "fieldtype": "Data", "width": 320},
        {"fieldname": "uom", "label": _("Од."), "fieldtype": "Data", "width": 70},
        {"fieldname": "m_qty", "label": _("Кількість, упр."), **qty},
        {"fieldname": "a_qty", "label": _("Кількість, бух."), **qty},
        {"fieldname": "d_qty", "label": _("Різниця, кількість"), **qty},
        {"fieldname": "m_amount", "label": _("Сума, упр."), **money},
        {"fieldname": "a_amount", "label": _("Сума, бух."), **money},
        {"fieldname": "d_amount", "label": _("Різниця, сума"), **money},
    ]
    if not _show_cost():  # the cost of the management books needs its right; the accounting sum is the ledger's
        columns = [c for c in columns if c["fieldname"] not in ("m_amount", "d_amount")]
    return columns


def _balances(items, orgs, date):
    """({item: {"m_qty", …}}, {item: {account: {"a_qty", "a_amount"}}})."""
    from frappe.beeone.registers import query

    from beeone_app.ledger import queries

    figures, accounts = {}, {}
    filters = {"organization": orgs}
    if items is not None and len(items) <= 200:
        filters["item"] = sorted(items)
    for r in query.balance(STOCK, at=date, filters=filters, group_by=["item"], resources=["qty", "amount"]):
        if items is None or r["item"] in items:
            bb.add(figures, r["item"], "m_qty", r["qty"])
            bb.add(figures, r["item"], "m_amount", r["amount"])
    chosen = stock_accounts()
    for org in orgs if chosen else ():
        for r in queries.balance(org, chosen, date, levels=(1,)):
            item = (tuple(r["levels"]) + (None,))[0]
            if items is not None and item not in items:
                continue
            for target, key in ((figures, item or ""), (accounts.setdefault(item or "", {}), r["account"])):
                bb.add(target, key, "a_qty", r["quantity"])
                bb.add(target, key, "a_amount", r["amount"])
    return figures, accounts


def _finish(row):
    for kind, digits in (("qty", 3), ("amount", 2)):
        m, a = flt(row.get(f"m_{kind}"), digits), flt(row.get(f"a_{kind}"), digits)
        row.update({f"m_{kind}": m, f"a_{kind}": a, f"d_{kind}": flt(m - a, digits)})
    row["differs"] = int(abs(row["d_qty"]) > bb.QTY_EPS or abs(row["d_amount"]) > bb.EPS)
    return row


def execute(filters=None):
    filters = frappe._dict(filters or {})
    bb.check_rights(STOCK)
    orgs, date = bb.organizations(filters.organization), bb.day(filters)
    if not orgs:
        return get_columns(filters), []
    figures, accounts = _balances(bb.subtree("Item", filters.item, "parent_item"), orgs, date)
    known = {
        i.name: i for i in frappe.get_all("Item", filters={"name": ["in", list(figures) or [""]]},
                                          fields=["name", "item_name", "stock_uom", "parent_item", "item_code"], limit_page_length=0)
    }
    cost = _show_cost()
    rows, differ, total = [], 0, {"title": _("Разом"), "is_total": 1, "bold": 1, "indent": 0}
    for name, values in figures.items():
        item = known.get(name)
        row = _finish({"item": name, "title": item.item_name if item else (name or _("Без номенклатури")),
                       "uom": item.stock_uom if item else "", "group": item.parent_item if item else None, "indent": 0, **values})
        if not any(row[f] for f in FIELDS):
            continue
        if not cost:
            row["differs"] = int(abs(row["d_qty"]) > bb.QTY_EPS)
        differ += row["differs"]
        for field in FIELDS:
            total[field] = flt(total.get(field, 0) + row[field], 3)
        if row["differs"] or not cint(filters.only_diff):
            rows.append(row)
    rows.sort(key=lambda r: ((r["title"] or "").casefold(), r["item"]))
    if cint(filters.by_group):
        rows = _grouped(rows)
    if cint(filters.by_account):
        rows = [x for row in rows for x in (row, *_account_rows(row, accounts))]
    if rows:
        rows.append(total)
    if not cost:
        for row in rows:
            row.pop("m_amount", None), row.pop("d_amount", None)
    summary = [
        bb.card(_("Товарів з різницею"), differ, differ > 0, "Int"),
        bb.card(_("Сума, бух."), flt(total.get("a_amount"), 2)),
    ]
    if cost:
        summary[1:1] = [bb.card(_("Сума, упр."), flt(total.get("m_amount"), 2))]
        summary.append(bb.card(_("Різниця, сума"), flt(total.get("d_amount"), 2), abs(total.get("d_amount") or 0) > bb.EPS))
    return get_columns(filters), rows, None, None, summary


def _grouped(rows):
    names = bb.titles("Item", [r["group"] for r in rows], "item_name")
    groups = {}
    for row in rows:
        groups.setdefault(row["group"] or "", []).append(row)
    out = []
    for key in sorted(groups, key=lambda k: (k == "", (names.get(k) or k).casefold())):
        head = {"title": names.get(key) or key or _("Без групи"), "is_group": 1, "bold": 1, "indent": 0}
        for field in FIELDS:
            head[field] = flt(sum(r[field] for r in groups[key]), 3 if field.endswith("qty") else 2)
        out.append(head)
        out.extend({**r, "indent": 1} for r in groups[key])
    return out


def _account_rows(row, accounts):
    if row.get("is_group"):
        return
    for account, values in sorted(accounts.get(row["item"], {}).items()):
        qty, amount = flt(values["a_qty"], 3), flt(values["a_amount"], 2)
        if qty or amount:
            yield {"title": _("рахунок {0}").format(account), "account": account, "indent": row["indent"] + 1, "a_qty": qty, "a_amount": amount}


@frappe.whitelist()
def get_documents(item, date=None, organization=None):
    """The documents that make the difference of the item."""
    bb.check_rights(STOCK)
    filters = frappe._dict(date=date)
    orgs, on = bb.organizations(organization), bb.day(filters)
    resources = ("qty", "amount") if _show_cost() else ("qty",)
    return bb.documents(
        bb.register_documents(STOCK, "item", item, orgs, on, resources),
        bb.ledger_documents(stock_accounts(), item, orgs, on), resources,
    )
