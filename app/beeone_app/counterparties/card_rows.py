# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The table parts «Контактні особи» and «Банківські рахунки» of the counterparty card.

Source of truth: docs/контрагенти/контрагенти.md, "Форми › Таблиці «Контактні особи» і «Банківські рахунки»".

The rows are a view: the records stay in the catalogs Contact Person and Bank Account, so the documents, reports and
exchanges that refer to them do not change. The card shows the records as rows and writes the changed rows back in the
transaction of its own save, through the documents of the catalogs: their checks and rights apply.

`card_rows_state` is what the form was given: the fingerprint of every row. Only a card that brings it back can change or
remove records, so a server-side `save()` of a counterparty never touches them, a record added by somebody else in the
meantime is not taken for a removed row, and a row changed by two users is not overwritten silently.
"""

import hashlib
import json

import frappe
from frappe import _
from frappe.utils import cint, cstr, getdate

from beeone_app.counterparties import usage

COUNTERPARTY = "Counterparty"
PERSON, ACCOUNT = "Contact Person", "Bank Account"
CONTACTS, ACCOUNTS, STATE = "contact_rows", "account_rows", "card_rows_state"
DOCTYPES = {CONTACTS: PERSON, ACCOUNTS: ACCOUNT}

# column of the row -> field of the record; the main account is a field of the counterparty itself
FIELDS = {
    CONTACTS: {
        "contact_name": "contact_name", "position": "position", "contact_role": "contact_role", "phone": "main_phone",
        "email": "main_email", "is_main": "is_main", "birth_date": "birth_date", "comment": "comment",
    },
    ACCOUNTS: {
        "iban": "iban", "bank": "bank", "currency": "currency", "is_closed": "is_closed", "closing_date": "closing_date",
        "title": "title", "comment": "comment",
    },
}
CHECKS = ("is_main", "is_closed")
DATES = ("birth_date", "closing_date")
# a row with none of these is an empty line of the table: it is not written
CONTENT = {CONTACTS: ("contact_name", "position", "phone", "email", "comment"), ACCOUNTS: ("iban", "bank", "comment")}


# ---------------------------------------------------------------- reading


def _filters(field, counterparty):
    if field == CONTACTS:
        return {"counterparty": counterparty, "deletion_mark": 0}
    return {"owner_type": "counterparty", "owner": counterparty, "deletion_mark": 0}


def rows(doc, field):
    """The records of the counterparty as rows of the table part; empty without the right to read them."""
    if not doc.name or doc.get("is_group") or doc.is_new() or not frappe.has_permission(DOCTYPES[field], "read"):
        return []
    columns = FIELDS[field]
    records = frappe.get_list(
        DOCTYPES[field],
        filters=_filters(field, doc.name),
        fields=["name", *(f"{source} as {column}" if source != column else column for column, source in columns.items())],
        order_by="creation asc, name asc",
        limit_page_length=0,
    )
    main = doc.get("main_bank_account")
    for number, record in enumerate(records, start=1):
        record["idx"] = number
        if field == ACCOUNTS:
            record["is_main"] = int(record["name"] == main)
    return records


def _values(field, row):
    """The columns of the row in one form, whether it comes from the database or from the browser."""
    values = {}
    for column in FIELDS[field]:
        value = row.get(column)
        if column in CHECKS:
            value = cint(value)
        elif column in DATES:
            value = cstr(getdate(value)) if value else ""
        else:
            value = cstr(value).replace("\r\n", "\n").strip()
        values[column] = value
    return values


def _print(values):
    return hashlib.sha1(json.dumps(values, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def state(doc):
    """The fingerprints of the rows the form gets, as JSON."""
    return json.dumps({field: {r["name"]: _print(_values(field, r)) for r in rows(doc, field)} for field in DOCTYPES})


def rights():
    """What the user may do in the tables; the server checks every record again."""
    return {
        field: {
            "read": bool(frappe.has_permission(doctype, "read")),
            "create": bool(frappe.has_permission(doctype, "create")),
            "write": bool(frappe.has_permission(doctype, "write")),
            "remove": bool(frappe.has_permission(doctype, "write")) and (field == CONTACTS or _may_delete_accounts()),
        }
        for field, doctype in DOCTYPES.items()
    }


# ---------------------------------------------------------------- the plan, made while the card is being checked


def collect(doc):
    """Compare the rows of the form with what it was given; the result waits for `write` (the owner must exist first)."""
    doc.flags.card_rows = None
    given = doc.__dict__.get(STATE)
    if doc.get("is_group") or (not given and not doc.is_new()):
        return
    given = {} if doc.is_new() else (frappe.parse_json(given) or {})
    plan = {}
    for field in DOCTYPES:
        submitted = doc.__dict__.get(field)
        if submitted is None:
            continue
        shown = given.get(field) or {}
        plan[field] = changes = {"rows": [], "removed": set(shown)}
        for row in submitted:
            values = _values(field, row)
            values["is_main"] = cint(row.get("is_main"))
            name = row.name if row.name in shown else None
            if name:
                changes["removed"].discard(name)
            elif not row.get("__islocal") and not doc.is_new() and row.name:
                frappe.throw(_("Рядок „{0}“ змінив або видалив інший користувач. Оновіть картку").format(
                    values.get("contact_name") or values.get("iban") or row.name))
            elif not any(values[c] for c in CONTENT[field]):
                continue
            compared = {c: values[c] for c in FIELDS[field]}
            changes["rows"].append(frappe._dict(name=name, values=values, changed=not name or _print(compared) != shown[name]))
        changes["shown"] = shown
    if doc.main_bank_account and doc.main_bank_account in (plan.get(ACCOUNTS) or {}).get("removed", ()):
        doc.main_bank_account = None
    doc.flags.card_rows = plan


def write(doc):
    """Write the plan of `collect`: remove, change, create. Any error cancels the save of the whole card."""
    plan = doc.flags.pop("card_rows", None)
    if not plan:
        return
    for field, changes in plan.items():
        _check_stale(doc, field, changes)
    if CONTACTS in plan:
        _write_contacts(doc, plan[CONTACTS])
    if ACCOUNTS in plan:
        _write_accounts(doc, plan[ACCOUNTS])


def _check_stale(doc, field, changes):
    touched = [r.name for r in changes["rows"] if r.name and r.changed]
    if not touched and not changes["removed"]:
        return
    current = {r["name"]: r for r in rows(doc, field)}
    for name in touched:
        if name not in current or _print(_values(field, current[name])) != changes["shown"][name]:
            title = (current.get(name) or {}).get("contact_name") or (current.get(name) or {}).get("iban") or name
            frappe.throw(_("Рядок „{0}“ змінив або видалив інший користувач. Оновіть картку").format(title))
    changes["removed"] = [name for name in changes["shown"] if name in changes["removed"] and name in current]


def _open(doc, doctype, name):
    record = frappe.get_doc(doctype, name)
    record.flags.ignore_permissions = doc.flags.ignore_permissions
    return record


# ---------------------------------------------------------------- contact persons


def _write_contacts(doc, changes):
    from beeone_app.counterparties.contacts import default_is_main

    for name in changes["removed"]:
        _remove_contact(doc, name)
    chosen = any(r["values"]["is_main"] for r in changes["rows"])
    for row in changes["rows"]:
        if not row.changed:
            continue
        values = row["values"]
        if row.name:
            person = _open(doc, PERSON, row.name)
        else:
            person = frappe.get_doc({"doctype": PERSON, "counterparty": doc.name})
            person.flags.ignore_permissions = doc.flags.ignore_permissions
            values["is_main"] = values["is_main"] or int(not chosen and default_is_main(doc.name))
        for column, source in FIELDS[CONTACTS].items():
            if column not in ("phone", "email"):
                person.set(source, values[column] or (None if column in DATES else values[column]))
        info = _contact_info(row.name, person, values)
        if info is not None:
            person.contact_info = info  # plain attribute: Document.set would turn a list into child rows
        person.save() if row.name else person.insert()


def _contact_info(name, person, values):
    """The set of contact data with the phone and the e-mail of the row; None when they did not change."""
    from beeone_app.counterparties.contact_info import ROW_FIELDS, get_contact_info

    stored = get_contact_info("contact_person", name) if name else []
    info = [{**{f: r.get(f) for f in ROW_FIELDS}, "type": r.get("type")} for r in stored]
    changed = False
    for column, kind, field in (("phone", "mobile_phone", "main_phone"), ("email", "email", "main_email")):
        value = values[column]
        if value == cstr(person.get(field) if name else "").strip():
            continue
        changed = True
        # the row shows the first phone and the first e-mail; the others stay as they are
        first = next((r for r in info if r["type"] == column), None)
        if not value:
            info.remove(first) if first else None
        elif first:
            comment, kind = first.get("comment"), first["kind"]
            first.update({f: None for f in ROW_FIELDS}, kind=kind, comment=comment, presentation=value)
        else:
            info.append({"kind": kind, "type": column, "presentation": value})
    return info if changed else None


def _remove_contact(doc, name):
    person = _open(doc, PERSON, name)
    used = usage.person_usage(name, limit=1)
    allowed = doc.flags.ignore_permissions or person.has_permission("delete") or person.owner == frappe.session.user
    if not used and allowed:
        frappe.delete_doc(PERSON, name, ignore_permissions=True)
        return
    if not used:
        frappe.throw(_("Недостатньо прав, щоб видалити контактну особу „{0}“").format(person.contact_name), frappe.PermissionError)
    if not _may_mark(person):
        frappe.throw(
            _("Контактна особа „{0}“ використовується ({1}): видалити її не можна, а позначити на видалення може керівник або адміністратор").format(
                person.contact_name, _(used[0][0])), frappe.PermissionError)
    _mark(PERSON, name)
    frappe.msgprint(
        _("Контактна особа „{0}“ використовується ({1}), тому її позначено на видалення").format(person.contact_name, _(used[0][0])),
        indicator="orange", alert=True)


def _may_mark(record):
    if record.flags.ignore_permissions or frappe.session.user == "Administrator":
        return True
    return bool(record.has_permission("write")) and 1 in record.get_permlevel_access("write")


def _mark(doctype, name):
    from frappe.beeone.change_log import record_change

    frappe.db.set_value(doctype, name, "deletion_mark", 1)
    if doctype == PERSON:
        frappe.db.set_value(doctype, name, "is_main", 0)
    record_change(frappe.get_doc(doctype, name), [{"field": "deletion_mark", "old_value": "0", "new_value": "1"}])


# ---------------------------------------------------------------- bank accounts


def _may_delete_accounts():
    """An account nobody used is deleted by those who may change its IBAN (docs/компанія/банківські-рахунки.md, "Права")."""
    from beeone_app.company.doctype.bank_account.bank_account import ACCOUNTING_ROLES

    return frappe.session.user == "Administrator" or bool(ACCOUNTING_ROLES & set(frappe.get_roles()))


def _write_accounts(doc, changes):
    from beeone_app.company.doctype.bank_account.bank_account_form import accounting_currency, auto_title

    before = doc.get_doc_before_save()
    stored_main = before.main_bank_account if before else None
    removed_main = stored_main in changes["removed"] if stored_main else False
    chosen = next((r for r in changes["rows"] if r["values"]["is_main"]), None)
    if chosen and chosen["values"]["is_closed"]:
        frappe.throw(_("Рахунок „{0}“ закрито: він не може бути основним").format(chosen["values"]["iban"]))
    for name in changes["removed"]:
        _remove_account(doc, name)
    for row in changes["rows"]:
        if not row.changed:
            continue
        values = row["values"]
        if row.name:
            account = _open(doc, ACCOUNT, row.name)
            if values["title"] == cstr(account.title).strip() and account.title == auto_title(account.iban, account.bank):
                values["title"] = ""  # an automatic title follows the number and the bank
        else:
            account = frappe.get_doc({"doctype": ACCOUNT, "owner_type": "counterparty", "owner": doc.name})
            account.flags.ignore_permissions = doc.flags.ignore_permissions
        values["bank"] = values["bank"] or bank_of(values["iban"])
        values["currency"] = values["currency"] or accounting_currency()
        for column, source in FIELDS[ACCOUNTS].items():
            account.set(source, values[column] or (None if column in DATES else values[column]))
        if not account.is_closed:
            account.closing_date = None
        account.save() if row.name else account.insert()
        row.name = account.name
    _write_main_account(doc, changes, chosen, stored_main, removed_main)


def _write_main_account(doc, changes, chosen, stored, removed):
    """The ticked row is the main account; the field of the card wins when the user changed the field itself."""
    now = frappe.db.get_value(COUNTERPARTY, doc.name, "main_bank_account")  # the first account becomes main by itself
    field_changed = (doc.main_bank_account or None) != (stored or None) and bool(doc.main_bank_account or not removed)
    if chosen and (not field_changed or chosen.name not in changes["shown"]):
        main = chosen.name
    elif field_changed and doc.main_bank_account:
        main = doc.main_bank_account
    elif removed:
        main = next((r.name for r in changes["rows"] if not r["values"]["is_closed"]), None)
    elif stored and any(r.name == stored for r in changes["rows"]):
        main = None  # the tick was taken off
    else:
        main = now
    if main and not frappe.db.exists(ACCOUNT, {"name": main, "owner_type": "counterparty", "owner": doc.name}):
        frappe.throw(_("Рахунок „{0}“ не належить цьому контрагенту").format(main))
    if (main or None) != (now or None):
        frappe.db.set_value(COUNTERPARTY, doc.name, "main_bank_account", main, update_modified=False)
    doc.main_bank_account = main


@frappe.whitelist()
def bank_of(iban):
    """The bank of a Ukrainian IBAN by its MFO, when the catalog has it."""
    iban = "".join(cstr(iban).split()).upper()
    if not (iban.startswith("UA") and len(iban) == 29):
        return None
    return frappe.db.get_value("Bank", {"mfo": iban[4:10], "deletion_mark": 0}, "name")


def _remove_account(doc, name):
    from beeone_app.company.utils import has_cash_movements, is_used

    account = _open(doc, ACCOUNT, name)
    used = is_used(ACCOUNT, name) or has_cash_movements("bank", name)
    if not used and (doc.flags.ignore_permissions or account.has_permission("delete") or _may_delete_accounts()):
        frappe.delete_doc(ACCOUNT, name, ignore_permissions=True)
        return
    if not used:
        frappe.throw(_("Недостатньо прав, щоб видалити рахунок „{0}“").format(account.iban), frappe.PermissionError)
    if not _may_mark(account):
        frappe.throw(
            _("Рахунок „{0}“ використовується в документах: видалити його не можна. Поставте позначку „Рахунок закрито“").format(account.iban),
            frappe.PermissionError)
    _mark(ACCOUNT, name)
    frappe.msgprint(
        _("Рахунок „{0}“ використовується в документах, тому його позначено на видалення").format(account.iban),
        indicator="orange", alert=True)
