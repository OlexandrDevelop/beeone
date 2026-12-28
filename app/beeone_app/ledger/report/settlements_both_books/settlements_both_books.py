# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Взаєморозрахунки: упр. і бух.» — the settlements with every counterparty in the registers «Розрахунки з покупцями» /
«Розрахунки з постачальниками» and on the settlement accounts, side by side, with the difference
(docs/бухоблік/звіт-упр-і-бух.md)."""

import frappe
from frappe import _
from frappe.utils import cint, flt

from beeone_app.ledger import both_books as bb

CUSTOMERS, SUPPLIERS = "Customer Settlements", "Supplier Settlements"
# what a balance of the register means for us: + they owe us, − we owe them
SIGNS = {CUSTOMERS: {"debt": 1, "advance": -1}, SUPPLIERS: {"debt": -1, "advance": 1}}
FIELDS = ("m_dr", "m_cr", "m_balance", "a_dr", "a_cr", "a_balance", "difference")


def get_columns(filters=None):
    money = {"fieldtype": "Currency", "width": 130, "precision": 2}
    return [
        {"fieldname": "title", "label": _("Контрагент"), "fieldtype": "Data", "width": 320},
        {"fieldname": "m_dr", "label": _("Винні нам, упр."), **money},
        {"fieldname": "m_cr", "label": _("Ми винні, упр."), **money},
        {"fieldname": "m_balance", "label": _("Сальдо, упр."), **money},
        {"fieldname": "a_dr", "label": _("Винні нам, бух. (Дт)"), **money},
        {"fieldname": "a_cr", "label": _("Ми винні, бух. (Кт)"), **money},
        {"fieldname": "a_balance", "label": _("Сальдо, бух."), **money},
        {"fieldname": "difference", "label": _("Різниця"), **money},
    ]


def _split(row, side, amount):
    """An amount of one contract goes to «owe us» or to «we owe» by its sign."""
    amount = flt(amount, 2)
    row[f"{side}_dr"] = row.get(f"{side}_dr", 0.0) + max(amount, 0)
    row[f"{side}_cr"] = row.get(f"{side}_cr", 0.0) + max(-amount, 0)


def _balances(parties, orgs, date):
    """{(counterparty, contract): {"m_dr", …}} and {(counterparty, contract): {account: amount}}."""
    from frappe.beeone.registers import query

    from beeone_app.counterparties.page.counterparty_catalog.counterparty_catalog import settlement_accounts
    from beeone_app.ledger import queries

    figures, accounts = {}, {}
    filters = {"organization": orgs}
    if parties is not None and len(parties) <= 200:
        filters["counterparty"] = sorted(parties)
    for register, signs in SIGNS.items():
        net = {}
        for r in query.balance(register, at=date, filters=filters, resources=["amount"],
                               group_by=["organization", "counterparty", "contract", "settlement_type"]):
            if parties is None or r["counterparty"] in parties:
                key = (r["organization"], r["counterparty"] or "", r["contract"] or "")
                net[key] = net.get(key, 0.0) + signs["debt" if r["settlement_type"] == "debt" else "advance"] * flt(r["amount"])
        for (_org, party, contract), amount in net.items():
            _split(figures.setdefault((party, contract), {}), "m", amount)
    chosen = settlement_accounts()
    for org in orgs if chosen else ():
        for r in queries.balance(org, chosen, date, levels=(1, 2)):
            party, contract = (tuple(r["levels"]) + (None, None))[:2]
            if parties is not None and party not in parties:
                continue
            key = (party or "", contract or "")
            _split(figures.setdefault(key, {}), "a", r["amount"])
            by_account = accounts.setdefault(key, {})
            by_account[r["account"]] = by_account.get(r["account"], 0.0) + flt(r["amount"])
    return figures, accounts


def _finish(row):
    for side in ("m", "a"):
        for part in ("dr", "cr"):
            row[f"{side}_{part}"] = flt(row.get(f"{side}_{part}"), 2)
        row[f"{side}_balance"] = flt(row[f"{side}_dr"] - row[f"{side}_cr"], 2)
    row["difference"] = flt(row["m_balance"] - row["a_balance"], 2)
    row["differs"] = int(abs(row["difference"]) > bb.EPS)
    return row


def execute(filters=None):
    filters = frappe._dict(filters or {})
    bb.check_rights(CUSTOMERS, SUPPLIERS)
    orgs, date = bb.organizations(filters.organization), bb.day(filters)
    if not orgs:
        return get_columns(), []
    figures, accounts = _balances(bb.subtree("Counterparty", filters.counterparty, "parent_counterparty"), orgs, date)
    names = bb.titles("Counterparty", [k[0] for k in figures], "counterparty_name")
    contracts = bb.titles("Counterparty Contract", [k[1] for k in figures], "contract_name")
    parties = {}
    for (party, contract), values in figures.items():
        parties.setdefault(party, []).append((contract, values))
    rows, differ, total = [], 0, {"title": _("Разом"), "is_total": 1, "bold": 1, "indent": 0}
    for party in sorted(parties, key=lambda p: (p == "", (names.get(p) or p).casefold(), p)):
        row = {"counterparty": party, "title": names.get(party) or party or _("Без контрагента"), "indent": 0}
        for _contract, values in parties[party]:
            for key, value in values.items():
                row[key] = row.get(key, 0.0) + value
        _finish(row)
        if not any(row[f] for f in FIELDS):
            continue
        differ += row["differs"]
        for field in FIELDS:
            total[field] = flt(total.get(field, 0) + row[field], 2)
        if cint(filters.only_diff) and not row["differs"]:
            continue
        rows.append(row)
        rows.extend(_details(party, parties[party], accounts, contracts, filters))
    if rows:
        rows.append(total)
    summary = [
        bb.card(_("Контрагентів з різницею"), differ, differ > 0, "Int"),
        bb.card(_("Сальдо, упр."), flt(total.get("m_balance"), 2)),
        bb.card(_("Сальдо, бух."), flt(total.get("a_balance"), 2)),
        bb.card(_("Різниця"), flt(total.get("difference"), 2), abs(total.get("difference") or 0) > bb.EPS),
    ]
    return get_columns(), rows, None, None, summary


def _details(party, entries, accounts, contracts, filters):
    """The contracts of the counterparty and / or the accounts under them."""
    by_contract, by_account = cint(filters.by_contract), cint(filters.by_account)
    if by_contract:
        for contract, values in sorted(entries, key=lambda e: (contracts.get(e[0]) or e[0] or "яяя").casefold()):
            row = _finish({"contract": contract, "title": contracts.get(contract) or contract or _("Без договору"), "indent": 1, **values})
            if any(row[f] for f in FIELDS):
                yield row
                if by_account:
                    yield from _account_rows(accounts.get((party, contract), {}), 2)
    elif by_account:
        merged = {}
        for contract, _values in entries:
            for account, amount in accounts.get((party, contract), {}).items():
                merged[account] = merged.get(account, 0.0) + amount
        yield from _account_rows(merged, 1)


def _account_rows(values, indent):
    for account, amount in sorted(values.items()):
        amount = flt(amount, 2)
        if amount:
            yield {"title": _("рахунок {0}").format(account), "account": account, "indent": indent,
                   "a_dr": max(amount, 0), "a_cr": max(-amount, 0), "a_balance": amount}


@frappe.whitelist()
def get_documents(counterparty, date=None, organization=None):
    """The documents that make the difference of the counterparty."""
    from beeone_app.counterparties.page.counterparty_catalog.counterparty_catalog import settlement_accounts

    bb.check_rights(CUSTOMERS, SUPPLIERS)
    orgs, on = bb.organizations(organization), bb.day(frappe._dict(date=date))
    management = {}
    for register, signs in SIGNS.items():
        for key, values in bb.register_documents(register, "counterparty", counterparty, orgs, on, ("amount",), signs).items():
            bb.add(management, key, "amount", values["amount"])
            management[key]["date"] = values["date"]
    return bb.documents(management, bb.ledger_documents(settlement_accounts(), counterparty, orgs, on), ("amount",))
