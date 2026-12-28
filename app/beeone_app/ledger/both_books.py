# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The same balances in the management and in the accounting books side by side: the common part of the reports
«Залишки товарів: упр. і бух.» and «Взаєморозрахунки: упр. і бух.» (docs/бухоблік/звіт-упр-і-бух.md).

The management side is the balance of the registers, the accounting side the balance of «Ledger Entry»; both are read
for the end of the same day, for the organizations the user may read.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate, today

LEDGER = "Ledger Entry"
EPS = 0.005
QTY_EPS = 0.0005
MAX_DOCUMENTS = 500


def check_rights(*registers):
    """Both sides must be readable: a side silently left out would look like a difference."""
    closed = [_(r) for r in (*registers, LEDGER) if not frappe.has_permission(r, "read")]
    if closed:
        frappe.throw(_("Щоб порівняти управлінський і бухгалтерський облік, потрібне право читання: {0}").format(", ".join(closed)),
                     frappe.PermissionError)


def organizations(chosen=None):
    """The organizations the user is not restricted from (User Permission). The accountant reads the ledger without a
    right to the catalog of the organizations, so the catalog right is not asked for."""
    from beeone_app.inventory.report.stock_balance_report.stock_balance_report import _user_permitted

    allowed = _user_permitted("Organization")
    names = [n for n in frappe.get_all("Organization", pluck="name", limit_page_length=0) if allowed is None or n in allowed]
    if chosen and chosen not in names:
        frappe.throw(_("Організація недоступна"), frappe.PermissionError)
    return [chosen] if chosen else names


def subtree(doctype, name, parent_field):
    """The elements under a group (at any depth), or the element itself; None without a selection."""
    if not name:
        return None
    if not frappe.db.get_value(doctype, name, "is_group"):
        return {name}
    children = {}
    for child, parent, is_group in frappe.get_all(doctype, fields=["name", parent_field, "is_group"], as_list=True, limit_page_length=0):
        children.setdefault(parent, []).append((child, is_group))
    found, queue, seen = set(), [name], set()
    while queue:
        group = queue.pop()
        if group in seen:
            continue
        seen.add(group)
        for child, is_group in children.get(group, ()):
            queue.append(child) if is_group else found.add(child)
    return found


def day(filters):
    return getdate(filters.get("date") or today())


def titles(doctype, names, field):
    names = [n for n in set(names) if n]
    return dict(frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", field], as_list=True)) if names else {}


def add(target, key, field, value):
    row = target.setdefault(key, {})
    row[field] = row.get(field, 0.0) + flt(value)


def with_subaccounts(accounts):
    """The accounts and everything under them: the balance rolls the subaccounts up, the entries stand on them."""
    children = {}
    for name, parent in frappe.get_all("Ledger Account", fields=["name", "parent_account"], as_list=True, limit_page_length=0):
        children.setdefault(parent, []).append(name)
    found, queue = set(), list(accounts)
    while queue:
        account = queue.pop()
        if account not in found:
            found.add(account)
            queue.extend(children.get(account, ()))
    return found


def ledger_documents(accounts, subconto, orgs, date):
    """{(registrar_type, registrar): {"date", "qty", "amount"}} of the entries of the accounts with the first subconto:
    debit minus credit, as in the balance."""
    from frappe.beeone.registers.rights import query_conditions

    rights = query_conditions(LEDGER)
    where = f" and ({rights})" if rights else ""
    out = {}
    if not accounts or not orgs:
        return out
    for side, sign in (("dr", 1), ("cr", -1)):
        for r in frappe.db.sql(
            f"""select registrar_type, registrar, min(posting_date) as day, sum(amount) as amount, sum(qty_{side}) as qty
                from `tabLedger Entry`
                where account_{side} in %(accounts)s and subconto_{side}_1 = %(subconto)s
                    and organization in %(orgs)s and posting_date <= %(date)s{where}
                group by registrar_type, registrar""",
            {"accounts": tuple(with_subaccounts(accounts)), "subconto": subconto, "orgs": tuple(orgs), "date": date},
            as_dict=True,
        ):
            key = (r.registrar_type, r.registrar)
            add(out, key, "amount", sign * flt(r.amount))
            add(out, key, "qty", sign * flt(r.qty))
            out[key]["date"] = min(filter(None, (out[key].get("date"), r.day)))
    return out


def register_documents(register, dimension, value, orgs, date, resources, signs=None):
    """The same of a management register: the sum of the movements of every document."""
    out = {}
    for r in frappe.get_list(
        register,
        filters={dimension: value, "organization": ["in", orgs], "posting_date": ["<=", date]},
        fields=["registrar_type", "registrar", *(["settlement_type"] if signs else []), {"MIN": "posting_date", "as": "day"},
                *[{"SUM": f, "as": f} for f in resources]],
        group_by="registrar_type, registrar" + (", settlement_type" if signs else ""),
        order_by="",
        limit_page_length=0,
    ):
        key = (r.registrar_type, r.registrar)
        for field in resources:
            add(out, key, field, (signs[r.settlement_type] if signs else 1) * flt(r[field]))
        out[key]["date"] = min(filter(None, (out[key].get("date"), r.day)))
    return out


def documents(management, ledger, resources):
    """The documents whose figures differ in the two books, the biggest differences first."""
    rows = []
    for key in set(management) | set(ledger):
        m, a = management.get(key), ledger.get(key)
        row = {"doctype": key[0], "name": key[1], "title": _(key[0]) if key[0] else "", "date": (m or a)["date"],
               "only": "ledger" if m is None else "management" if a is None else ""}
        differs = False
        for field in resources:
            eps = QTY_EPS if field == "qty" else EPS
            row[f"m_{field}"] = flt((m or {}).get(field), 3 if field == "qty" else 2)
            row[f"a_{field}"] = flt((a or {}).get(field), 3 if field == "qty" else 2)
            row[f"d_{field}"] = flt(row[f"m_{field}"] - row[f"a_{field}"], 3 if field == "qty" else 2)
            differs = differs or abs(row[f"d_{field}"]) > eps
        if differs:
            rows.append(row)
    rows.sort(key=lambda r: (*(-abs(r[f"d_{field}"]) for field in resources), str(r["date"]), r["name"] or ""))
    return {"rows": rows[:MAX_DOCUMENTS], "count": len(rows)}


def card(label, value, bad=False, datatype="Currency"):
    return {"label": label, "value": value, "datatype": datatype, "indicator": "Red" if bad else "Blue"}
