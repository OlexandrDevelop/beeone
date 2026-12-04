# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Operational and non-operational posting, as in 1C:УНФ (docs/05-платформа.md, «Оперативне проведення»).

- The documents of `OPERATIONAL` move goods or money. One of today is posted at the moment of the posting,
  one of a past date at its own moment, one of a future date is not posted (platform:
  frappe.beeone.registers.posting.prepare_posting, hook `beeone_operational_posting`).
- The balances of goods and money are controlled at the moment of the document and after it: a posting in the
  past, an edit of a posted document and an unposting must not make the balance negative at the moment of the
  document nor at any later moment (`check_in_time`). A posting of today is controlled by the checks of each
  document against the current balance.
"""

import frappe
from frappe import _
from frappe.beeone.registers.meta import movement_registers
from frappe.beeone.registers.posting import document_moment, is_operational
from frappe.beeone.registers.query import lowest_balance_from
from frappe.beeone.registers.totals import dimensions
from frappe.beeone.registers.meta import get_register
from frappe.utils import flt, format_date

OPERATIONAL = (
    "Bank Payment",
    "Bank Receipt",
    "Cash Payment",
    "Cash Receipt",
    "Cash Transfer",
    "Customer Return",
    "Customs Import Declaration",
    "Expense Report",
    "POS Cash Movement",
    "Packaging Return",
    "Processor Report",
    "Production",
    "Purchase Receipt",
    "Retail Sales Report Doc",
    "Sales Shipment",
    "Special Wear Issue",
    "Special Wear Return",
    "Stock Reservation",
    "Stock Surplus",
    "Stock Transfer",
    "Stock Write-off",
    "Supplier Return",
    "Toller Report",
    "Warehouse Issue Order",
    "Warehouse Receipt Order",
)


def operational_doctypes():
    """Hook `beeone_operational_posting`."""
    return OPERATIONAL


def _allow_stock():
    from beeone_app.inventory.balances import _allow_negative

    return _allow_negative()


def _allow_cash():
    from beeone_app.money.balances import allow

    return allow()


# register -> (resource, the right to post into a negative balance)
CONTROLLED = {
    "Stock": ("qty", _allow_stock),
    "Stock In Warehouses": ("qty", _allow_stock),
    "Cash Balance": ("amount_currency", _allow_cash),
}


def _number(value):
    text = f"{flt(value, 6):f}".rstrip("0").rstrip(".")
    return (text or "0").replace(".", ",")


def _title(doctype, name):
    if not name:
        return ""
    meta = frappe.get_meta(doctype)
    return (meta.title_field and frappe.db.get_value(doctype, name, meta.title_field)) or name


def _stored_keys(doc):
    """{register: {key tuple}} of the rows the document has now in the controlled registers."""
    keys = {}
    for register in set(movement_registers(doc.doctype)) & set(CONTROLLED):
        dims = dimensions(get_register(register))
        rows = frappe.get_all(
            register, filters={"registrar_type": doc.doctype, "registrar": doc.name}, fields=list(dims)
        )
        keys[register] = {tuple(row.get(d) or None for d in dims) for row in rows}
    return keys


def _moment(doc):
    """The earlier of the moment before the change and the moment now."""
    moment = document_moment(doc)
    before = doc.get_doc_before_save() if doc._action == "repost" else None
    if before is not None:
        moment = min(moment, document_moment(before))
    return moment


def _lowest(register, key, moment, exclude=None):
    resource = CONTROLLED[register][0]
    dims = dimensions(get_register(register))
    return lowest_balance_from(register, moment, dict(zip(dims, key, strict=True)), resource, exclude=exclude)


def remember_keys(doc, method=None):
    """before_cancel / before_repost: the keys of the movements that will change and their lowest balance before."""
    if doc.doctype not in OPERATIONAL:
        return
    moment = _moment(doc)
    keys = _stored_keys(doc)
    doc.flags.hf_moment_before = moment
    doc.flags.hf_keys_before = keys
    doc.flags.hf_lowest_before = {
        (register, key): _lowest(register, key, moment) for register, found in keys.items() for key in found
    }


def _message(register, key, dims, moment, balance):
    values = dict(zip(dims, key, strict=True))
    when = format_date(moment[0])
    if register == "Cash Balance":
        kind = _("Рахунок") if values.get("cash_kind") == "bank" else _("Каса")
        return _("Недостатньо коштів: {0} {1} на {2} залишок стане {3}").format(
            kind, values.get("cash_account") or "", when, _number(balance)
        )
    item = _title("Item", values.get("item"))
    warehouse = _title("Business Unit", values.get("warehouse"))
    place = _("у комірці „{0}“ ").format(values.get("bin")) if values.get("bin") else ""
    return _("Недостатньо залишку „{0}“ на складі „{1}“ {2}на {3}: залишок стане {4}").format(
        item, warehouse, place, when, _number(balance)
    )


def check_in_time(doc, method=None):
    """on_submit / on_cancel / on_repost: the document must not make a controlled balance negative at its moment
    or later. As in 1C, only a worsening is refused: a key that was negative before (old data) and is not lower
    now passes.

    A posting of today (operational) is controlled by the checks of each document; here — a posting in the past,
    an edit of a posted document and an unposting."""
    if doc.doctype not in OPERATIONAL:
        return
    if method == "on_submit" and is_operational(doc):
        return
    keys = _stored_keys(doc)
    for register, old in (doc.flags.get("hf_keys_before") or {}).items():
        keys.setdefault(register, set()).update(old)
    moment = doc.flags.get("hf_moment_before") or _moment(doc)
    before = doc.flags.get("hf_lowest_before") or {}
    for register, found in keys.items():
        if not found or CONTROLLED[register][1]():
            continue
        dims = dimensions(get_register(register))
        for key in sorted(found, key=lambda k: tuple(str(v or "") for v in k)):
            balance = _lowest(register, key, moment)
            if flt(balance, 6) >= 0:
                continue
            # the balance without this change: before the unposting / the edit, or without the posted rows
            was = before.get((register, key))
            if was is None:
                was = _lowest(register, key, moment, exclude=(doc.doctype, doc.name))
            if flt(balance, 6) < flt(was, 6):
                frappe.throw(_message(register, key, dims, moment, balance), title=_("Недостатньо залишку"))
