# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The tab «Договори» of the counterparty card: the list of the contracts, creation, deletion, the main contract.

Source of truth: docs/контрагенти/контрагенти.md, "Форми › Вкладка «Договори»".

A contract without documents is deleted for good by a user with the right to delete. A contract with documents, or a
user without that right, gets the deletion mark instead (the rules of the mark are the ones of the contract itself).
"""

import frappe
from frappe import _
from frappe.utils import getdate, today

from beeone_app.counterparties import usage
from beeone_app.counterparties.contracts import CONTRACT, set_main_if_empty

COUNTERPARTY = "Counterparty"
CREATE_FIELDS = (
    "contract_kind", "organization", "contract_number", "contract_date", "valid_until", "contract_name",
    "settlement_currency", "payment_terms", "comment",
)
DELETE, MARK = "delete", "mark"


def _counterparty(name, right="read"):
    doc = frappe.get_doc(COUNTERPARTY, name)
    doc.check_permission(right)
    return doc


def _contract(name):
    doc = frappe.get_doc(CONTRACT, name)
    doc.check_permission("read")
    return doc


@frappe.whitelist()
def get_list(counterparty):
    """The contracts of the counterparty (the marked ones last), the main one, and what the user may do."""
    from beeone_app.counterparties.page.counterparty_catalog import counterparty_catalog as catalog

    card = _counterparty(counterparty)
    allowed = set()
    if frappe.has_permission(CONTRACT, "read"):  # the rights by organization hide some of the contracts
        allowed = set(frappe.get_list(CONTRACT, filters={"counterparty": card.name}, pluck="name", limit_page_length=0))
    rows = [r for r in catalog.contracts_of(card.name, getdate(today()), catalog.rights(), marked=True) if r["name"] in allowed]
    titles = catalog._titles("Organization", [r["organization"] for r in rows], "title")
    for row in rows:
        row["organization_title"] = titles.get(row["organization"]) or row["organization"]
        row["is_main"] = row["name"] == card.main_contract
    rows.sort(key=lambda r: (bool(r["deletion_mark"]), not r["is_main"]))  # stable: the newest first inside the groups
    return {
        "rows": rows,
        "main_contract": card.main_contract,
        "several_organizations": len({r["organization"] for r in rows}) > 1,
        "can_create": bool(frappe.has_permission(CONTRACT, "create")),
        "can_write": bool(frappe.has_permission(CONTRACT, "write")),
        "can_set_main": bool(card.has_permission("write")),
    }


def _new(counterparty, kind=None):
    from beeone_app.counterparties.doctype.counterparty_contract.counterparty_contract_form import on_create_contract

    doc = frappe.new_doc(CONTRACT)
    doc.flags.create_context = {"counterparty": counterparty, "contract_kind": kind}
    on_create_contract(doc)
    return doc


@frappe.whitelist()
def new_values(counterparty):
    """The defaults of a new contract and the fields the dialog shows."""
    from beeone_app.counterparties.doctype.counterparty_contract import counterparty_contract_form as form

    _counterparty(counterparty)
    frappe.has_permission(CONTRACT, "create", throw=True)
    doc = _new(counterparty)
    visible = form.visible_fields(doc)
    return {
        "values": {field: doc.get(field) for field in CREATE_FIELDS},
        "kinds": form.allowed_kinds(),
        # without a default the user has to choose, whatever the options say
        "show_organization": "organization" in visible or not doc.organization,
        "show_currency": "settlement_currency" in visible or not doc.settlement_currency,
    }


@frappe.whitelist()
def create(counterparty, values):
    """A contract of the counterparty with the values of the dialog; the other fields get their defaults."""
    _counterparty(counterparty)
    values = frappe.parse_json(values) or {}
    doc = _new(counterparty, values.get("contract_kind"))
    doc.update({field: values[field] for field in CREATE_FIELDS if values.get(field)})
    doc.insert()
    return {"name": doc.name, "contract_name": doc.contract_name}


def _check_mark(doc):
    """The rule of the field `deletion_mark` of the contract, checked for the current user."""
    doc.check_permission("write")
    doc._check_purchaser()
    doc.deletion_mark = 0 if doc.deletion_mark else 1
    doc._check_deletion_mark_permission()
    doc.reload()


def _plan(doc):
    used = usage.contract_usage(doc.name, limit=1)
    if not used and doc.has_permission("delete"):
        return DELETE, used
    if not doc.deletion_mark:
        _check_mark(doc)
    return MARK, used


@frappe.whitelist()
def removal(contract):
    """What «Видалити» will do with the contract: {"action": "delete" | "mark", "used_in": the first document}."""
    doc = _contract(contract)
    action, used = _plan(doc)
    return {"action": action, "used_in": [_(used[0][0]), used[0][1]] if used else None}


@frappe.whitelist()
def remove(contract, action):
    """Delete or mark the contract. `action` is what the user has confirmed: a mark never turns into a deletion."""
    doc = _contract(contract)
    planned, _used = _plan(doc)
    if action != planned:
        frappe.throw(_("Стан договору змінився, повторіть видалення"))
    _release_main(doc)
    if planned == DELETE:
        frappe.delete_doc(CONTRACT, doc.name)
    elif not doc.deletion_mark:
        _set_mark(doc, 1)
    return planned


@frappe.whitelist()
def restore(contract):
    """Take the deletion mark off."""
    doc = _contract(contract)
    if doc.deletion_mark:
        _check_mark(doc)
        _set_mark(doc, 0)
        set_main_if_empty(doc)


@frappe.whitelist()
def set_main(contract):
    """The contract becomes the main one; the card is not saved, so its unsaved changes stay."""
    doc = _contract(contract)
    if doc.deletion_mark:
        frappe.throw(_("Договір позначено на видалення"))
    _write_main(_counterparty(doc.counterparty, "write"), doc.name)


def _set_mark(doc, mark):
    from beeone_app.administration.deletion_mark import set_deletion_mark

    set_deletion_mark(CONTRACT, doc.name, mark)


def _write_main(card, contract):
    from frappe.beeone.change_log import record_change

    old = card.main_contract
    if (old or None) == contract:
        return
    frappe.db.set_value(COUNTERPARTY, card.name, "main_contract", contract, update_modified=False)
    record_change(card, [{"field": "main_contract", "old_value": old or "", "new_value": contract or ""}])


def _release_main(doc):
    """The main contract being removed gives its place to the newest live one (of the same organization and kind first)."""
    card = frappe.get_doc(COUNTERPARTY, doc.counterparty)
    if card.main_contract != doc.name:
        return
    rows = frappe.get_all(
        CONTRACT,
        filters={"counterparty": card.name, "deletion_mark": 0, "name": ["!=", doc.name]},
        fields=["name", "organization", "contract_kind", "valid_until"],
        order_by="contract_date desc, creation desc",
    )
    now = getdate(today())
    rows.sort(key=lambda r: (
        bool(r.valid_until and getdate(r.valid_until) < now), r.organization != doc.organization, r.contract_kind != doc.contract_kind,
    ))
    _write_main(card, rows[0].name if rows else None)
