# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Ledger Operation: behaviour of the header — date, organization, operation content, responsible, author (BUH-100).

Source: docs/бухоблік/операція-бухгалтерська.md (Нумерація і дата; Поведінка полів › Шапка).
Rows of «Проводки»: №, Рахунок Дт/Кт (BUH-101); subconto BUH-102, amounts BUH-103; checks at posting are BUH-104.
"""

import frappe
from frappe.utils import formatdate, getdate

from hivefirm.core.choice import choice
from hivefirm.core.forms import on_change, on_copy, on_create, totals

DOCTYPE = "Ledger Operation"
TABLE = "entries"
ACCOUNT = "Ledger Account"
OFF_BALANCE_CONFLICT = "Балансовий і забалансовий рахунки не можна поєднувати в одній проводці"
RECENT_LIMIT = 20
MAX_SUBCONTO = 3
SIDES = ("dr", "cr")
# subconto of these kinds belong to an organization (cash boxes, bank accounts, contracts)
ORGANIZATION_SUBCONTO = ("Counterparty Contract", "Bank Account", "Cash Box", "POS Register")


def _get(doc, key):
    return doc.get(key) if hasattr(doc, "get") else getattr(doc, key, None)


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        doc.set(key, value)


def _rows(doc):
    return list(_get(doc, "entries") or [])


def _date(doc):
    return str(_get(doc, "posting_date") or frappe.utils.today())[:10]


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def current_employee():
    """Not dismissed employee of the current user, or None."""
    return frappe.db.get_value("Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name")


def default_organization():
    """The main organization of the user, otherwise the only organization of the base."""
    organization = _user_default("organization")
    if organization:
        return organization
    found = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2, ignore_permissions=True)
    return found[0] if len(found) == 1 else None


# ---------------------------------------------------------------- on create / on copy


def _reset_header(doc):
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())
    _set(doc, "owner", frappe.session.user)
    _set(doc, "responsible", current_employee())


@on_create(DOCTYPE)
def on_create_header(doc):
    _reset_header(doc)
    _set(doc, "organization", default_organization())


@on_copy(DOCTYPE)
def on_copy_header(doc, source):
    """Date and time, author and responsible are the current ones; organization, content, comment, rows stay."""
    _set(doc, "name", None)
    _reset_header(doc)


# ---------------------------------------------------------------- on change


def _warn(text):
    frappe.msgprint(text, indicator="orange", alert=True)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    organization = _get(doc, "organization")
    if not organization or not _get(doc, "posting_date"):
        return
    from hivefirm.ledger.policy import ledger_enabled_on

    if not ledger_enabled_on(organization, _date(doc)):
        _warn(f"Організація «{organization}» не веде бухоблік на {formatdate(getdate(_date(doc)), 'dd.MM.yyyy')}")


def _foreign_subconto_rows(doc):
    """Rows with the subconto of a cash box, a bank account or a contract."""
    return [row for row in _rows(doc) if _has_organization_subconto(row)]


def _subconto_doctype(row, side, number):
    """DocType of the subconto value: the row's own, otherwise that of its kind."""
    doctype = _get(row, f"subconto_{side}_doctype_{number}")
    kind = _get(row, f"subconto_{side}_kind_{number}")
    if not doctype and kind:
        doctype = frappe.db.get_value("Subconto Kind", kind, "reference_doctype")
    return doctype


def _has_organization_subconto(row):
    return any(
        _get(row, f"subconto_{side}_{number}") and _subconto_doctype(row, side, number) in ORGANIZATION_SUBCONTO
        for side in SIDES
        for number in range(1, MAX_SUBCONTO + 1)
    )


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The number is reassigned at saving; the subconto are kept and only reported."""
    if _foreign_subconto_rows(doc):
        _warn("Перевірте субконто: вони могли належати попередній організації")


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "organization", message="Організація «{значення}» недоступна для вибору")
def organization_choice(doc, row=None):
    from hivefirm.ledger.policy import organizations_with_ledger

    # the RLS of the user is applied to the link query itself; deletion_mark has a permlevel, so the names are listed
    allowed = organizations_with_ledger(_date(doc))
    marked = set(frappe.get_all("Organization", filters={"deletion_mark": 1}, pluck="name", ignore_permissions=True))
    return {"name": ["in", [name for name in allowed if name not in marked] or [""]]}


@choice(DOCTYPE, "responsible", message="Співробітник «{значення}» не підходить для вибору")
def responsible_choice(doc, row=None):
    filters = {"state": ["!=", "dismissed"], "deletion_mark": 0}
    if _get(doc, "organization"):
        filters["organization"] = _get(doc, "organization")
    return filters


# ---------------------------------------------------------------- operation content, visibility


@frappe.whitelist()
def recent_contents():
    """The last 20 different contents of the operations of the current user, the newest first."""
    rows = frappe.get_all(
        DOCTYPE,
        filters={"owner": frappe.session.user, "operation_content": ["is", "set"]},
        fields=["operation_content"],
        order_by="creation desc, name desc",
        limit=RECENT_LIMIT * 5,
    )
    result = []
    for row in rows:
        if row.operation_content not in result:
            result.append(row.operation_content)
        if len(result) == RECENT_LIMIT:
            break
    return result


def organization_count():
    return frappe.db.count("Organization", {"deletion_mark": 0})


def visible_fields(doc) -> set:
    """`organization` is shown when the base has more than one organization."""
    return {"organization"} if organization_count() > 1 else set()


# ---------------------------------------------------------------- «Проводки»: №, accounts (BUH-101)


def renumber(doc):
    for number, row in enumerate(_rows(doc), start=1):
        _set(row, "idx", number)


@on_change(DOCTYPE, TABLE)
def on_rows_change(doc, row=None):
    renumber(doc)


@totals(DOCTYPE)
def renumber_totals(doc):
    renumber(doc)


def account_flags(account):
    """off_balance, quantity_accounting, currency_accounting of the account (zeros for an empty one)."""
    keys = ("off_balance", "quantity_accounting", "currency_accounting")
    values = (frappe.db.get_value(ACCOUNT, account, list(keys), as_dict=True) if account else None) or {}
    return {key: int(values.get(key) or 0) for key in keys}


def account_kinds(account):
    """Subconto kinds of the account in the order of its table, at most three: dicts name, title, doctype, dynamic, allowed."""
    if not account:
        return []
    names = frappe.get_all(
        "Ledger Account Subconto",
        filters={"parent": account, "parenttype": ACCOUNT},
        pluck="subconto_kind",
        order_by="idx asc",
        limit=MAX_SUBCONTO,
        ignore_permissions=True,
    )
    kinds = []
    for name in names:
        kind = frappe.db.get_value(
            "Subconto Kind", name, ["kind_name", "reference_doctype", "is_dynamic", "allowed_doctypes"], as_dict=True
        ) or {}
        allowed = [d.strip() for d in str(kind.get("allowed_doctypes") or "").replace(",", "\n").splitlines() if d.strip()]
        kinds.append(
            {
                "name": name,
                "title": kind.get("kind_name") or name,
                "doctype": kind.get("reference_doctype"),
                "dynamic": bool(kind.get("is_dynamic")),
                "allowed": allowed,
            }
        )
    return kinds


def side_visibility(account):
    """What the form shows for one side: titles of the subconto cells (the other cells are unavailable), flags."""
    kinds = account_kinds(account)
    flags = account_flags(account)
    return {
        "count": len(kinds),
        "titles": [kind["title"] for kind in kinds],
        "kinds": [kind["name"] for kind in kinds],
        "quantity": bool(flags["quantity_accounting"]),
        "currency": bool(flags["currency_accounting"]),
        "off_balance": bool(flags["off_balance"]),
    }


def visibility(row):
    return {side: side_visibility(_get(row, f"account_{side}")) for side in SIDES}


@frappe.whitelist()
def entry_visibility(account_dr=None, account_cr=None):
    """For the form: description of both sides of a row."""
    return {"dr": side_visibility(account_dr), "cr": side_visibility(account_cr)}


def _kind_accepts(kind, doctype):
    if kind["dynamic"]:
        return not kind["allowed"] or doctype in kind["allowed"]
    return doctype == kind["doctype"]


def _reset_side(row, side):
    account = _get(row, f"account_{side}")
    flags = account_flags(account)
    kinds = account_kinds(account)
    for number in range(1, MAX_SUBCONTO + 1):
        kind = kinds[number - 1] if number <= len(kinds) else None
        value = _get(row, f"subconto_{side}_{number}")
        doctype = _subconto_doctype(row, side, number) if value else None
        if kind is None or (value and not _kind_accepts(kind, doctype)):
            _set(row, f"subconto_{side}_{number}", None)
            value = None
            doctype = None
        _set(row, f"subconto_{side}_kind_{number}", kind["name"] if kind else None)
        if kind is None:
            _set(row, f"subconto_{side}_doctype_{number}", None)
        elif not kind["dynamic"]:
            _set(row, f"subconto_{side}_doctype_{number}", kind["doctype"])
        else:
            _set(row, f"subconto_{side}_doctype_{number}", doctype if value else None)
    if not flags["quantity_accounting"]:
        _set(row, f"qty_{side}", 0)
    if not flags["currency_accounting"]:
        _set(row, f"currency_{side}", None)
        _set(row, f"currency_amount_{side}", 0)


def _set_currency(row, side):
    """A currency account takes the currency of the other side when that one is a currency account too."""
    other = "cr" if side == "dr" else "dr"
    if not account_flags(_get(row, f"account_{side}"))["currency_accounting"]:
        return
    if account_flags(_get(row, f"account_{other}"))["currency_accounting"]:
        _set(row, f"currency_{side}", _get(row, f"currency_{other}"))
    else:
        _set(row, f"currency_{side}", None)


def _off_balance_conflict(row, side):
    """The opposite side is cleared when the changed account is off-balance and the opposite one is a balance account."""
    other = "cr" if side == "dr" else "dr"
    mine, theirs = _get(row, f"account_{side}"), _get(row, f"account_{other}")
    if not mine or not theirs:
        return False
    return bool(account_flags(mine)["off_balance"]) and not account_flags(theirs)["off_balance"]


def _on_account_change(row, side):
    if row is None:
        return
    other = "cr" if side == "dr" else "dr"
    if _off_balance_conflict(row, side):
        _set(row, f"account_{other}", None)
        _reset_side(row, other)
        _warn(OFF_BALANCE_CONFLICT)
    _reset_side(row, side)
    _set_currency(row, side)
    flags = getattr(row, "flags", None)
    if flags is not None:
        flags.visibility = visibility(row)


@on_change(DOCTYPE, "entries.account_dr")
def on_account_dr_change(doc, row=None):
    _on_account_change(row, "dr")


@on_change(DOCTYPE, "entries.account_cr")
def on_account_cr_change(doc, row=None):
    _on_account_change(row, "cr")


def _account_filters(doc, row=None):
    # groups are listed by the search but cannot be chosen; marked-for-deletion accounts are not offered
    return {"is_group": 0, "deletion_mark": 0}


for _side in SIDES:
    choice(DOCTYPE, f"entries.account_{_side}", message="Рахунок «{значення}» не підходить для вибору")(_account_filters)
